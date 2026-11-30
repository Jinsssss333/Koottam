# KOOTTAM — Complete Master Technical & Product Specification

> **Instructions for AI Coding Assistant:**
> Read this entire document before writing any code. It is the single source of truth for **Koottam**, a voice-first live meeting ledger for Kudumbashree Neighbourhood Groups (NHGs) in Kerala, built for the Scaler x Wispr Flow "Build for Bharat" Hackathon (Theme: Livelihoods and Small Business).
> Follow all constraints, schemas, formulas, and file boundaries strictly. Do not leave placeholder `TODO`s.

---

## 1. Product Overview & Domain Context

- **Product Name:** Koottam
- **One-Line Pitch:** A voice-first live meeting ledger for India's Self-Help Groups (starting with Kerala's 3.09 lakh Kudumbashree NHGs, scaling to 90+ lakh NRLM SHGs).
- **The Real Workflow:** Every week, 10–20 women meet. Currently, the secretary runs the meeting using a physical logbook, a handheld calculator, and a preset interest matrix:
  1. Reads out the previous week's closing calculations aloud.
  2. Collects individual thrift deposits, logs remarks, and records small fines for irregular monthly attendance.
  3. Issues low-interest internal loans (using preset interest rules) and tracks repayments plus small late-repayment fines.
  4. Sets aside money into a separate community trip fund bucket.
  5. Pools net collections into the bank (Sanchayika-style) to earn bank interest before final cycle disbursement.
- **Why Voice-First:** The meeting is already oral from start to finish. Even in high-literacy Kerala, typing Malayalam on a phone is slow. Speaking in natural Malayalam mixed with English ("Manglish") eliminates calculator errors and slow typing, while **spoken read-back** turns audio confirmation into a public trust mechanism where every woman hears and verifies her own entry in real time.
- **Positioning vs. Government Apps:** Official systems like TBSDAS and LokOS digitize records, but meetings still happen on paper and Resource Persons re-type entries later. Koottam is the live voice capture layer that exports clean LokOS-ready CSVs.

---

## 2. Hard Hackathon Constraints (NON-NEGOTIABLE)

1. **Docker Compose Compulsory:** The entire project MUST build and start with a single `docker compose up --build` (or `docker compose up`) from the repo root.
2. **Zero-Key Boot & Offline Demo Fallback:**
   - The app MUST start cleanly and render its fully functional main screen with **NO `.env` file and NO API keys configured**.
   - Never crash on startup if `SARVAM_API_KEY` or `GEMINI_API_KEY` is missing or empty.
   - Include a `.env.example` file with empty placeholder values. NEVER commit real API keys.
   - When API keys are present -> run in **Live AI Mode** (Sarvam AI STT/TTS + Gemini 2.5 Flash).
   - When API keys are absent -> seamlessly run in **Keyless Demo Fallback Mode** (local deterministic Python Manglish parser + browser Web Speech API / sample phrase chips / text bar + browser `window.speechSynthesis` TTS).
3. **No Login Screen:** Opening `http://localhost:3000` must land directly inside the active group (`Sreelekshmi NHG`).
4. **Never Auto-Save Financial Entries:** Every parsed voice/text entry MUST go through a Confirmation Card with spoken read-back before being committed to SQLite.

---

## 3. Finalized Tech Stack

- **Backend API:** Python 3.11, FastAPI, Uvicorn (Port `8000`, Swagger UI at `/docs`).
- **Database:** SQLite (`sqlite3`, persisted at `/app/data/koottam.db`), auto-initialized and seeded on startup.
- **Speech-to-Text (STT):** Sarvam AI REST API
  - Endpoint: `POST [https://api.sarvam.ai/speech-to-text](https://api.sarvam.ai/speech-to-text)`
  - Header: `api-subscription-key: <SARVAM_API_KEY>`
  - Multipart form fields:
    - `file`: recorded audio blob (WebM/WAV)
    - `model`: `"saaras:v4"`
    - `mode`: `"codemix"`
    - `language_code`: `"ml-IN"`
    - `keyterms`: `["Leela", "Beena", "Suma", "Bindu", "Radha", "Mini", "Sheela", "Usha", "Geetha", "Kavitha", "Kudumbashree", "nikshepam", "vaaypa", "pizha", "thrift", "trip fund"]`
- **Structured Extraction LLM:** Google Gemini via `google-genai` Python SDK (`from google import genai`)
  - Model: `"gemini-2.5-flash"`
  - Uses Pydantic `response_schema` structured JSON output.
