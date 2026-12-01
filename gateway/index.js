const { default: makeWASocket, useMultiFileAuthState, DisconnectReason, fetchLatestWaWebVersion, fetchLatestBaileysVersion } = require('@whiskeysockets/baileys');
const qrcodeTerminal = require('qrcode-terminal');
const QRCode = require('qrcode');
const pino = require('pino');
const path = require('path');
const fs = require('fs');

const BACKEND_URL = process.env.BACKEND_URL || 'http://127.0.0.1:8000/api/bot-message';
const INTERNAL_API_KEY = process.env.INTERNAL_API_KEY || '';
const MAX_MESSAGE_LENGTH = Number(process.env.MAX_MESSAGE_LENGTH) || 1000;
const ALLOWED_NUMBERS = new Set(
    (process.env.ALLOWED_NUMBERS || '')
        .split(',')
        .map(s => s.replace(/\D/g, '').trim())
        .filter(Boolean)
);
const AUTH_DIR = path.join(__dirname, 'auth_session');
const QR_FILE_PATH = path.join(__dirname, 'qr.png');

function isSenderAllowed(jid) {
    if (ALLOWED_NUMBERS.size === 0) return true;
    const digits = (jid || '').split('@')[0].split(':')[0].replace(/\D/g, '');
    return digits.length > 0 && ALLOWED_NUMBERS.has(digits);
}

async function connectToWhatsApp() {
    if (!fs.existsSync(AUTH_DIR)) {
        fs.mkdirSync(AUTH_DIR, { recursive: true });
    }

    const { state, saveCreds } = await useMultiFileAuthState(AUTH_DIR);
    let waVersion;
    try {
        const latest = await fetchLatestWaWebVersion();
        waVersion = latest.version;
    } catch (e) {
        try {
            const fallback = await fetchLatestBaileysVersion();
            waVersion = fallback.version;
        } catch (_) {
            console.warn('Gagal mengambil versi WA Web terbaru, pakai default.');
        }
    }

    const sock = makeWASocket({
        auth: state,
        version: waVersion,
        logger: pino({ level: 'silent' }),
        printQRInTerminal: false,
    });

    sock.ev.on('connection.update', async (update) => {
        const { connection, lastDisconnect, qr } = update;

        if (qr) {
            console.log('\n======================================================');
            console.log('[QR Code] Menerima QR Code! Menyimpan ke file qr.png...');
            console.log('======================================================\n');

            try {
                await QRCode.toFile(QR_FILE_PATH, qr, { width: 400 });
                console.log(`[QR Saved] File QR code tersimpan di: ${QR_FILE_PATH}`);
            } catch (err) {
                console.error('Gagal menyimpan file qr.png:', err);
            }

            qrcodeTerminal.generate(qr, { small: true });
        }

        if (connection === 'close') {
            const statusCode = lastDisconnect?.error?.output?.statusCode;
            const errMsg = lastDisconnect?.error?.message || 'unknown';
            const shouldReconnect = statusCode !== DisconnectReason.loggedOut;
            console.log(`Koneksi terputus (code=${statusCode}, reason=${errMsg}). Reconnect: ${shouldReconnect}`);
            if (shouldReconnect) {
                setTimeout(connectToWhatsApp, 5000);
            } else {
                console.log('Sesi logout. Silakan hapus folder auth_session dan scan ulang.');
            }
        } else if (connection === 'open') {
            console.log('\n[WhatsApp] BERHASIL TERHUBUNG KE WHATSAPP!');
            console.log('Bot siap menerima catatan pengeluaran.');
            if (fs.existsSync(QR_FILE_PATH)) {
                fs.unlinkSync(QR_FILE_PATH);
            }
        }
    });

    sock.ev.on('creds.update', saveCreds);

    sock.ev.on('messages.upsert', async (m) => {
        if (!m.messages || !Array.isArray(m.messages)) return;

        for (const msg of m.messages) {
            if (!msg || msg.key.fromMe || !msg.message) continue;

            const rawText = msg.message.conversation || msg.message.extendedTextMessage?.text;
            const sender = msg.key.remoteJid;

            if (!rawText || !sender) continue;

            // Abaikan pesan grup atau status (hanya proses chat pribadi)
            if (sender.endsWith('@g.us') || sender === 'status@broadcast') continue;

            // Filter allowlist awal di level gateway bila ALLOWED_NUMBERS diset
            if (!isSenderAllowed(sender)) {
                console.log(`[Diabaikan] Nomor tidak terdaftar: ${sender}`);
                continue;
            }

            const text = rawText.trim().slice(0, MAX_MESSAGE_LENGTH);
            if (!text) continue;

            console.log(`\n[Pesan Masuk] Dari: ${sender} | Isi: "${text}"`);

            try {
                const headers = { 'Content-Type': 'application/json' };
                if (INTERNAL_API_KEY) {
                    headers['X-API-Key'] = INTERNAL_API_KEY;
                }

                const response = await fetch(BACKEND_URL, {
                    method: 'POST',
                    headers,
                    body: JSON.stringify({
                        message_id: msg.key.id,
                        from_number: sender.replace('@s.whatsapp.net', ''),
                        text: text
                    })
                });

                if (response.ok) {
                    const data = await response.json();
                    if (data.reply) {
                        await sock.sendMessage(sender, { text: data.reply }, { quoted: msg });
                        console.log(`[Balasan Terkirim] -> ${sender}`);
                    }
                } else {
                    console.error('Backend Python mengembalikan status:', response.status);
                }
            } catch (err) {
                console.error('Gagal menghubungi backend Python:', err.message);
            }
        }
    });
}

connectToWhatsApp();
