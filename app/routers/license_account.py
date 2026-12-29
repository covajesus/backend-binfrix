"""Tenant license account and platform payment-proof review."""

from fastapi import APIRouter, Depends, File, Form, UploadFile, status
from sqlalchemy.orm import Session

from app.core.deps import get_tenant_context_allow_locked, require_platform_admin
from app.core.exceptions import AppError, raise_http
from app.core.tenant_context import TenantContext
from app.db.session import get_db
from app.models.user import User
from app.schemas.license_account import LicenseAccountOut, LicenseProofOut, LicenseProofReview
from app.services.license_account_service import LicenseAccountService

router = APIRouter(tags=["license-account"])


@router.get("/license-account", response_model=LicenseAccountOut)
def get_license_account(
    ctx: TenantContext = Depends(get_tenant_context_allow_locked),
    db: Session = Depends(get_db),
) -> LicenseAccountOut:
    try:
        return LicenseAccountService(db).account_for_tenant(ctx.tenant.id)
    except AppError as exc:
        raise_http(exc)


@router.post("/license-account/deactivation", response_model=LicenseAccountOut)
def request_license_deactivation(
    ctx: TenantContext = Depends(get_tenant_context_allow_locked),
    db: Session = Depends(get_db),
) -> LicenseAccountOut:
    try:
        return LicenseAccountService(db).request_deactivation(ctx.tenant.id)
    except AppError as exc:
        raise_http(exc)


@router.post("/license-account/payment-proof", response_model=LicenseAccountOut)
async def upload_license_payment_proof(
    purpose: str = Form(default="renewal"),
    file: UploadFile = File(...),
    ctx: TenantContext = Depends(get_tenant_context_allow_locked),
    db: Session = Depends(get_db),
) -> LicenseAccountOut:
    content = await file.read()
    try:
        return LicenseAccountService(db).upload_proof(ctx.tenant.id, purpose, content)
    except AppError as exc:
        raise_http(exc)


@router.get("/platform/license-payment-proofs", response_model=list[LicenseProofOut])
def list_platform_license_payment_proofs(
    _: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> list[LicenseProofOut]:
    return LicenseAccountService(db).list_proofs()


@router.patch("/platform/license-payment-proofs/{proof_id}", response_model=LicenseProofOut)
def review_platform_license_payment_proof(
    proof_id: str,
    payload: LicenseProofReview,
    _: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> LicenseProofOut:
    try:
        return LicenseAccountService(db).review_proof(proof_id, payload.status, payload.notes)
    except AppError as exc:
        raise_http(exc)


@router.delete(
    "/platform/license-payment-proofs/{proof_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_platform_license_payment_proof(
    proof_id: str,
    _: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> None:
    try:
        LicenseAccountService(db).delete_proof(proof_id)
    except AppError as exc:
        raise_http(exc)
