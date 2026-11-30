# Koottam

A voice-first meeting ledger for Kudumbashree neighbourhood groups in Kerala.
Secretaries speak naturally in Malayalam and English to prepare thrift deposits,
loans, repayments, fines, and trip-fund entries. Spoken readback lets members
check each draft before it is confirmed.

## Development workflow

- `main`: stable project baseline and documentation.
- `dev`: integration branch for development.
- `feat/backend`: combined backend API, ledger, voice services, and voice verification.

Create feature branches from `dev` and open feature pull requests against `dev`.
Promote integrated work from `dev` to `main` when ready. GitHub lists branches
separately; feature branches share history with `dev` rather than nesting inside it.

## Planned stack

Python 3.11, FastAPI, SQLite, Sarvam AI, Gemini, React, Vite, Tailwind CSS,
and Docker Compose. Keyless mode supports a demo without API credentials.

The active Branch 2 implementation and its test commands are on
`feat/backend`. Never commit API keys.

## Open the project

Open `Koottam.code-workspace` in VS Code, or open the folder containing this
README and `docker-compose.yml`. That folder is the Git repository root.
Run Git, Docker Compose, and the commands below from that folder.

```bash
git status
docker compose up --build
python backend/test_voice.py
```

The backend source and Dockerfile belong in `backend/`; Compose belongs at the
repository root. The frontend has not been added yet.
