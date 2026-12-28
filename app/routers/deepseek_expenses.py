"""DeepSeek remaining balance and daily expense report for the current tenant."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import get_tenant_context
from app.core.exceptions import AppError, raise_http
from app.core.tenant_context import TenantContext
from app.db.session import get_db
from app.schemas.deepseek_expense import DeepSeekExpenseReportOut
from app.services.deepseek_expense_service import DeepSeekExpenseService

router = APIRouter(prefix="/deepseek", tags=["deepseek"])


@router.get("/expenses", response_model=DeepSeekExpenseReportOut)
def get_deepseek_expenses(
    days: int = Query(default=30, ge=1, le=90),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> DeepSeekExpenseReportOut:
    """Return remaining DeepSeek balance and spend grouped by UTC day."""
    try:
        return DeepSeekExpenseService(db, tenant_id=ctx.tenant.id).get_report(days)
    except AppError as exc:
        raise_http(exc)
