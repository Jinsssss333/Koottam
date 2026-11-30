from __future__ import annotations

import csv
import io
import json
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, Literal
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.responses import StreamingResponse, JSONResponse
from starlette.concurrency import run_in_threadpool
from .models import ConfirmTransactionRequest, RulesUpdateRequest, VoiceParseResponse

from backend import db
from backend.voice_services import generate_tts, process_voice_input

load_dotenv(Path(__file__).resolve().parents[1] / ".env")


def get_ai_mode() -> Literal["live", "demo_fallback"]:
    has_sarvam = bool(os.getenv("SARVAM_API_KEY", "").strip())
    has_gemini = bool(os.getenv("GEMINI_API_KEY", "").strip())
    return "live" if (has_sarvam and has_gemini) else "demo_fallback"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await run_in_threadpool(db.init_db)
    yield


app = FastAPI(
    title="Koottam — Voice-First Kudumbashree NHG Ledger API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(RequestValidationError)
async def invalid_request(_request, exc):
    # Avoid echoing invalid values (including non-JSON infinity) into the response.
    errors = [{key: error[key] for key in ('loc', 'msg', 'type')} for error in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": errors})


@app.exception_handler(db.MeetingConflict)
async def meeting_conflict(_request, exc):
    return JSONResponse(status_code=409, content={"detail": str(exc)})


@app.exception_handler(ValueError)
async def invalid_ledger_input(_request, exc):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


def _fmt_inr(val: float) -> str:
    return str(int(val)) if float(val).is_integer() else f"{val:.2f}"


@app.get("/api/health")
def health_check():
    return {"status": "ok", "ai_mode": get_ai_mode()}


@app.get("/api/state")
def get_state(has_pending_draft: bool = Query(default=False)):
    return db.get_full_state(ai_mode=get_ai_mode(), has_pending_draft=has_pending_draft)


@app.post("/api/meeting/start")
async def start_meeting():
    opening = await run_in_threadpool(db.start_meeting)
    state = await run_in_threadpool(db.get_full_state, get_ai_mode())

    total_savings = opening["savings"]
    total_active_loans = opening["loans"]
    trip_fund = opening["trip_fund"]
    overdue_members = opening["overdue"]
    overdue_text = (
        f"Overdue members to follow up today: {', '.join(overdue_members)}."
        if overdue_members
        else "No overdue members today."
    )

    summary_text = (
        f"Welcome to {state['group_name']} weekly meeting. "
        f"Previous closing pooled savings stand at {_fmt_inr(total_savings)} rupees. "
        f"Total active internal loans are {_fmt_inr(total_active_loans)} rupees. "
        f"The separate trip fund balance is {_fmt_inr(trip_fund)} rupees. "
        f"{overdue_text} You may begin calling out today's entries."
    )
    audio_base64 = await generate_tts(summary_text)
    return {
        "summary_text": summary_text,
        "audio_base64": audio_base64,
        "state": state,
    }


@app.post("/api/voice/parse", response_model=VoiceParseResponse)
async def voice_parse(
    audio: UploadFile | None = File(default=None),
    text: str | None = Form(default=None),
    active_draft_json: str | None = Form(default=None),
):
    members, rules, meeting_id, revision = await run_in_threadpool(db.voice_context)
    audio_bytes: bytes | None = None
    filename: str | None = None
    if audio is not None:
        audio_bytes = await audio.read(10 * 1024 * 1024 + 1)
        await audio.close()
        if len(audio_bytes) > 10 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="Audio must be at most 10 MB.")
        filename = audio.filename or "recording.webm"

    active_draft: dict[str, Any] | None = None
    if text and len(text) > 5000:
        raise HTTPException(status_code=413, detail="Text must be at most 5000 characters.")
    if active_draft_json and len(active_draft_json) > 20000:
        raise HTTPException(status_code=413, detail="Draft is too large.")
    if active_draft_json:
        try:
            active_draft = json.loads(active_draft_json)
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=400, detail=f"Invalid active_draft_json: {exc}") from exc

    if active_draft is not None and not isinstance(active_draft, dict):
        raise HTTPException(status_code=400, detail="active_draft_json must be an object.")

    result = await process_voice_input(
        audio_bytes=audio_bytes,
        filename=filename,
        text=text,
        members=members,
        rules=rules,
        active_draft=active_draft,
    )
    await run_in_threadpool(db.record_parse, result, meeting_id, revision)
    return result


