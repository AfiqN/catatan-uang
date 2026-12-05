# Catatan Uang

[English](README.md) | **Bahasa Indonesia**

**Asisten pencatat pengeluaran, pemasukan, dan analisis anggaran pribadi berbasis AI langsung dari WhatsApp — terhubung otomatis ke Google Sheets.**

Cukup kirim chat santai seperti `"bensin 35rb, kopi 22k"` atau `"belanja & hiburan bulan ini apa aja"`, Catatan Uang langsung memahami maksud Anda, mengkategorikan secara otomatis, menyimpannya ke Google Sheets, dan membalas laporan secara instan.

---

## Pilihan Penggunaan: Tinggal Pakai vs Self-Hosted

Proyek ini dirilis **open-source (MIT License)** untuk transparansi teknologi dan pembelajaran. Anda bisa memilih cara penggunaan yang paling sesuai:

| Fitur | Layanan Siap Pakai (Managed) | Self-Hosted (Open Source) |
|---|---|---|
| **Cara Mulai** | Daftar nomor WA, langsung pakai dalam hitungan menit | Setup sendiri (VPS, Python, Node.js, Apps Script) |
| **Biaya Server / VPS** | Sudah termasuk | Sewa & kelola VPS sendiri |
| **API Key Gemini** | Sudah disediakan | Daftar & kelola API Key sendiri |
| **Maintenance & Update** | Otomatis diurus tim | Kelola & update manual |
| **Cocok untuk** | Pengguna umum yang ingin simpel, tinggal chat WA | Developer / pengguna teknis |

> **Ingin langsung pakai tanpa ribet setup server, coding, atau API Key?**
> Hubungi kami untuk layanan **Catatan Uang Siap Pakai** *(cukup daftarkan nomor WhatsApp Anda, langsung aktif)*:
> - **Kontak / Pendaftaran:** `[Isi link WhatsApp / Landing Page Anda di sini]`

---

## Fitur Utama (v2.7)

1. **Pencatatan Multi-Transaksi (`CREATE` Batch)**
   - Memahami bahasa sehari-hari Indonesia dan singkatan nominal (`k`, `rb`, `ribu`, `jt`, `juta`).
   - Bisa mencatat satu atau banyak transaksi dalam satu pesan (dipisahkan baris baru, koma, atau kata hubung) dan dikirim dalam **1 batch request** ke Google Sheets.
2. **Revisi & Hapus Kontekstual (`UPDATE` & `DELETE`)**
   - Koreksi transaksi terakhir cukup lewat chat natural: `"yang tadi salah, harusnya 25rb"`, `"ralat bensin tadi 40k"`, atau `"hapus transaksi barusan"`.
   - Otomatis menyinkronkan pergeseran nomor baris antara Google Sheets dan memori lokal.
3. **Laporan Harian & Anggaran Bulanan (`REPORT`)**
   - `"rekap hari ini"`, `"pengeluaran kemarin"`, `"rekap bulan ini"`, `"sisa anggaran"`.
   - Menampilkan total belanja, rincian per kategori, persentase pemakaian anggaran, serta evaluasi surplus.
4. **Breakdown Rentang Tanggal & Pencarian Histori (`QUERY`)**
   - Mendukung rentang tanggal bebas (`start_date` s/d `end_date`), kategori, dan kata kunci:
     - `"belanja & hiburan bulan ini apa aja"`
     - `"breakdown kategori transportasi 7 hari terakhir"`
     - `"kapan terakhir beli bensin?"`
     - `"berapa kali beli kopi bulan lalu?"`
   - Total nominal dan jumlah transaksi dihitung secara **deterministik oleh kode** (anti-halusinasi angka AI).
5. **Short-Term Conversation Memory (Follow-up Natural)**
   - Mengingat konteks percakapan terakhir (TTL 15 menit), sehingga Anda bisa langsung melanjutkannya dengan pesan singkat seperti `"kalau transportasi?"` atau `"breakdown apa saja"`.
6. **Pencatatan Pemasukan Bulanan (`INCOME`)**
   - `"gaji masuk 5jt"`, `"bonus 1jt"`, `"tambah pemasukan 500k"` — langsung terhubung ke sheet `Anggaran` dan menghitung surplus terhadap target tabungan.
