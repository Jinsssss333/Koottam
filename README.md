# Koottam

A voice-first meeting ledger for Kudumbashree neighbourhood groups in Kerala.
Secretaries speak naturally in Malayalam and English to prepare thrift deposits,
loans, repayments, fines, and trip-fund entries. Spoken readback lets members
check each draft before it is confirmed.

## Development workflow

- `main`: stable project baseline and documentation.
- `dev`: integration branch for development.
- `feat/backend-voice`: Branch 2 — Sarvam speech services, Gemini extraction,
  the keyless Manglish parser, and voice verification.

Create feature branches from `dev` and open feature pull requests against `dev`.
Promote integrated work from `dev` to `main` when ready. GitHub lists branches
separately; feature branches share history with `dev` rather than nesting inside it.

## Planned stack

Python 3.11, FastAPI, SQLite, Sarvam AI, Gemini, React, Vite, Tailwind CSS,
and Docker Compose. Keyless mode supports a demo without API credentials.

The active Branch 2 implementation and its test commands are on
`feat/backend-voice`. Never commit API keys.
