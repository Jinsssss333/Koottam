"""Shared API schemas. Financial calculations always run server-side."""
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field

TransactionType = Literal['thrift_deposit', 'internal_loan', 'loan_repayment', 'attendance_fine', 'late_fine', 'trip_fund']
PositiveAmount = Annotated[float, Field(strict=True, gt=0, allow_inf_nan=False)]
NonnegativeAmount = Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)]


class InputModel(BaseModel):
    model_config = ConfigDict(extra='forbid')


class ConfirmItemInput(InputModel):
    type: TransactionType
    amount: PositiveAmount | None = None
    tenure_months: Annotated[int, Field(strict=True, ge=1)] | None = None
    # Accepted for compatibility with a confirmation card, but never trusted.
    monthly_interest: NonnegativeAmount | None = None
    monthly_installment: NonnegativeAmount | None = None
    confidence: Literal['high', 'low'] = 'high'


class ConfirmTransactionRequest(InputModel):
    member: str = Field(min_length=1, max_length=100)
    items: list[ConfirmItemInput] = Field(min_length=1, max_length=30)
    remark: str | None = Field(default=None, max_length=1000)


class RulesUpdateRequest(InputModel):
    weekly_thrift_default: PositiveAmount | None = None
    attendance_fine: PositiveAmount | None = None
    late_repayment_fine: PositiveAmount | None = None
    loan_interest_monthly_pct: NonnegativeAmount | None = None
    trip_fund_opening_balance: NonnegativeAmount | None = None


class VoiceItem(BaseModel):
    type: TransactionType
    amount: PositiveAmount
    tenure_months: int | None = None
    monthly_interest: NonnegativeAmount | None = None
    monthly_installment: NonnegativeAmount | None = None
    confidence: Literal['high', 'low']


class VoiceParseResponse(BaseModel):
    ai_mode: Literal['live', 'demo_fallback']
    transcript: str
    intent: Literal['new_entry', 'confirm', 'cancel', 'edit', 'unclear']
    member: str | None
    needs_disambiguation: bool
    candidate_members: list[str]
    items: list[VoiceItem]
    remark: str | None
    readback_text: str
    audio_base64: str | None
