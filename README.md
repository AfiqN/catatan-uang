# Catatan Uang

**English** | [Bahasa Indonesia](README.id.md)

**An AI-powered personal finance & expense tracking assistant on WhatsApp — automatically synced with Google Sheets.**

Simply send natural chat messages like `"gas 35k, coffee 22k"` or `"show my shopping & entertainment breakdown this month"`, and Catatan Uang understands your intent, categorizes each item automatically, logs it to Google Sheets, and replies with clean, deterministic summaries.

---

## Choose Your Setup: Managed Service vs. Self-Hosted

This project is released as **open-source (MIT License)** for full transparency and learning. Pick the option that fits you best:

| Feature | Managed Service (Ready to Use) | Self-Hosted (Open Source) |
|---|---|---|
| **Onboarding** | Register your WhatsApp number, ready in minutes | Full manual setup (VPS, Python, Node.js, Apps Script) |
| **Server / VPS Hosting** | Included | Bring & manage your own VPS |
| **Gemini API Key** | Included | Bring & manage your own API key |
| **Maintenance & Updates** | Handled automatically | Self-managed |
| **Best For** | Everyday users who just want to chat on WhatsApp | Developers & technical users |

> **Want to start immediately without managing servers, code, or API keys?**
> Try the **Catatan Uang Managed Service** *(just register your WhatsApp number and start tracking)*:
> - **Contact / Sign-up:** `[Add your WhatsApp / Landing Page link here]`

---

## Key Features (v2.7)

1. **Multi-Transaction Logging (`CREATE` Batch)**
   - Understands casual conversational language and shorthand amounts (`k`, `rb`, `ribu`, `jt`, `juta`).
   - Splits multiple items in a single message (separated by newlines, commas, or conjunctions) and writes them in **1 batch HTTP request** to Google Sheets.
2. **Contextual Edit & Undo (`UPDATE` & `DELETE`)**
   - Fix or cancel recent entries naturally (e.g., `"the last one should be 25k"`, `"delete the last transaction"`).
   - Automatically keeps spreadsheet row indices in sync with local memory when rows shift on deletion.
3. **Daily & Monthly Budget Reports (`REPORT`)**
   - Ask for today's summary, yesterday's spending, or monthly budget status.
   - Displays totals, per-category usage percentages, remaining budget, and savings surplus evaluation.
4. **Flexible Date-Range Breakdown & History Search (`QUERY`)**
   - Supports arbitrary date ranges (`start_date` to `end_date`), category filters, and keyword search:
     - `"shopping & entertainment breakdown this month"`
     - `"transportation expenses last 7 days"`
     - `"when did I last buy gas?"`
     - `"how many times did I buy coffee last month?"`
   - Totals and transaction counts are calculated **deterministically in code** (zero LLM arithmetic hallucinations).
5. **Short-Term Conversation Memory (Natural Follow-Ups)**
   - Retains the last 4–5 conversation turns (15-minute TTL) with active category/date metadata, enabling effortless follow-ups like `"what about transportation?"` or `"break it down"`.
6. **Monthly Income Tracking (`INCOME`)**
   - Record salary or bonuses (e.g., `"salary 5m"`, `"bonus 1m"`) directly into the `Anggaran` sheet and evaluate monthly surplus against your savings target.
7. **Lightweight, Resilient & Security-Hardened Architecture**
   - Fully `async` non-blocking backend (`FastAPI` + `httpx.AsyncClient`).
   - Built-in **security controls**: sender allowlist (`ALLOWED_NUMBERS`), per-sender rate limiting, message length cap, `X-API-Key` internal auth, Apps Script `WEBHOOK_SECRET` verification, anti-prompt-injection XML delimiters + LLM output validation, and Spreadsheet Formula Injection sanitization.
   - Regex fallback parser if the LLM API is unavailable, plus automatic timeout verification for webhook writes.

---

## System Architecture

```text
[User (WhatsApp)]
       │
       ▼ (Natural text: "bensin 35k, kopi 22k" / "belanja & hiburan bulan ini apa aja")
[WhatsApp Web Gateway — Node.js + Baileys]
       │
       ▼ (POST http://127.0.0.1:8000/api/bot-message)
[Backend Orchestrator — Python FastAPI Async]
       │
       ├──> [Google Gemini AI (Structured Output)]
       │       - Context-aware: recent transactions + short-term chat turns
       │       - 7 actions: CREATE / UPDATE / DELETE / REPORT / INCOME / QUERY / CLARIFY
       │       - Deterministic regex fallback if LLM fails
       │
       ├──> [Local Memory (JSON + 15-min TTL Chat Context)]
       │
       └──> [Google Sheets Webhook — Apps Script v2.7]
               - Sheet "Transaksi" : Batch create, update, delete, date-range search
               - Sheet "Anggaran"  : Monthly budget summary & actual income tracking
               - Sheet "Ringkasan" : Active month & automated budget evaluation
       │
       ▼ (Clean formatted reply)
[User (WhatsApp)]
```

---

## Customizable Categories & Targets

Out of the box, Catatan Uang includes 8 generic default categories that you can freely customize via `EXPENSE_CATEGORIES` in `.env` and your `Anggaran` sheet:
1. `Makanan & Minuman`
2. `Transportasi`
3. `Hunian & Utilitas`
4. `Tagihan & Langganan`
5. `Kebutuhan Harian`
6. `Belanja & Hiburan`
7. `Kesehatan`
8. `Lain-lain`

