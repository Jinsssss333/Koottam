"""Deterministic, keyless Manglish parser for Koottam voice entries."""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any


RETRY_TEXT = "I did not catch that clearly. Please tap and repeat the member name and amount."

NUMBER_WORDS = {
    "pathu": 10, "ten": 10,
    "irupathu": 20, "twenty": 20,
    "anpathu": 50, "fifty": 50,
    "nooru": 100, "hundred": 100,
    "one hundred": 100, "irunnooru": 200, "two hundred": 200,
    "munnooru": 300, "three hundred": 300,
    "anjooru": 500, "five hundred": 500,
    "aayiram": 1000, "thousand": 1000, "one thousand": 1000,
    "randaayiram": 2000, "two thousand": 2000,
    "anjaayiram": 5000, "five thousand": 5000,
}

SYNONYMS = {
    "thrift_deposit": ("thrift deposit", "deposit", "saving", "savings", "thrift", "nikshepam", "adachu", "cash"),
    "internal_loan": ("internal loan", "loan", "vaaypa", "kadam"),
    "loan_repayment": ("loan return", "paid back", "repayment", "installment", "instalment", "return", "thirichu"),
    "attendance_fine": ("absent fine", "attendance fine", "vannilla", "absent", "pizha", "fine"),
    "late_fine": ("late fine", "late", "vaiki", "delayed"),
    "trip_fund": ("trip fund", "trip", "yathra", "tour"),
}


def _number_matches(text: str) -> list[tuple[int, int, float]]:
    matches: list[tuple[int, int, float]] = []
    for phrase, value in sorted(NUMBER_WORDS.items(), key=lambda pair: -len(pair[0])):
        for match in re.finditer(rf"(?<!\w){re.escape(phrase)}(?!\w)", text):
            matches.append((match.start(), match.end(), float(value)))
    for match in re.finditer(r"(?<!\w)\d+(?:[,.]\d+)?(?!\w)", text):
        try:
            matches.append((match.start(), match.end(), float(match.group().replace(",", ""))))
        except ValueError:
            pass
    # Prefer longer spoken-number matches and avoid double-counting their component words.
    matches.sort(key=lambda item: (item[0], -(item[1] - item[0])))
    kept: list[tuple[int, int, float]] = []
    for item in matches:
        if any(item[0] < end and item[1] > start for start, end, _ in kept):
            continue
        kept.append(item)
    return sorted(kept)


def _best_member(text: str, members: list[str]) -> tuple[str | None, bool, list[str]]:
    lowered = text.lower()
    exact = [member for member in members if re.search(rf"(?<!\w){re.escape(member.lower())}(?!\w)", lowered)]
    if len(exact) == 1:
        return exact[0], False, []
    if len(exact) > 1:
        return None, True, exact[:3]
    tokens = re.findall(r"[a-z]+", lowered)
    candidates: list[tuple[float, str]] = []
    for member in members:
        score = max((SequenceMatcher(None, token, member.lower()).ratio() for token in tokens), default=0)
        candidates.append((score, member))
    candidates.sort(reverse=True)
    if not candidates:
        return None, False, []
    best_score, best_name = candidates[0]
    runner_score = candidates[1][0] if len(candidates) > 1 else 0
    if (0.50 <= best_score < 0.75) or (best_score >= 0.50 and best_score - runner_score <= 0.12):
        return None, True, [name for score, name in candidates[:3] if score >= max(0.50, best_score - 0.12)]
    if best_score >= 0.75:
        return best_name, False, []
    return None, False, []


def _intent_command(text: str, active_draft: dict[str, Any] | None) -> dict[str, Any] | None:
    if active_draft is None:
        return None
    normalized = re.sub(r"[^a-z0-9 ]", " ", text.lower()).strip()
    if normalized in {"correct", "sheri", "yes", "ok", "okay", "confirm"}:
        return {"intent": "confirm", "member": active_draft.get("member"), "items": active_draft.get("items", []), "readback_text": "Confirmed."}
    if normalized in {"cancel", "venda", "discard", "no"}:
        return {"intent": "cancel", "member": active_draft.get("member"), "items": [], "readback_text": "Entry cancelled."}
    edit = re.search(r"(?:no[\s,]+|change (?:the )?amount to |make it )([\w,.]+)", text.lower())
    if edit:
        nums = _number_matches(edit.group(1))
        amount = nums[0][2] if nums else None
        if amount is not None:
            items = [dict(item) for item in active_draft.get("items", [])]
            if items:
                items[0]["amount"] = amount
                member = active_draft.get("member")
                return {"intent": "edit", "member": member, "items": items, "readback_text": f"{member or 'Member'}, {amount:g} rupees. Please confirm."}
    return None


