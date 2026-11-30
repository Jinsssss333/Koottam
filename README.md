# Koottam

A voice-first meeting ledger for Kudumbashree neighbourhood groups. Malayalam
and English speech prepares thrift, loan, repayment, fine, and trip-fund drafts.
Every financial entry requires a separate confirmation before it reaches the ledger.

The merged backend is on `feat/backend`. Feature pull requests target `dev`;
validated releases move from `dev` to `main`. The product contract is in
[KOOTTAM_SPEC.md](KOOTTAM_SPEC.md). The frontend is the next phase.

## Start the backend

Open `Koottam.code-workspace`, or open the folder containing this README and
`docker-compose.yml`. This is the Git root (the checkout may be inside another
folder also named Koottam).

```bash
docker compose up --build
```

No `.env` or API keys are required. API: <http://localhost:8000>; Swagger:
<http://localhost:8000/docs>. SQLite lives at `/app/data/koottam.db` in the
`koottam_data` volume and survives restarts. `docker compose down` keeps it.
There is no frontend service or page on port 3000 yet.

For live speech, copy `.env.example` to `.env`, set `SARVAM_API_KEY` and
`GEMINI_API_KEY` locally, then recreate the service with `docker compose up -d`.
Never commit `.env`. Models are Saaras v4, Gemini 3.5 Flash Lite, and Bulbul v4 Flash.
A provider failure falls back to local text parsing or browser TTS; audio alone
needs working STT. `ai_mode` on a parse response identifies its extraction mode;
the health/state mode reports whether both provider keys are configured.

For development without Docker, use Python 3.11:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
KOOTTAM_DB_PATH=./data/koottam.db uvicorn backend.main:app --reload --port 8000
```

## Verification

```bash
docker compose exec backend python -m unittest backend.test_backend backend.test_voice -v
docker compose exec backend python backend/test_voice.py --check-config
docker compose exec backend python backend/test_voice.py --list-phrases
```

The offline suite uses temporary databases and mocked remote HTTP responses;
it does not reset application data or make paid provider calls. It exercises the
real API, SQLite, and Gemini SDK serializer. It covers the ₹210 deposit/fine,
₹-4,790 balance after a ₹5,000 loan, ₹1,500 separate trip fund, exact batch undo,
CSV, persistence, migration, rule validation, concurrency, and draft commands.

Real provider acceptance is separate and requires keys:

```bash
docker compose exec backend python backend/test_voice.py --live-text
# After mounting/copying ten human recordings into the container:
docker compose exec backend python backend/test_voice.py --live --audio-dir /recordings --report /tmp/voice-live.json
```

`--live-text` verifies Gemini/TTS only. Full `--live` requires all ten audio
recordings listed by `--list-phrases` and tests STT without a text backup. Missing
keys/files fail preflight; a skipped test cannot count as a live pass. These
commands make billable calls. Keep recordings and keys outside Git.

## Frontend API contract

- `GET /api/state` provides members, current meeting transactions, totals, rules,
  mode, and Panchasutra checks. `meeting_id` and `has_pending_draft` are additive
  fields for the meeting UI.
- `POST /api/meeting/start` starts a meeting and returns its opening recap and
  state. Repeating start during the same meeting preserves the original recap.
- `POST /api/voice/parse` takes multipart `text` and/or `audio`, plus optional
  `active_draft_json`. It returns the shared `VoiceParseResponse` in Swagger.
  Parsing, edits, and spoken confirmation commands never write financial entries.
- Show the confirmation card and play `audio_base64` as WAV, or use browser
  speech synthesis for `readback_text` if audio is null. Resolve name ambiguity
  before confirmation. An exact roster spelling such as Usha is not ambiguous;
  an uncertain spelling such as Sma requires selection.
- On explicit confirmation (button or `intent="confirm"`), POST only
  `{member, items, remark}` to `/api/transactions/confirm`. Interest/installments
  are always recalculated using group rules. Zero/negative, nonfinite, fractional
  tenure, and amounts below paise precision are rejected. Omitted thrift/fine
  amounts use the preset. Rules for thrift/fines must be positive; interest and
  the trip opening balance may be zero.
- To cancel a draft, call parse with `text="cancel"` and `active_draft_json` set
  to the draft (or `{}`). This clears the persisted pending flag. An unclear
  correction leaves the existing draft pending. `intent="edit"` needs another
  confirmation. Cancel discarded drafts before leaving the meeting screen.
- `POST /api/transactions/undo` reverses the last whole batch in the active
  meeting, including previous loan/overdue values. It cannot undo prior meetings.
- `POST /api/meeting/end` returns the closing recap and state. Pending drafts
  must be confirmed/cancelled first. Entries and undo are rejected after closing.
- Starting after closing begins a new meeting: bank totals reset, member balances
  persist, and the separate trip fund rolls into its new opening balance. Older
  transactions remain stored. `*_today` totals refer to the current meeting,
  including meetings that span midnight. Timestamps/CSV dates use India time.
- `GET /api/export/csv` exports the current meeting using the specified columns.
  Spreadsheet formula prefixes in text are escaped. This is the project's
  LokOS-oriented format; compatibility with an actual LokOS import is unverified.
- `PUT /api/rules` updates known group rules; cancel/confirm pending drafts first.
- `POST /api/reset` is an explicit demo reset that erases ledger history and
  restores all ten seeded members, rules, and idle status.

Validation errors return 400/422; meeting-state conflicts return 409; oversized
input returns 413. On a 409 after parsing, refresh state and retry the entry.
Audio is capped at 10 MB; use clips under 30 seconds for the configured STT API.
The optional `has_pending_draft` state query can mark an unsent local draft as
pending, but cannot clear a server-tracked draft.

## Existing databases

Startup migrates the original schema in place. Its balances and transactions
are preserved and assigned to one legacy meeting because the old schema had
no meeting identifiers. Historical meeting boundaries cannot be reconstructed.
The backend serializes ledger writes and reads each displayed state in a single
SQLite transaction. Back up real group data before adopting a new application
version; the current seed/reset workflow is intended for the hackathon demo.

Gemini extraction uses `gemini-3.5-flash-lite`, verified with the configured key.
The originally specified 2.5 Flash returned 404; 3.8 Flash returned 503 under
high demand. Flash Lite preserves the same structured draft and validation flow.