7. **Arsitektur Ringan, Tangguh & Terlindungi (*Security Hardened*)**
   - Full `async` non-blocking (`FastAPI` + `httpx.AsyncClient`).
   - Lapisan **keamanan bawaan**: whitelist nomor pengirim (`ALLOWED_NUMBERS`), rate limiter per pengirim, batas panjang pesan, autentikasi internal `X-API-Key`, verifikasi `WEBHOOK_SECRET` di Apps Script, proteksi *prompt injection* + validasi output LLM, serta sanitasi *Spreadsheet Formula Injection*.
   - Dilengkapi *fallback regex parser* bila API LLM sedang tidak tersedia, serta *auto-verification* jika webhook mengalami timeout.

---

## Arsitektur Sistem

```text
[Pengguna (WhatsApp)]
       │
       ▼ (Chat natural: "bensin 35k, kopi 22k" / "belanja & hiburan bulan ini apa aja")
[WhatsApp Web Gateway — Node.js + Baileys]
       │
       ▼ (POST http://127.0.0.1:8000/api/bot-message)
[Backend Orchestrator — Python FastAPI Async]
       │
       ├──> [Google Gemini AI (Structured Output)]
       │       - Sadar konteks riwayat transaksi & 4 giliran chat terakhir
       │       - Klasifikasi 7 aksi: CREATE / UPDATE / DELETE / REPORT / INCOME / QUERY / CLARIFY
       │       - Fallback regex parser bila LLM gagal
       │
       ├──> [Local Memory (JSON + Short-Term TTL Context)]
       │
       └──> [Google Sheets Webhook — Apps Script v2.7]
               - Sheet "Transaksi" : Simpan batch, revisi, hapus, pencarian rentang tanggal
               - Sheet "Anggaran"  : Rekap bulanan & pencatatan pemasukan aktual
               - Sheet "Ringkasan" : Bulan aktif & evaluasi target tabungan
       │
       ▼ (Balasan teks rapi & terformat)
[Pengguna (WhatsApp)]
```

---

## Kategori & Personalisasi Awal (Dapat Diatur Sendiri)

Secara default, tersedia 8 kategori umum yang bisa langsung Anda ubah melalui variabel `EXPENSE_CATEGORIES` di file `.env` dan sheet `Anggaran`:
1. `Makanan & Minuman`
2. `Transportasi`
3. `Hunian & Utilitas`
4. `Tagihan & Langganan`
5. `Kebutuhan Harian`
6. `Belanja & Hiburan`
7. `Kesehatan`
8. `Lain-lain`

Target tabungan dan batas anggaran bulanan per kategori juga sepenuhnya Anda tentukan sendiri di Google Sheets saat setup awal.

---

## Struktur Proyek

```text
catatan-uang/
├── app/
│   ├── main.py               # Titik masuk FastAPI
│   ├── models.py             # Skema Pydantic (Structured Output LLM)
│   ├── core/
│   │   ├── config.py         # Konfigurasi environment
│   │   ├── security.py       # Autentikasi, batas laju, dan validasi input
│   │   └── utils.py          # Fungsi waktu, format Rupiah, dan kategori
│   ├── routes/
│   │   └── bot.py            # Status layanan dan penerimaan pesan WhatsApp
│   └── services/
│       ├── chat.py           # Menjalankan aksi pengguna dan alur transaksi
│       ├── memory.py         # Memori transaksi (JSON) & short-term conversation memory
│       ├── parser.py         # Integrasi Google Gemini AI & fallback regex
│       ├── sheets.py         # Async client Google Sheets Webhook (+ gspread fallback)
│       └── whatsapp.py       # Formatter balasan WhatsApp deterministik
├── gateway/
│   ├── index.js              # WhatsApp Web Gateway (Baileys)
│   └── package.json
├── tests/
│   ├── test_parser.py        # Unit test parser, utilitas, & formatter
│   └── test_endpoints.py     # Unit test API FastAPI (mocked services)
├── template/
│   ├── Catatan_Uang_Template.xlsx     # Template spreadsheet kosong siap impor (Bahasa Indonesia)
│   └── Catatan_Uang_Template_EN.xlsx  # Template spreadsheet kosong siap impor (Bahasa Inggris)
├── google_apps_script.js     # Script Webhook & setupSpreadsheet() sekali klik (v2.7)
├── requirements.txt          # Dependensi Python
├── .env.example              # Template variabel environment
├── README.md                 # Dokumentasi Bahasa Inggris (default)
├── README.id.md              # Dokumentasi Bahasa Indonesia
└── LICENSE                   # MIT License
```

