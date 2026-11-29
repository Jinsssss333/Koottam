"""Sarvam/Gemini voice pipeline with a deterministic no-key fallback."""

from __future__ import annotations

import json
import os
from typing import Any

try:  # Supports imports from either the backend working directory or repo root.
    from .fallback_parser import parse_manglish
except ImportError:
    from fallback_parser import parse_manglish

SARVAM_STT_URL = "https://api.sarvam.ai/speech-to-text"
SARVAM_TTS_URL = "https://api.sarvam.ai/text-to-speech"
SARVAM_KEYTERMS = [
    "Leela", "Beena", "Suma", "Bindu", "Radha", "Mini", "Sheela", "Usha", "Geetha", "Kavitha",
    "Kudumbashree", "nikshepam", "vaaypa", "pizha", "thrift", "trip fund",
]


def _fallback(text: str | None, members: list[str], rules: dict[str, Any], active_draft: dict[str, Any] | None) -> dict[str, Any]:
    return parse_manglish(text, members, rules, active_draft)


async def _transcribe(audio_bytes: bytes, filename: str | None) -> str:
    api_key = os.getenv("SARVAM_API_KEY", "").strip()
    if not api_key or not audio_bytes:
        return ""
    try:
        import httpx

        data = [("model", "saaras:v4"), ("mode", "codemix"), ("language_code", "ml-IN")]
        data.extend(("keyterms", term) for term in SARVAM_KEYTERMS)
        files = {"file": (filename or "speech.webm", audio_bytes, "application/octet-stream")}
        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.post(SARVAM_STT_URL, headers={"api-subscription-key": api_key}, data=data, files=files)
            response.raise_for_status()
        return str(response.json().get("transcript", "")).strip()
    except Exception:
        return ""


async def _extract_with_gemini(text: str, members: list[str], rules: dict[str, Any]) -> dict[str, Any] | None:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None
    try:
        from google import genai
        from google.genai import types
        from pydantic import BaseModel, Field

        class EntryItem(BaseModel):
            type: str = Field(description="One of thrift_deposit, internal_loan, loan_repayment, attendance_fine, late_fine, trip_fund")
            amount: float
            tenure_months: int | None = None
            monthly_interest: float | None = None
            monthly_installment: float | None = None
            confidence: str = "high"

        class Extraction(BaseModel):
            intent: str = "new_entry"
            member: str | None = None
            needs_disambiguation: bool = False
            candidate_members: list[str] = []
            items: list[EntryItem] = []
            remark: str | None = None
            readback_text: str = ""

        prompt = f"""Extract this Kudumbashree NHG meeting utterance into structured ledger entries.
Roster: {members}. Rules: {json.dumps(rules, ensure_ascii=False)}.
Utterance: {text!r}
Understand Malayalam transliterations and synonyms: nikshepam/deposit, vaaypa/loan, pizha/fine, vannilla/absent, yathra/trip, thirichu/return.
Extract every item in a multi-item utterance. Apply default thrift {rules.get('weekly_thrift_default', 200)}, attendance fine {rules.get('attendance_fine', 10)}, and late fine {rules.get('late_repayment_fine', 20)} if omitted.
For a loan use 10 months if tenure is omitted, monthly interest = amount * {rules.get('loan_interest_monthly_pct', 1)}%, and installment = principal/tenure + monthly interest. Never invent a member; mark uncertain names for disambiguation. Return a short clear English spoken readback."""
        client = genai.Client(api_key=api_key)
        result = await client.aio.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json", response_schema=Extraction),
        )
        parsed = result.parsed
        if parsed is None:
            return None
        payload = parsed.model_dump()
        payload["items"] = [item.model_dump() if hasattr(item, "model_dump") else dict(item) for item in payload.get("items", [])]
        return payload
    except Exception:
        return None


def _apply_rules(payload: dict[str, Any], rules: dict[str, Any]) -> dict[str, Any]:
    valid_types = {"thrift_deposit", "internal_loan", "loan_repayment", "attendance_fine", "late_fine", "trip_fund"}
    defaults = {"thrift_deposit": rules.get("weekly_thrift_default", 200), "attendance_fine": rules.get("attendance_fine", 10), "late_fine": rules.get("late_repayment_fine", 20)}
    cleaned: list[dict[str, Any]] = []
    for raw in payload.get("items", []):
        if not isinstance(raw, dict) or raw.get("type") not in valid_types:
            continue
        item = {"type": raw["type"], "amount": float(raw.get("amount", defaults.get(raw["type"], 0))),
                "tenure_months": raw.get("tenure_months"), "monthly_interest": raw.get("monthly_interest"),
                "monthly_installment": raw.get("monthly_installment"), "confidence": raw.get("confidence", "low")}
        if item["type"] == "internal_loan":
            item["tenure_months"] = int(item["tenure_months"] or 10)
            item["monthly_interest"] = round(item["amount"] * float(rules.get("loan_interest_monthly_pct", 1)) / 100, 2)
            item["monthly_installment"] = round(item["amount"] / item["tenure_months"] + item["monthly_interest"], 2)
        cleaned.append(item)
    payload["items"] = cleaned
    return payload


async def process_voice_input(
    audio_bytes: bytes | None,
    filename: str | None,
    text: str | None,
    members: list[str],
    rules: dict,
    active_draft: dict | None = None,
) -> dict:
    """Transcribe/extract an utterance, or parse locally when credentials are absent."""
    transcript = (text or "").strip()
    if audio_bytes:
        transcript = await _transcribe(audio_bytes, filename) or transcript

    # Voice-command handling is deterministic and avoids asking an LLM to infer state.
    command = _fallback(transcript, members, rules, active_draft)
    if active_draft and command["intent"] in {"confirm", "cancel", "edit"}:
        return command

    extracted = await _extract_with_gemini(transcript, members, rules) if transcript else None
    if extracted is None:
        return _fallback(transcript, members, rules, active_draft)

    result = {
        "ai_mode": "live", "transcript": transcript,
        "intent": extracted.get("intent", "new_entry"), "member": extracted.get("member"),
        "needs_disambiguation": bool(extracted.get("needs_disambiguation", False)),
        "candidate_members": list(extracted.get("candidate_members") or []),
        "items": extracted.get("items", []), "remark": extracted.get("remark"),
        "readback_text": extracted.get("readback_text") or "Please confirm this entry.", "audio_base64": None,
    }
    result = _apply_rules(result, rules)
    if result["member"] not in members:
        result["member"] = None
        result["needs_disambiguation"] = bool(result["candidate_members"])
    if not result["member"] or not result["items"]:
        result["intent"] = "unclear"
        result["items"] = []
        if result["needs_disambiguation"] and result["candidate_members"]:
            result["readback_text"] = "Did you mean " + " or ".join(result["candidate_members"][:2]) + "?"
        else:
            result["readback_text"] = "I did not catch that clearly. Please tap and repeat the member name and amount."
    else:
        audio = await generate_tts(result["readback_text"])
        result["audio_base64"] = audio
    return result


async def generate_tts(text: str) -> str | None:
    """Generate an Indian-English spoken readback as base64 WAV when Sarvam is configured."""
    api_key = os.getenv("SARVAM_API_KEY", "").strip()
    if not api_key or not text.strip():
        return None
    try:
        import httpx

        body = {"text": text, "language_code": "en-IN", "model": "bulbul:v4-flash", "speaker": "simran_en_customer", "pace": 0.92}
        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.post(SARVAM_TTS_URL, headers={"api-subscription-key": api_key}, json=body)
            response.raise_for_status()
        audios = response.json().get("audios") or []
        return str(audios[0]) if audios else None
    except Exception:
        return None