- **Text-to-Speech (TTS):** Sarvam AI REST API
  - Endpoint: `POST [https://api.sarvam.ai/text-to-speech](https://api.sarvam.ai/text-to-speech)`
  - Header: `api-subscription-key: <SARVAM_API_KEY>`
  - JSON body:
    ```json
    {
      "text": "...",
      "language_code": "en-IN",
      "model": "bulbul:v4-flash",
      "speaker": "simran_en_customer",
      "pace": 0.92
    }
    ```
  - Read base64 WAV from `response["audios"][0]`. Keep TTS text in clear Indian English with explicit rupee amounts (avoid Romanized Malayalam strings in `en-IN` TTS). If unavailable or keyless, return `audio_base64: null` so frontend uses `window.speechSynthesis`.
- **Frontend (Phase 2):** React 18 + Vite + Tailwind CSS (Port `3000`), mobile-first single-screen layout, Browser `MediaRecorder` API + Web Audio API `AnalyserNode` (2-second silence auto-stop) + `window.speechSynthesis` fallback.
- **Containerization:** Docker + Docker Compose (`docker-compose.yml`).

---

## 4. Repository Structure & 2-Person Team Split

```text
koottam/
├── docker-compose.yml
├── .env.example
├── .gitignore
├── README.md
├── KOOTTAM_SPEC.md
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── models.py            # Shared Pydantic schemas (frozen on main before branching)
│   ├── db.py                # SQLite init, auto-seed, CRUD, ledger & Panchasutra queries
│   ├── main.py              # FastAPI app, CORS, all REST endpoints
│   ├── voice_services.py    # Sarvam STT/TTS + Gemini 2.5 Flash extraction
│   ├── fallback_parser.py   # Deterministic Manglish + difflib fuzzy parser (keyless mode)
│   └── test_voice.py        # Standalone verification script for Live & Keyless voice parsing
└── frontend/                # Built in Phase 2 once backend passes all Swagger tests
    ├── Dockerfile
    ├── package.json
    ├── vite.config.js       # Proxies /api -> http://backend:8000
    └── src/
        ├── App.jsx
        ├── api.js
        ├── hooks/
        │   └── useAudioPlayer.js
        └── components/
            ├── TopBar.jsx
            ├── VoiceRecorder.jsx
            ├── ConfirmationCard.jsx
            ├── LedgerTable.jsx
            └── RulesModal.jsx
```

### Phase 1: Backend-Only 2-Person Branch Split (Zero Merge Conflicts)
- **Shared on `main` first:** `KOOTTAM_SPEC.md`, `.env.example`, `.gitignore`, `backend/models.py`.
- **Branch 1 (`feat/backend-core`):** Owns ONLY `backend/db.py`, `backend/main.py`, `backend/requirements.txt`, `backend/Dockerfile`, `docker-compose.yml`.
- **Branch 2 (`feat/backend-voice`):** Owns ONLY `backend/voice_services.py`, `backend/fallback_parser.py`, `backend/test_voice.py`.

---

## 5. Preloaded Seed Data ("Sreelekshmi NHG")

Auto-seed SQLite on first boot if tables are empty, and expose `POST /api/reset` to restore this exact state cleanly before demos.

- **Group:** `Sreelekshmi NHG` — Ward 14, Ernakulam, Kerala
- **Preset Group Rules (Editable via `PUT /api/rules`):**
  - `weekly_thrift_default`: `200.0` (INR)
  - `attendance_fine`: `10.0` (INR)
  - `loan_interest_monthly_pct`: `1.0` (%)
  - `late_repayment_fine`: `20.0` (INR)
  - `trip_fund_opening_balance`: `1450.0` (INR)
- **10 Preloaded Members (with 2 overdue members: Radha & Geetha):**

| # | Name | Opening Thrift (₹) | Opening Active Loan (₹) | Overdue | Overdue Amount (₹) |
|---|---|---|---|---|---|
| 1 | Leela | 4800 | 0 | false | 0 |
| 2 | Beena | 4600 | 2000 | false | 0 |
| 3 | Suma | 5000 | 0 | false | 0 |
| 4 | Bindu | 4400 | 1500 | false | 0 |
| 5 | Radha | 4200 | 3000 | true | 500 |
| 6 | Mini | 4800 | 0 | false | 0 |
| 7 | Sheela | 4600 | 1000 | false | 0 |
| 8 | Usha | 4800 | 0 | false | 0 |
| 9 | Geetha | 4000 | 2500 | true | 500 |
| 10 | Kavitha | 5000 | 0 | false | 0 |

---

## 6. Exact Business Logic & Formulas

