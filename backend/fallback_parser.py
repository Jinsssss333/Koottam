"""Dependency-free parsing and financial normalization for Koottam drafts.

This module only prepares drafts. It never writes or confirms a ledger entry.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from difflib import SequenceMatcher
from typing import Any

RETRY_TEXT = "I did not catch that clearly. Please tap and repeat the member name and amount."
NUMBER_WORDS = {
    "pathu": 10, "ten": 10, "irupathu": 20, "twenty": 20,
    "anpathu": 50, "fifty": 50, "nooru": 100, "hundred": 100,
    "one hundred": 100, "irunnooru": 200, "two hundred": 200,
    "munnooru": 300, "three hundred": 300, "anjooru": 500,
    "five hundred": 500, "aayiram": 1000, "thousand": 1000,
    "one thousand": 1000, "randaayiram": 2000, "two thousand": 2000,
    "anjaayiram": 5000, "five thousand": 5000,
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "eleven": 11,
    "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
    "thirty": 30, "forty": 40, "sixty": 60, "seventy": 70,
    "eighty": 80, "ninety": 90,

}
SYNONYMS = {
    "thrift_deposit": ("thrift deposit", "deposit", "saving", "savings", "thrift", "nikshepam", "adachu", "cash"),
    "internal_loan": ("internal loan", "loan", "vaaypa", "kadam"),
    "loan_repayment": ("loan return", "loan repayment", "vaaypa thirichu", "paid back", "repayment", "installment", "instalment", "return", "thirichu"),
    "attendance_fine": ("absent fine", "attendance fine", "vannilla", "absent", "pizha", "fine"),
    "late_fine": ("late fine", "late", "vaiki", "delayed"),
    "trip_fund": ("trip fund", "trip", "yathra", "tour"),
}
LABELS = {
    "thrift_deposit": "deposit", "internal_loan": "loan", "loan_repayment": "loan repayment",
    "attendance_fine": "absent fine", "late_fine": "late fine", "trip_fund": "trip fund",
}
DEFAULTS = {
    "thrift_deposit": ("weekly_thrift_default", 200),
    "attendance_fine": ("attendance_fine", 10),
    "late_fine": ("late_repayment_fine", 20),
}
WORD_PATTERN = re.compile(r"\b(?:" + "|".join(re.escape(w) for w in sorted(NUMBER_WORDS, key=len, reverse=True)) + r")\b")
PHRASE_TYPES = {phrase: kind for kind, phrases in SYNONYMS.items() for phrase in phrases}
MARKER_PATTERN = re.compile(r"\b(?:" + "|".join(re.escape(w) for w in sorted(PHRASE_TYPES, key=len, reverse=True)) + r")\b")
NUMBER_PATTERN = re.compile(
    r"(?<![\w.,])[+-]?(?:\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})+,\d{3}|\d+|(?=\.\d))"
    r"(?:\.\d+)?(?![\w]|[.,]\d)"
)
TENURE_PATTERN = re.compile(r"(?<![\w.,])([+-]?\d+(?:\.\d+)?)\s*(?:months?|mo|maasam)\b")
NEGATION_PATTERN = re.compile(r"\b(?:no|not|never|don't|didn't|didnt|venda)\b")
UNSUPPORTED_NUMBER_PATTERN = re.compile(r"\b(?:half|quarter|point|percent|percentage|crore|million|billion)\b|[%/]")


def normalize_number_words(text: str) -> str:
    """Normalize required Manglish words and simple English cardinal phrases.

    Compound English phrases follow the usual hundred/thousand/lakh grouping.
    Ambiguous runs (such as 'two three') are rejected rather than summed.
    """
    text = text.lower().replace("−", "-")
    english = set("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety hundred thousand lakh".split())
    vocabulary = "|".join(sorted(english, key=len, reverse=True))
    pattern = re.compile(rf"\b(?:{vocabulary})(?:(?:[ -]+|\s+and\s+)(?:{vocabulary}))*\b")

    def convert(match):
        words = re.split(r"[ -]+", match.group())
        words = [w for w in words if w != "and"]
        total = group = 0
        previous = None
        last_scale = 1000000
        for word in words:
            if word in {"thousand", "lakh"}:
                scale = 1000 if word == "thousand" else 100000
                if scale >= last_scale or previous in {"thousand", "lakh"}:
                    raise ValueError("Ambiguous number")
                total += (group or 1) * scale
                group, last_scale = 0, scale
            elif word == "hundred":
                if previous == "hundred" or group >= 10:
                    raise ValueError("Ambiguous hundreds")
                group = (group or 1) * 100
            else:
                value = NUMBER_WORDS[word]
                if previous and previous not in {"hundred", "thousand", "lakh"}:
                    prior = NUMBER_WORDS[previous]
                    if not (prior >= 20 and prior % 10 == 0 and 0 < value < 10):
                        raise ValueError("Ambiguous number sequence")
                group += value
            previous = word
        return str(total + group)

    text = pattern.sub(convert, text)
    text = WORD_PATTERN.sub(lambda m: str(NUMBER_WORDS[m.group()]), text)
    return re.sub(r"\b(?:minus|negative)\s+(?=\d)", "-", text)


def _money_text(amount: float) -> str:
    return format(Decimal(str(amount)), ".2f").rstrip("0").rstrip(".")



def empty_result(text: str | None = None) -> dict[str, Any]:
    return {"ai_mode": "demo_fallback", "transcript": (text or "").strip(), "intent": "unclear",
            "member": None, "needs_disambiguation": False, "candidate_members": [], "items": [],
            "remark": None, "readback_text": RETRY_TEXT, "audio_base64": None}


def _decimal(value: Any, *, allow_zero: bool = False) -> Decimal:
    if isinstance(value, bool):
        raise ValueError("A number is required")
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError("Invalid number") from exc
    if not number.is_finite() or number < 0 or (not allow_zero and number == 0):
        raise ValueError("A positive finite number is required")
    return number


def normalize_items(items: list[dict], rules: dict) -> list[dict]:
    """Validate an entire batch, apply omitted defaults, and recompute loan math.

    Reject the whole draft if any item is invalid; never silently drop money.
    """
    if not isinstance(items, list) or not items:
        raise ValueError("No items")
    normalized = []
    for raw in items:
        if not isinstance(raw, dict) or raw.get("type") not in SYNONYMS:
            raise ValueError("Unknown transaction type")
        kind = raw["type"]
        amount = raw.get("amount")
        if amount is None and kind in DEFAULTS:
            key, default = DEFAULTS[kind]
            amount = rules.get(key, default)
        amount = _decimal(amount)
        try:
            amount = amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if amount <= 0:
                raise ValueError("Amount rounds to zero")
            item = {"type": kind, "amount": float(amount), "tenure_months": None,
                    "monthly_interest": None, "monthly_installment": None,
                    "confidence": "high" if raw.get("confidence", "high") == "high" else "low"}
            if kind == "internal_loan":
                tenure = _decimal(raw.get("tenure_months") if raw.get("tenure_months") is not None else 10)
                if tenure != tenure.to_integral_value():
                    raise ValueError("Tenure must be whole months")
                rate = _decimal(rules.get("loan_interest_monthly_pct", 1), allow_zero=True)
                interest = (amount * rate / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                installment = (amount / tenure + interest).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                item.update(tenure_months=int(tenure), monthly_interest=float(interest), monthly_installment=float(installment))
        except (InvalidOperation, OverflowError) as exc:
            raise ValueError("Invalid financial value") from exc
        normalized.append(item)
    return normalized


def build_readback(member: str, items: list[dict], remark: str | None = None) -> str:
    parts = [f"{_money_text(item['amount'])} rupees {LABELS[item['type']]}" for item in items]
    result = f"{member}, " + " and ".join(parts) + "."
    for item in items:
        if item["type"] == "internal_loan":
            result += (f" For {item['tenure_months']} months, monthly interest is {_money_text(item['monthly_interest'])} rupees"
                       f" and monthly installment is {_money_text(item['monthly_installment'])} rupees.")
    if remark:
        result += f" Remark: {remark}."
    return result + " Is that correct?"


def match_member(text: str, members: list[str]) -> tuple[str | None, bool, list[str]]:
    """Match only possible names, excluding amounts and transaction vocabulary."""
    exact = [m for m in members if re.search(rf"(?<!\w){re.escape(m)}(?!\w)", text, re.I)]
    if len(exact) == 1:
        return exact[0], False, []
    if len(exact) > 1:
        return None, True, exact
    ignored = set("and for rupees rs inr months month mo maasam please paid has pay give gave to from the a".split())
    ignored.update(word for phrase in PHRASE_TYPES for word in phrase.split())
    ignored.update(word for phrase in NUMBER_WORDS for word in phrase.split())
    tokens = [t for t in re.findall(r"[a-z]+", text.lower()) if t not in ignored]
    ranked = sorted(((max((SequenceMatcher(None, t, m.lower()).ratio() for t in tokens), default=0), m)
                     for m in members), key=lambda pair: -pair[0])
    if not ranked or ranked[0][0] < 0.50:
        return None, False, []
    score, name = ranked[0]
    close = [m for s, m in ranked if s >= 0.50 and score - s <= 0.12]
    # Short abbreviations such as Sma need a name choice even with a strong ratio.
    short = any(len(t) < 4 and SequenceMatcher(None, t, name.lower()).ratio() == score for t in tokens)
    if score < 0.75 or len(close) > 1 or short:
        return None, True, close[:3]
    return name, False, []


def _parse_items(text: str, rules: dict) -> list[dict]:
    if NEGATION_PATTERN.search(text) or UNSUPPORTED_NUMBER_PATTERN.search(text):
        raise ValueError("Unclear financial statement")
    tenures = list(TENURE_PATTERN.finditer(text))
    if len(tenures) > 1:
        raise ValueError("Multiple tenures")
    tenure = tenures[0].group(1) if tenures else None
    if tenures:
        text = text[:tenures[0].start()] + " " * len(tenures[0].group()) + text[tenures[0].end():]
    if re.search(r"\b(?:months?|mo|maasam)\b", text):
        raise ValueError("Unrecognized tenure")
    # Adjacent synonyms describe one item: 'cash deposit', 'vannilla pizha'.
    markers = []
    for match in MARKER_PATTERN.finditer(text):
        kind = PHRASE_TYPES[match.group()]
        if markers and markers[-1][2] == kind and not text[markers[-1][1]:match.start()].strip():
            markers[-1] = (markers[-1][0], match.end(), kind)
        else:
            markers.append((match.start(), match.end(), kind))
    if not markers:
        raise ValueError("No transaction")
    if tenure is not None and sum(m[2] == "internal_loan" for m in markers) != 1:
        raise ValueError("Tenure has no unique loan")
    numbers = list(NUMBER_PATTERN.finditer(text))
    if re.search(r"\d", NUMBER_PATTERN.sub("", text)):
        raise ValueError("Unrecognized numeric format")
    before = bool(numbers and numbers[0].start() < markers[0][0])
    amounts: dict[int, str] = {}
    for number in numbers:
        choices = []
        for index, (start, end, _) in enumerate(markers):
            left, right = sorted((number.start(), start))
            if any(left < other[0] < right for other in markers):
                continue
            gap = text[number.end():start] if number.end() <= start else text[end:number.start()]
            boundaries = len(re.findall(r"[,;]|\band\b", gap))
            distance = len(re.findall(r"\w+", gap))
            preferred = (number.start() < start) == before
            choices.append(((boundaries, distance, not preferred), index))
        if not choices:
            raise ValueError("Unassigned amount")
        _, index = min(choices)
        if index in amounts:
            raise ValueError("Multiple amounts for one transaction")
        amounts[index] = number.group().replace(",", "")
    raw = [{"type": kind, "amount": amounts.get(i),
            "tenure_months": tenure if kind == "internal_loan" else None}
           for i, (_, _, kind) in enumerate(markers)]
    return normalize_items(raw, rules)


def parse_draft_command(text: str, members: list[str], rules: dict, draft: dict) -> dict | None:
    if not isinstance(draft, dict):
        return empty_result(text)
    # Saaras codemix can return these commands in Malayalam script.
    spoken = text.lower().strip(" .,!?।")
    native_commands = {"ശരി": "sheri", "ശെരി": "sheri", "അതെ": "yes",
                       "വേണ്ട": "venda", "വേണ്ടാ": "venda", "റദ്ദാക്കുക": "cancel", "ഇല്ല": "no"}
    command_text = native_commands.get(spoken, text.lower())
    command_text = re.sub(r"^അല്ല[\s,]+", "no, ", command_text)
    normalized = re.sub(r"[^\w ]", " ", command_text).strip()
    normalized = " ".join(normalized.split())
    base = empty_result(text)
    if normalized in {"cancel", "venda", "discard", "no"}:
        base.update(intent="cancel", readback_text="Entry cancelled.")
        return base
    confirm = normalized in {"correct", "sheri", "yes", "ok", "okay", "confirm"}
    edit = re.match(r"^(?:no[\s,]+|change (?:the )?amount to\s+|make it\s+)", command_text)
    if not (confirm or edit):
        return None
    if draft.get("member") not in members or draft.get("needs_disambiguation"):
        base["readback_text"] = "Please choose the member before confirming or editing this entry."
        return base
    try:
        items = normalize_items(draft.get("items", []), rules)
        if edit:
            content = normalize_number_words(command_text[edit.end():])
            if (UNSUPPORTED_NUMBER_PATTERN.search(content) or NEGATION_PATTERN.search(content)
                    or re.search(r"\d", NUMBER_PATTERN.sub("", content))):
                raise ValueError("Unclear correction")
            nums = list(NUMBER_PATTERN.finditer(content))
            targets = {PHRASE_TYPES[m.group()] for m in MARKER_PATTERN.finditer(content)}
            indices = [i for i, item in enumerate(items) if not targets or item["type"] in targets]
            if len(nums) != 1 or len(indices) != 1:
                base["readback_text"] = "Please say which amount to change, for example, make it 300 deposit."
                return base
            items[indices[0]]["amount"] = nums[0].group().replace(",", "")
            items = normalize_items(items, rules)
        base.update(intent="confirm" if confirm else "edit", member=draft["member"], items=items,
                    remark=draft.get("remark"), readback_text="Please confirm this entry." if confirm else build_readback(draft["member"], items, draft.get("remark")))
    except (ValueError, TypeError):
        pass
    return base


def parse_manglish(text: str | None, members: list[str], rules: dict[str, Any], active_draft: dict | None = None) -> dict:
    """Parse text into the shared response contract without third-party packages."""
    base = empty_result(text)
    transcript = base["transcript"]
    if not transcript:
        return base
    if active_draft is not None:
        command = parse_draft_command(transcript, members, rules, active_draft)
        if command is not None:
            return command
    parts = re.split(r"\bremark\b\s*[:,-]?\s*", transcript, maxsplit=1, flags=re.I)
    remark = parts[1].strip() or None if len(parts) > 1 else None
    exact_names = [m for m in members if re.search(rf"(?<!\w){re.escape(m)}(?!\w)", parts[0], re.I)]
    if len(exact_names) > 1:
        base["readback_text"] = "Please record one member at a time. Say the member name and amount again."
        return base
    try:
        normalized = normalize_number_words(parts[0])
        member, ambiguous, candidates = match_member(normalized, members)
        items = _parse_items(normalized, rules)
    except (ValueError, TypeError):
        return base
    if not member and not ambiguous:
        return base
    if ambiguous:
        base.update(intent="new_entry", items=items, remark=remark, needs_disambiguation=True, candidate_members=candidates,
                    readback_text="Did you mean " + " or ".join(candidates) + "?")
    else:
        exact = re.search(rf"(?<!\w){re.escape(member)}(?!\w)", parts[0], re.I)
        if not exact:
            for item in items:
                item["confidence"] = "low"
        base.update(intent="new_entry", member=member, items=items, remark=remark, readback_text=build_readback(member, items, remark))
    return base