def parse_manglish(text: str | None, members: list[str], rules: dict[str, Any], active_draft: dict[str, Any] | None = None) -> dict[str, Any]:
    """Parse text locally and return the common voice-service response shape."""
    transcript = (text or "").strip()
    base: dict[str, Any] = {
        "ai_mode": "demo_fallback", "transcript": transcript, "intent": "unclear", "member": None,
        "needs_disambiguation": False, "candidate_members": [], "items": [], "remark": None,
        "readback_text": RETRY_TEXT, "audio_base64": None,
    }
    if not transcript:
        return base
    command = _intent_command(transcript, active_draft)
    if command:
        base.update(command)
        return base

    member, ambiguous, candidates = _best_member(transcript, members)
    base["member"] = member
    base["needs_disambiguation"] = ambiguous
    base["candidate_members"] = candidates
    if ambiguous:
        base["readback_text"] = "Did you mean " + " or ".join(candidates[:2]) + "?"
        return base

    lowered = transcript.lower()
    markers: list[tuple[int, int, str]] = []
    for kind, words in SYNONYMS.items():
        for word in words:
            for match in re.finditer(rf"(?<!\w){re.escape(word)}(?!\w)", lowered):
                markers.append((match.start(), match.end(), kind))
    # Keep the most specific synonym where phrases overlap (for example, "trip fund").
    markers.sort(key=lambda item: (item[0], -(item[1] - item[0])))
    filtered: list[tuple[int, int, str]] = []
    for marker in markers:
        if any(marker[0] < end and marker[1] > start for start, end, _ in filtered):
            continue
        filtered.append(marker)
    filtered.sort()
    numbers = _number_matches(lowered)
    items: list[dict[str, Any]] = []
    for index, (start, end, kind) in enumerate(filtered):
        prev_end = filtered[index - 1][1] if index else 0
        next_start = filtered[index + 1][0] if index + 1 < len(filtered) else len(lowered)
        left_bound = (prev_end + start) // 2
        right_bound = (end + next_start) // 2
        nearby = [num for num in numbers if left_bound <= num[0] < right_bound]
        amount = min(nearby, key=lambda num: min(abs(num[0] - start), abs(num[0] - end)))[2] if nearby else None
        defaults = {
            "thrift_deposit": rules.get("weekly_thrift_default", 200),
            "attendance_fine": rules.get("attendance_fine", 10),
            "late_fine": rules.get("late_repayment_fine", 20),
        }
        if amount is None and kind in defaults:
            amount = float(defaults[kind])
        if amount is None:
            continue
        tenure_match = re.search(r"(\d+|" + "|".join(map(re.escape, NUMBER_WORDS)) + r")\s*(?:month|months|mo)\b", lowered)
        tenure = int(float(tenure_match.group(1))) if tenure_match and tenure_match.group(1).isdigit() else (NUMBER_WORDS.get(tenure_match.group(1), 10) if tenure_match else (10 if kind == "internal_loan" else None))
        interest = round(amount * float(rules.get("loan_interest_monthly_pct", 1)) / 100, 2) if kind == "internal_loan" else None
        item = {"type": kind, "amount": float(amount), "tenure_months": tenure if kind == "internal_loan" else None,
                "monthly_interest": interest, "monthly_installment": round(amount / tenure + interest, 2) if kind == "internal_loan" and tenure else None,
                "confidence": "high" if member else "low"}
        items.append(item)

    if not member or not items:
        return base
    base.update(intent="new_entry", items=items)
    base["remark"] = "late" if re.search(r"\b(?:late|vaiki|paid late)\b", lowered) else None
    labels = {"thrift_deposit": "deposit", "internal_loan": "loan", "loan_repayment": "loan repayment", "attendance_fine": "absent fine", "late_fine": "late fine", "trip_fund": "trip fund"}
    parts = [f"{member}, {item['amount']:g} rupees {labels[item['type']]}" for item in items]
    loan = next((item for item in items if item["type"] == "internal_loan"), None)
    if loan:
        parts.append(f"monthly interest {loan['monthly_interest']:g} rupees and installment {loan['monthly_installment']:g} rupees for {loan['tenure_months']} months")
    base["readback_text"] = ". ".join(parts) + ". Is that correct?"
    return base

