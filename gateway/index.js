const { default: makeWASocket, useMultiFileAuthState, DisconnectReason } = require('@whiskeysockets/baileys');
const qrcodeTerminal = require('qrcode-terminal');
const QRCode = require('qrcode');
const pino = require('pino');
const path = require('path');
const fs = require('fs');

const BACKEND_URL = process.env.BACKEND_URL || 'http://127.0.0.1:8000/api/bot-message';
const AUTH_DIR = path.join(__dirname, 'auth_session');
const QR_FILE_PATH = path.join(__dirname, 'qr.png');

async function connectToWhatsApp() {
    if (!fs.existsSync(AUTH_DIR)) {
        fs.mkdirSync(AUTH_DIR, { recursive: true });
    }

    const { state, saveCreds } = await useMultiFileAuthState(AUTH_DIR);

    const sock = makeWASocket({
        auth: state,
        logger: pino({ level: 'silent' }), // Heningkan log verbose
        printQRInTerminal: false,
    });

    sock.ev.on('connection.update', async (update) => {
        const { connection, lastDisconnect, qr } = update;

        if (qr) {
            console.log('\n======================================================');
            console.log('[QR Code] Menerima QR Code! Menyimpan ke file qr.png...');
            console.log('======================================================\n');
            
            // Simpan QR ke gambar PNG agar mudah dilihat & discan
            try {
                await QRCode.toFile(QR_FILE_PATH, qr, { width: 400 });
                console.log(`[QR Saved] File QR code tersimpan di: ${QR_FILE_PATH}`);
            } catch (err) {
                console.error('Gagal menyimpan file qr.png:', err);
            }

            // Tampilkan juga di terminal
            qrcodeTerminal.generate(qr, { small: true });
        }

        if (connection === 'close') {
            const shouldReconnect = (lastDisconnect?.error)?.output?.statusCode !== DisconnectReason.loggedOut;
            console.log('Koneksi terputus. Mencoba menghubungkan kembali...', shouldReconnect);
            if (shouldReconnect) {
                setTimeout(connectToWhatsApp, 3000);
            } else {
                console.log('Sesi logout. Silakan hapus folder auth_session dan scan ulang.');
            }
        } else if (connection === 'open') {
            console.log('\n[WhatsApp] BERHASIL TERHUBUNG KE WHATSAPP!');
            console.log('Bot siap menerima catatan pengeluaran.');
            // Hapus file qr.png jika sudah terhubung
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

            // Ambil isi teks pesan
            const text = msg.message.conversation || msg.message.extendedTextMessage?.text;
            const sender = msg.key.remoteJid;

            if (!text || !sender) continue;

            // Abaikan pesan grup atau status (hanya proses chat pribadi)
            if (sender.endsWith('@g.us') || sender === 'status@broadcast') continue;

            console.log(`\n[Pesan Masuk] Dari: ${sender} | Isi: "${text}"`);

            try {
                // Teruskan ke backend Python
                const response = await fetch(BACKEND_URL, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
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
