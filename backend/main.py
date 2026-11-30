from __future__ import annotations

import csv
import io
import json
import os
from contextlib import asynccontextmanager
from typing import Any, Literal

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from backend import db
from backend.voice_services import generate_tts, process_voice_input

load_dotenv()


def get_ai_mode() -> Literal["live", "demo_fallback"]:
    has_sarvam = bool(os.getenv("SARVAM_API_KEY", "").strip())
    has_gemini = bool(os.getenv("GEMINI_API_KEY", "").strip())
    return "live" if (has_sarvam and has_gemini) else "demo_fallback"


class ConfirmItemInput(BaseModel):
    type: Literal[
        "thrift_deposit",
        "internal_loan",
        "loan_repayment",
        "attendance_fine",
        "late_fine",
        "trip_fund",
    ]
    amount: float | None = Field(default=None, ge=0)
    tenure_months: int | None = Field(default=None, ge=1)
    monthly_interest: float | None = Field(default=None, ge=0)
    monthly_installment: float | None = Field(default=None, ge=0)
    confidence: str | None = "high"


class ConfirmTransactionRequest(BaseModel):
    member: str
    items: list[ConfirmItemInput]
    remark: str | None = None


class RulesUpdateRequest(BaseModel):
    weekly_thrift_default: float | None = Field(default=None, ge=0)
    attendance_fine: float | None = Field(default=None, ge=0)
    loan_interest_monthly_pct: float | None = Field(default=None, ge=0)
    late_repayment_fine: float | None = Field(default=None, ge=0)
    trip_fund_opening_balance: float | None = Field(default=None, ge=0)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    yield


app = FastAPI(
    title="Koottam — Voice-First Kudumbashree NHG Ledger API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _fmt_inr(val: float) -> str:
    return str(int(val)) if float(val).is_integer() else f"{val:.2f}"


@app.get("/api/health")
async def health_check():
    return {"status": "ok", "ai_mode": get_ai_mode()}


@app.get("/api/state")
async def get_state(has_pending_draft: bool = Query(default=False)):
    return db.get_full_state(ai_mode=get_ai_mode(), has_pending_draft=has_pending_draft)


@app.post("/api/meeting/start")
async def start_meeting():
    db.set_meeting_status("active")
    state = db.get_full_state(ai_mode=get_ai_mode())

    total_savings = sum(m["thrift_balance"] for m in state["members"])
    total_active_loans = sum(m["active_loan"] for m in state["members"])
    trip_fund = state["totals"]["trip_fund_total"]
    overdue_members = [m["name"] for m in state["members"] if m["overdue"]]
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


@app.post("/api/voice/parse")
async def voice_parse(
    audio: UploadFile | None = File(default=None),
    text: str | None = Form(default=None),
    active_draft_json: str | None = Form(default=None),
):
    audio_bytes: bytes | None = None
    filename: str | None = None
    if audio is not None:
        audio_bytes = await audio.read()
        filename = audio.filename or "recording.webm"

    active_draft: dict[str, Any] | None = None
    if active_draft_json:
        try:
            active_draft = json.loads(active_draft_json)
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=400, detail=f"Invalid active_draft_json: {exc}") from exc

    members = db.get_member_names()
    rules = db.get_rules()

    return await process_voice_input(
        audio_bytes=audio_bytes,
        filename=filename,
        text=text,
        members=members,
        rules=rules,
        active_draft=active_draft,
    )


@app.post("/api/transactions/confirm")
async def confirm_transaction(payload: ConfirmTransactionRequest):
    try:
        batch_id, canonical_member = db.confirm_transactions(
            member_name=payload.member,
            items=[item.model_dump() for item in payload.items],
            remark=payload.remark,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    state = db.get_full_state(ai_mode=get_ai_mode())
    return {
        "message": f"Confirmed {len(payload.items)} entry item(s) for {canonical_member}.",
        "batch_id": batch_id,
        **state,
    }


@app.post("/api/transactions/undo")
async def undo_transaction():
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
    db.set_meeting_status("ended")
    state = db.get_full_state(ai_mode=get_ai_mode())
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
        else "All member repayments are up to date."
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
async def export_lokos_csv():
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
        date_str = tx["created_at"][:10] if tx["created_at"] else ""
        writer.writerow(
            [
                date_str,
                db.GROUP_NAME,
                tx["member"],
                tx["type"],
                tx["amount"],
                "" if tx["tenure_months"] is None else tx["tenure_months"],
                "" if tx["monthly_interest"] is None else tx["monthly_interest"],
                tx["remark"] or "",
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


@app.put("/api/rules")
async def put_rules(payload: RulesUpdateRequest):
    db.update_rules(payload.model_dump(exclude_none=True))
    state = db.get_full_state(ai_mode=get_ai_mode())
    return {
        "message": "Group rules updated.",
        **state,
    }


@app.post("/api/reset")
async def reset_demo():
    db.reset_db()
    state = db.get_full_state(ai_mode=get_ai_mode())
    return {
        "message": "Demo ledger reset to initial Sreelekshmi NHG seed state.",
        **state,
    }