@app.post("/api/transactions/confirm")
def confirm_transaction(payload: ConfirmTransactionRequest):
    batch_id, canonical_member = db.confirm_transactions(
        member_name=payload.member,
        items=[item.model_dump() for item in payload.items],
        remark=payload.remark,
    )

    state = db.get_full_state(ai_mode=get_ai_mode())
    return {
        "message": f"Confirmed {len(payload.items)} entry item(s) for {canonical_member}.",
        "batch_id": batch_id,
        **state,
    }


@app.post("/api/transactions/undo")
def undo_transaction():
    undone = db.undo_last_batch()
    if not undone:
        raise HTTPException(status_code=400, detail="No confirmed transactions available to undo.")

    state = db.get_full_state(ai_mode=get_ai_mode())
    return {
        "message": f"Undid last entry ({undone['items_removed']} item(s) for {undone['member']}).",
        "undone_batch_id": undone["batch_id"],
        **state,
    }


@app.post("/api/meeting/end")
async def end_meeting():
    await run_in_threadpool(db.end_meeting)
    state = await run_in_threadpool(db.get_full_state, get_ai_mode())
    totals = state["totals"]

    cash_collected = (
        totals["total_thrift_today"]
        + totals["total_repayments_today"]
        + totals["total_fines_today"]
    )
    overdue_members = [m["name"] for m in state["members"] if m["overdue"]]
    overdue_text = (
        f"Remaining overdue members: {', '.join(overdue_members)}."
        if overdue_members
        else "No overdue members remain."
    )

    summary_text = (
        f"{state['group_name']} meeting closed. "
        f"Total cash collected today is {_fmt_inr(cash_collected)} rupees. "
        f"New internal loans disbursed total {_fmt_inr(totals['total_loans_disbursed_today'])} rupees. "
        f"Net Sanchayika bank deposit total is {_fmt_inr(totals['bank_deposit_total'])} rupees. "
        f"The separate trip fund balance is {_fmt_inr(totals['trip_fund_total'])} rupees. "
        f"{overdue_text}"
    )
    audio_base64 = await generate_tts(summary_text)
    return {
        "summary_text": summary_text,
        "audio_base64": audio_base64,
        "state": state,
    }


@app.get("/api/export/csv")
def export_lokos_csv():
    def safe_text(value):
        value = str(value or "")
        return "'" + value if value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")) else value

    transactions = db.get_transactions(order_desc=False)

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Date",
            "Group",
            "Member",
            "Transaction_Type",
            "Amount_INR",
            "Tenure_Months",
            "Monthly_Interest_INR",
            "Remark",
            "Status",
        ]
    )

    for tx in transactions:
        # Legacy rows were stored in UTC; export their local meeting date too.
        timestamp = datetime.fromisoformat(tx["created_at"])
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        date_str = timestamp.astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat()
        writer.writerow(
            [
                date_str,
                db.GROUP_NAME,
                safe_text(tx["member"]),
                tx["type"],
                tx["amount"],
                "" if tx["tenure_months"] is None else tx["tenure_months"],
                "" if tx["monthly_interest"] is None else tx["monthly_interest"],
                safe_text(tx["remark"]),
                tx["status"],
            ]
        )

    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="koottam_sreelekshmi_lokos.csv"'
        },
    )


@app.get("/api/rules")
def read_rules() -> dict[str, float]:
    return db.get_rules()


@app.put("/api/rules")
def put_rules(payload: RulesUpdateRequest):
    db.update_rules(payload.model_dump(exclude_none=True))
    state = db.get_full_state(ai_mode=get_ai_mode())
    return {
        "message": "Group rules updated.",
        **state,
    }


@app.post("/api/reset")
def reset_demo():
    db.reset_db()
    state = db.get_full_state(ai_mode=get_ai_mode())
    return {
        "message": "Demo ledger reset to initial Sreelekshmi NHG seed state.",
        **state,
    }