---

## Panduan Instalasi (Self-Hosted)

### Prasyarat
- **Python 3.10+**
- **Node.js 20+**
- **API Key Google Gemini** (dari Google AI Studio)
- **Google Sheets** kosong

### 1. Clone Repositori & Siapkan Environment
```bash
git clone https://github.com/AfiqN/catatan-uang.git
cd catatan-uang
cp .env.example .env
```
Edit `.env` dan isi `GEMINI_API_KEY` serta `GOOGLE_SHEET_WEBHOOK_URL`.

### 2. Setup Google Sheets & Deploy Google Apps Script
Pilih salah satu dari dua cara berikut (keduanya mulai dari anggaran `0` dan kategori bebas diubah):
- **Opsi A (Direkomendasikan — Impor Template):**
  1. Unduh template sesuai bahasa pilihan Anda:
     - **Bahasa Indonesia:** [template/Catatan_Uang_Template.xlsx](template/Catatan_Uang_Template.xlsx)
     - **English:** [template/Catatan_Uang_Template_EN.xlsx](template/Catatan_Uang_Template_EN.xlsx)
  2. Buka Google Sheets → **File** → **Import** → **Upload** file tersebut (sudah lengkap dengan dashboard `Ringkasan` + grafik, tabel `Anggaran`, serta validasi baris otomatis di `Transaksi`). *(Pertahankan nama 3 tab `Ringkasan`, `Anggaran`, `Transaksi` agar kompatibel dengan Apps Script.)*
- **Opsi B (Dari Sheet Kosong):**
  1. Buat Google Sheets kosong, tempel `google_apps_script.js` di **Extensions** → **Apps Script**, lalu jalankan fungsi **`setupSpreadsheet`** sekali.

Selanjutnya, sesuaikan & deploy:
1. Buka tab **`Anggaran`**, lalu isi sendiri **nama kategori** (`B11:B18`), **batas anggaran bulanan** (`C11:C18`), dan **rencana pemasukan / target tabungan** (`B55:E66`). *(Jika mengubah nama kategori, samakan juga `EXPENSE_CATEGORIES` di `.env`.)*
2. Buka **Extensions** → **Apps Script**, tempel `google_apps_script.js` ke `Code.gs`, lalu simpan (**Ctrl+S**).
3. Klik **Deploy** → **New deployment** → pilih **Web app** (*Execute as: Me*, *Who has access: Anyone*) → **Deploy**.
4. Salin Web App URL ke `GOOGLE_SHEET_WEBHOOK_URL` di file `.env`.

### 3. Jalankan Backend Python (FastAPI)
```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .\.venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### 4. Jalankan WhatsApp Gateway (Node.js)
```bash
cd gateway
npm install
node index.js
```
Scan QR Code yang muncul di terminal (atau file `gateway/qr.png`) melalui WhatsApp di HP (**Perangkat Tertaut / Linked Devices**).

### 5. Menjalankan Unit Test
```bash
PYTHONPATH=. python tests/test_parser.py
PYTHONPATH=. python tests/test_endpoints.py
```

---

## Deployment Produksi 24/7 di VPS Linux (`systemd`)

Bot ini sangat ringan (total penggunaan RAM ~170 MB untuk backend + gateway), sehingga cukup dijalankan di VPS **1 vCPU, 1 GB RAM** menggunakan `systemd` (0 MB overhead RAM):

```ini
# /etc/systemd/system/catatan-backend.service
[Unit]
Description=Catatan Uang FastAPI Backend
After=network-online.target

[Service]
Type=simple
WorkingDirectory=/root/catatan-uang
ExecStart=/root/catatan-uang/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

```ini
# /etc/systemd/system/catatan-gateway.service
[Unit]
Description=Catatan Uang WhatsApp Gateway
After=network-online.target catatan-backend.service
Wants=catatan-backend.service

[Service]
Type=simple
WorkingDirectory=/root/catatan-uang/gateway
Environment=NODE_OPTIONS=--max-old-space-size=256
ExecStart=/usr/bin/node /root/catatan-uang/gateway/index.js
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

Aktifkan layanan:
```bash
sudo systemctl daemon-reload
sudo systemctl enable --now catatan-backend catatan-gateway
```

---

## Lisensi

Dirilis di bawah lisensi **MIT** — lihat file [LICENSE](LICENSE) untuk detail lengkap.