All monthly category budgets and savings targets start at `0` so every user sets up their own financial plan from scratch.

---

## Project Structure

```text
catatan-uang/
├── app/
│   ├── main.py               # FastAPI entry point
│   ├── models.py             # Pydantic schemas (LLM Structured Output)
│   ├── core/
│   │   ├── config.py         # Environment settings
│   │   ├── security.py       # Auth, rate limits, and input validation
│   │   └── utils.py          # Shared helpers for time, currency, and categories
│   ├── routes/
│   │   └── bot.py            # Health check and WhatsApp message endpoints
│   └── services/
│       ├── chat.py           # Chat actions and transaction flow
│       ├── memory.py         # Persistent transaction memory & short-term chat context
│       ├── parser.py         # Google Gemini AI integration & regex fallback
│       ├── sheets.py         # Async Google Sheets Webhook client (+ gspread fallback)
│       └── whatsapp.py       # Deterministic WhatsApp message formatters
├── gateway/
│   ├── index.js              # WhatsApp Web Gateway (Baileys)
│   └── package.json
├── tests/
│   ├── test_parser.py        # Parser, utility, and formatter unit tests
│   └── test_endpoints.py     # FastAPI endpoint tests (mocked services)
├── template/
│   ├── Catatan_Uang_Template_EN.xlsx  # Ready-to-import spreadsheet template (English)
│   └── Catatan_Uang_Template.xlsx     # Ready-to-import spreadsheet template (Indonesian)
├── google_apps_script.js     # Google Sheets Webhook & 1-click setupSpreadsheet() (v2.7)
├── requirements.txt          # Python dependencies
├── .env.example              # Environment variable template
├── README.md                 # English documentation (default)
├── README.id.md              # Indonesian documentation
└── LICENSE                   # MIT License
```

---

## Self-Hosted Installation Guide

### Prerequisites
- **Python 3.10+**
- **Node.js 20+**
- **Google Gemini API Key** (from Google AI Studio)
- A blank **Google Sheets** file

### 1. Clone & Configure Environment
```bash
git clone https://github.com/AfiqN/catatan-uang.git
cd catatan-uang
cp .env.example .env
```
Edit `.env` and fill in `GEMINI_API_KEY` and `GOOGLE_SHEET_WEBHOOK_URL`.

### 2. Google Sheets Setup & Apps Script Deployment
Choose one of two clean starting options (both start with `0` budgets & customizable categories):
- **Option A (Recommended — Import Template):**
  1. Download the template in your preferred language:
     - **English:** [template/Catatan_Uang_Template_EN.xlsx](template/Catatan_Uang_Template_EN.xlsx)
     - **Bahasa Indonesia:** [template/Catatan_Uang_Template.xlsx](template/Catatan_Uang_Template.xlsx)
  2. Open Google Sheets → **File** → **Import** → **Upload** the file (already includes the `Ringkasan` dashboard + bar chart, `Anggaran` tables, and `Transaksi` row validation). *(Keep the 3 tab names `Ringkasan`, `Anggaran`, `Transaksi` unchanged for Apps Script compatibility.)*
- **Option B (From a Blank Sheet):**
  1. Create a blank Google Sheet, paste `google_apps_script.js` into **Extensions** → **Apps Script**, then run **`setupSpreadsheet`** once.

Next, personalize & deploy:
1. Open the **`Anggaran`** tab and fill in your own **category names** (`B11:B18`), **monthly budgets** (`C11:C18`), and **planned income / savings targets** (`B55:E66`). *(Make sure `EXPENSE_CATEGORIES` in `.env` matches your categories — e.g., for the English template: `Food & Dining,Transportation,Housing & Utilities,Bills & Subscriptions,Daily Essentials,Shopping & Leisure,Health,Other`.)*
2. Open **Extensions** → **Apps Script**, paste `google_apps_script.js` into `Code.gs`, and save (**Ctrl+S**).
3. Click **Deploy** → **New deployment** → **Web app** (*Execute as: Me*, *Who has access: Anyone*) → **Deploy**.
4. Copy the Web App URL into `GOOGLE_SHEET_WEBHOOK_URL` in `.env`.

### 3. Run the Python Backend (FastAPI)
```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .\.venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### 4. Run the WhatsApp Gateway (Node.js)
```bash
cd gateway
npm install
node index.js
```
Scan the QR code printed in the terminal (or saved to `gateway/qr.png`) using WhatsApp on your phone (**Linked Devices**).

### 5. Run Unit Tests
```bash
PYTHONPATH=. python tests/test_parser.py
PYTHONPATH=. python tests/test_endpoints.py
```

---

## 24/7 Production Deployment on Linux VPS (`systemd`)

The entire stack uses only ~170 MB RAM, running comfortably on a **1 vCPU / 1 GB RAM** VPS using native `systemd` (0 MB process manager overhead):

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

Enable and start both services:
```bash
sudo systemctl daemon-reload
sudo systemctl enable --now catatan-backend catatan-gateway
```

---

## License

Released under the **MIT License** — see [LICENSE](LICENSE) for details.