### Transaction Types
Allowed enum values:
- `thrift_deposit`
- `internal_loan`
- `loan_repayment`
- `attendance_fine`
- `late_fine`
- `trip_fund`

A single utterance may produce **multiple items** (e.g., `"Leela, 200 deposit, 10 absent fine"` -> `[thrift_deposit: 200, attendance_fine: 10]`).

### Auto-Applied Preset Rules (Replaces Handheld Calculator)
- If `attendance_fine` is mentioned without a number -> auto-apply `rules.attendance_fine` (`₹10`).
- If `late_fine` is mentioned without a number -> auto-apply `rules.late_repayment_fine` (`₹20`).
- If `thrift_deposit` is mentioned without a number -> auto-apply `rules.weekly_thrift_default` (`₹200`).
- If `internal_loan` is logged with amount `P` and `tenure_months` `T` (default `10` if omitted):
  - `monthly_interest = round(P * (rules.loan_interest_monthly_pct / 100.0), 2)`
  - `monthly_installment = round((P / T) + monthly_interest, 2)`
  - Display both clearly on the Confirmation Card and include in `readback_text`.

### Balance Updates on Confirm (`POST /api/transactions/confirm`)
- `thrift_deposit` -> `member.thrift_balance += amount`
- `internal_loan` -> `member.active_loan += amount`
- `loan_repayment` -> `member.active_loan = max(0, member.active_loan - amount)`; if `amount >= member.overdue_amount`, set `member.overdue = False` and `member.overdue_amount = 0`
- `attendance_fine` / `late_fine` -> `member.fines_paid += amount`
- `trip_fund` -> adds to group trip fund bucket (and logs under member's transactions)
- `POST /api/transactions/undo` reverses the exact balance effect of the most recently confirmed transaction batch and deletes it.

### Exact Sanchayika Bank-Deposit Formula
```text
bank_deposit_total = sum(today.thrift_deposit)
                   + sum(today.loan_repayment)
                   + sum(today.attendance_fine)
                   + sum(today.late_fine)
                   - sum(today.internal_loan)
```
**CRITICAL:** `trip_fund` is kept completely separate:
```text
trip_fund_total = rules.trip_fund_opening_balance + sum(today.trip_fund)
```

### Live 5-Point Bank-Readiness (Panchasutra) Score (0 to 5)
Return both integer `score` (0–5) and a 5-item boolean breakdown:
1. `regular_meeting`: `true` once meeting status is `active` or `ended`.
2. `savings_logged`: `true` if at least 1 `thrift_deposit` is confirmed today.
3. `internal_lending`: `true` if any member has an active loan or a new `internal_loan` is confirmed today.
4. `repayments_tracked`: `true` if at least 1 `loan_repayment` or fine is confirmed today.
5. `books_balanced`: `true` if meeting is active/ended AND there are no unconfirmed pending drafts (pass optional query flag or default `true` when confirmed).

---

## 7. Manglish Parsing, Disambiguation & Edge Cases

Both Gemini 2.5 Flash and `fallback_parser.py` MUST support:

### Manglish Synonym Map
- `thrift_deposit`: `deposit`, `saving`, `savings`, `thrift`, `nikshepam`, `adachu`, `cash`
- `internal_loan`: `loan`, `vaaypa`, `kadam`
- `loan_repayment`: `return`, `repayment`, `thirichu`, `loan return`, `paid back`, `instalment`, `installment`
- `attendance_fine`: `absent`, `absent fine`, `vannilla`, `pizha`, `fine`
- `late_fine`: `late`, `late fine`, `vaiki`, `delayed`
- `trip_fund`: `trip`, `trip fund`, `yathra`, `tour`

### Spoken Number Normalization (English + Malayalam Transliterations)
- `pathu` / `ten` = 10
- `irupathu` / `twenty` = 20
- `anpathu` / `fifty` = 50
- `nooru` / `hundred` / `one hundred` = 100
- `irunnooru` / `two hundred` = 200
- `munnooru` / `three hundred` = 300
- `anjooru` / `five hundred` = 500
- `aayiram` / `thousand` / `one thousand` = 1000
- `randaayiram` / `two thousand` = 2000
- `anjaayiram` / `five thousand` = 5000

### Fuzzy Member Name Matching & Disambiguation
- Match spoken name against the 10-member roster using `difflib.get_close_matches` / similarity ratio.
- If two names are close (e.g., `"Suma"` vs `"Usha"`, or top two ratios within `0.12` of each other, or best match `< 0.75` but `>= 0.50`):
  - Set `needs_disambiguation = True`
  - Return `candidate_members` (e.g., `["Suma", "Usha"]`)
  - Set `readback_text = "Did you mean Suma or Usha?"`

### Voice Commands When an Active Draft Is Open
When `active_draft` is passed to `/api/voice/parse`:
- `"correct"`, `"sheri"`, `"yes"`, `"ok"`, `"confirm"` -> `intent = "confirm"`
- `"cancel"`, `"venda"`, `"discard"`, `"no"` (alone) -> `intent = "cancel"`
- `"no, 300"`, `"change amount to 300"`, `"make it 300 deposit"` -> `intent = "edit"`, return updated `items` and new `readback_text` for re-confirmation.

### Unintelligible / Silent Input
- If transcript is empty or no member/transaction can be extracted -> return `intent = "unclear"`, `items = []`, and `readback_text = "I did not catch that clearly. Please tap and repeat the member name and amount."`

---

## 8. Shared Function & API Contracts

### Shared Contract in `backend/voice_services.py` (DO NOT CHANGE SIGNATURES)

```python
async def process_voice_input(
    audio_bytes: bytes | None,
    filename: str | None,
    text: str | None,
    members: list[str],
    rules: dict,
    active_draft: dict | None = None,
) -> dict:
    """
    Returns dict matching VoiceParseResponse:
    {
      "ai_mode": "live" | "demo_fallback",
      "transcript": str,
      "intent": "new_entry" | "confirm" | "cancel" | "edit" | "unclear",
      "member": str | None,
      "needs_disambiguation": bool,
      "candidate_members": list[str],
      "items": [
        {
          "type": "thrift_deposit" | "internal_loan" | "loan_repayment" | "attendance_fine" | "late_fine" | "trip_fund",
          "amount": float,
          "tenure_months": int | None,
          "monthly_interest": float | None,
          "monthly_installment": float | None,
          "confidence": "high" | "low"
        }
      ],
      "remark": str | None,
      "readback_text": str,
      "audio_base64": str | None
    }
    """

async def generate_tts(text: str) -> str | None:
    """Returns base64 WAV from Sarvam bulbul:v4-flash, or None if SARVAM_API_KEY is missing/fails."""
```

### REST API Endpoints (`backend/main.py`)
Enable CORS (`allow_origins=["*"]`).

1. `GET /api/health` -> `{"status": "ok", "ai_mode": "live" | "demo_fallback"}`
2. `GET /api/state` -> Returns:
   - `group_name`, `ward`, `meeting_status` (`idle` | `active` | `ended`), `ai_mode`
   - `rules` (dict of preset rules)
   - `members` (list of 10 members with current balances, fines, overdue flag)
   - `transactions` (today's confirmed transactions, newest first)
   - `totals`: `total_thrift_today`, `total_repayments_today`, `total_fines_today`, `total_loans_disbursed_today`, `bank_deposit_total`, `trip_fund_total`
   - `panchasutra`: `{"score": int, "max_score": 5, "checks": {...}}`
3. `POST /api/meeting/start` -> Sets meeting `active`, builds opening spoken recap of previous week's total pooled savings, active loans, trip fund, and overdue members (`Radha, Geetha`), returns `{"summary_text": str, "audio_base64": str | None, "state": ...}`.
4. `POST /api/voice/parse` -> Accepts `multipart/form-data` (`audio`: UploadFile optional, `text`: Form str optional, `active_draft_json`: Form str optional). Calls `process_voice_input(...)` and returns `VoiceParseResponse`.
5. `POST /api/transactions/confirm` -> Accepts JSON `{member, items, remark}`. Commits to SQLite inside a transaction, updates member balances, returns updated `GET /api/state` payload + confirmation message.
6. `POST /api/transactions/undo` -> Reverses the last confirmed transaction batch, updates balances, returns updated state.
7. `POST /api/meeting/end` -> Sets meeting `ended`, speaks closing summary (cash collected, loans given, exact bank-deposit total, trip fund total, overdue list), returns `{"summary_text": str, "audio_base64": str | None, "state": ...}`.
8. `GET /api/export/csv` -> Returns `text/csv` download (`koottam_sreelekshmi_lokos.csv`) with columns:
   `Date,Group,Member,Transaction_Type,Amount_INR,Tenure_Months,Monthly_Interest_INR,Remark,Status`
9. `PUT /api/rules` -> Updates preset rules in SQLite and returns updated state.
10. `POST /api/reset` -> Drops/resets meeting transactions and restores initial 10-member seed balances and `idle` status.

---

## 9. Frontend Mobile-First UI Specification (Phase 2)

- **Layout:** Clean, high-contrast, single-screen mobile-first web app (`max-w-md mx-auto` on desktop, full width on mobile), large 48px+ tap targets.
- **TopBar (`TopBar.jsx`):**
  - Title: `Koottam — Sreelekshmi NHG`
  - Mode pill: Green `Live AI` vs. Amber `Demo Mode (Keyless)`
  - Icon buttons: `Rules` (opens `RulesModal`) and `Reset Demo`
  - Visual **5-Point Panchasutra Bank-Readiness Progress Bar** (`X/5`) with check labels.
- **Meeting Control Strip:**
  - When `idle`: Large primary button `"Start Meeting (Speak Opening Recap)"`.
  - When `active`: `"End Meeting & Speak Summary"` button.
  - When `ended`: Banner showing final Bank Deposit Total + `"Start New / Reset"`.
- **Voice Capture Panel (`VoiceRecorder.jsx`):**
  - Large central **Push-to-Talk Microphone Button** (tap to record, tap to stop, plus automatic 2-second silence auto-stop via Web Audio API `AnalyserNode`).
  - Animated audio waveform + live transcript box.
  - Directly underneath: 4 one-tap **Quick Manglish Sample Chips**:
    1. `"Leela, 200 deposit, 10 absent fine"`
    2. `"Beena, 5000 loan, 10 months"`
    3. `"Suma, 50 trip fund"`
    4. `"Radha, 500 loan return, remark paid late"`
  - Compact text input + Send button for noisy rooms or keyless testing without a mic.
- **Active Confirmation Card (`ConfirmationCard.jsx`):**
  - Appears immediately after `/api/voice/parse` while audio read-back plays via `useAudioPlayer.js` (plays `audio_base64` WAV if present, else `window.speechSynthesis` with `en-IN` voice at rate `0.95`).
  - Displays Member, parsed Items, Amounts, Auto-Calculated Interest/Installment, and Remark.
  - Highlights any `confidence === "low"` field in amber.
  - If `needs_disambiguation === true`, displays large tap buttons for each name in `candidate_members` (`"Did you mean Suma or Usha?"`).
  - Action buttons: **Confirm (Sheri)** (green), **Edit** (inline number/category tweak), **Retry Voice**, **Cancel**.
- **Ledger & Pinned Totals (`LedgerTable.jsx`):**
  - Pinned two-card summary strip: **Bank Deposit Total (₹)** and **Trip Fund (₹)**.
  - Scrollable 10-member table showing Name, Thrift (₹), Active Loan (₹), Fines (₹), and red `Overdue` badge.
  - Sticky footer actions: **Speak Summary**, **Undo Last**, **Export LokOS CSV**.

---

## 10. Docker Compose & Verification Checklist

### `docker-compose.yml` Requirements
- Service `backend`: builds `./backend`, exposes `8000:8000`, mounts volume for SQLite data, loads optional env vars (`SARVAM_API_KEY=${SARVAM_API_KEY:-}`, `GEMINI_API_KEY=${GEMINI_API_KEY:-}`) without requiring a `.env` file to exist.
- Service `frontend`: builds `./frontend`, exposes `3000:3000` (or `3000:80` via Nginx), depends on `backend`, proxies `/api/*` to `http://backend:8000`.

### Mandatory Verification Before Marking Done
1. Delete `.env` completely.
2. Run `docker compose up --build`.
3. Verify `GET http://localhost:8000/api/health` returns `{"status": "ok", "ai_mode": "demo_fallback"}`.
4. Verify `http://localhost:3000` loads cleanly with zero console errors.
5. Run through the full demo flow in Keyless Mode:
   - Start Meeting -> speaks opening recap.
   - Parse `"Leela, 200 deposit, 10 absent fine"` -> Confirm -> verify Bank Deposit Total = `₹210`.
   - Parse `"Beena, 5000 loan, 10 months"` -> verify auto-calculated ₹50/mo interest -> Confirm -> verify Bank Deposit Total = `₹-4790` (or test after deposits).
   - Parse `"Suma, 50 trip fund"` -> Confirm -> verify Trip Fund = `₹1500` and Bank Deposit Total is unchanged.
   - Parse `"Usha, 200 deposit"` / `"Sma, 200 deposit"` -> verify disambiguation buttons appear.
   - Test `Undo Last` and `Export LokOS CSV`.
6. Add `SARVAM_API_KEY` and `GEMINI_API_KEY` to local `.env` (gitignored), restart, and verify `ai_mode: "live"` with real spoken Manglish audio.