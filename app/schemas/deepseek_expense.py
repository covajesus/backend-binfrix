"""DTOs for the DeepSeek expense report."""

from pydantic import BaseModel, Field


class DeepSeekBalanceOut(BaseModel):
    currency: str = "USD"
    total_balance: str = "0.00"
    granted_balance: str = "0.00"
    topped_up_balance: str = "0.00"


class DeepSeekExpenseDayOut(BaseModel):
    date: str
    spend: str = "0.00"
    currency: str = "USD"
    opening_balance: str = "0.00"
    closing_balance: str = "0.00"
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    requests: int = 0


class DeepSeekExpenseReportOut(BaseModel):
    configured: bool = False
    is_available: bool = False
    balance: DeepSeekBalanceOut = Field(default_factory=DeepSeekBalanceOut)
    today_spend: str = "0.00"
    period_spend: str = "0.00"
    period_tokens: int = 0
    days: list[DeepSeekExpenseDayOut] = Field(default_factory=list)
    balance_source: str = "deepseek_user_balance"
    daily_spend_source: str = "balance_snapshots"
