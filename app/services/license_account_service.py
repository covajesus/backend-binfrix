"""Tenant license billing, payment proofs, deactivation, and store closure."""

from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy.orm import Session, joinedload

from app.core.exceptions import AppError, NotFoundError
from app.models.license import TenantLicense
from app.models.license_account import LicensePaymentProof, TenantLicenseAccount
from app.models.platform_product import PlatformProduct
from app.models.store_settings import StoreSettings
from app.models.tenant import Tenant
from app.schemas.license_account import (
    LicenseAccountOut,
    LicenseLineOut,
    LicenseProofOut,
    StoreAvailabilityOut,
)
from app.services.base import BaseService
from app.services.media_service import MediaService
from app.utils.license_access import (
    CHAT_CLOSED_DEACTIVATION,
    CHAT_CLOSED_PAYMENT,
    STORE_CLOSED_DEACTIVATION_MESSAGE,
    STORE_CLOSED_DEACTIVATION_TITLE,
    STORE_CLOSED_PAYMENT_MESSAGE,
    STORE_CLOSED_PAYMENT_TITLE,
    deactivation_closes_store,
    ecommerce_license,
    license_phase,
)
from app.utils.license_billing import add_calendar_month
from app.utils.money import format_money

PURPOSE_RENEWAL = "renewal"
PURPOSE_DEACTIVATION = "deactivation"
STATUS_PENDING = "pending"
STATUS_APPROVED = "approved"
STATUS_REJECTED = "rejected"


def _currency_symbol(currency: str) -> str:
    code = (currency or "").strip().upper()
    if code == "HNL":
        return "L"
    if code == "CLP":
        return "$"
    return code


class LicenseAccountService(BaseService):
    """Computes grace, lock, debt, and handles proofs plus deactivation."""

    def account_for_tenant(self, tenant_id: str) -> LicenseAccountOut:
        tenant = self.db.get(Tenant, tenant_id)
        if tenant is None:
            raise NotFoundError("Cliente no encontrado")
        return self._account_out(tenant)

    def availability_for_slug(self, slug: str) -> StoreAvailabilityOut:
        tenant = (
            self.db.query(Tenant)
            .filter(Tenant.slug == slug, Tenant.status == "active")
            .first()
        )
        if tenant is None:
            raise NotFoundError("Tienda no encontrada")
        return self._availability(tenant)

    def availability_for_id(self, tenant_id: str) -> StoreAvailabilityOut:
        tenant = (
            self.db.query(Tenant)
            .filter(Tenant.id == tenant_id, Tenant.status == "active")
            .first()
        )
        if tenant is None:
            raise NotFoundError("Tienda no encontrada")
        return self._availability(tenant)

    def availability_for_host(self, hostname: str) -> StoreAvailabilityOut:
        from app.services.store_custom_domain_service import StoreCustomDomainService

        row = StoreCustomDomainService(self.db).resolve_active_hostname(hostname)
        tenant = self.db.get(Tenant, row.tenant_id)
        if tenant is None or tenant.status != "active":
            raise NotFoundError("Tienda no encontrada")
        return self._availability(tenant)

    def store_is_closed(self, tenant_id: str) -> bool:
        tenant = self.db.get(Tenant, tenant_id)
        if tenant is None:
            return True
        return self._account_out(tenant).store_closed

    def admin_is_locked(self, tenant_id: str) -> bool:
        tenant = self.db.get(Tenant, tenant_id)
        if tenant is None:
            return True
        return self._account_out(tenant).admin_locked

    def closed_chat_message(self, tenant_id: str) -> str:
        account = self.account_for_tenant(tenant_id)
        if account.deactivation_status != "none":
            return CHAT_CLOSED_DEACTIVATION
        return CHAT_CLOSED_PAYMENT

    def request_deactivation(self, tenant_id: str) -> LicenseAccountOut:
        """Close the store as soon as the tenant asks to leave."""
        tenant = self._require_tenant(tenant_id)
        account = self._account_row(tenant.id)
        if account.deactivation_status == "completed":
            raise AppError("La desvinculación ya fue completada.")
        if account.deactivation_status == "none":
            account.deactivation_status = "requested"
            account.deactivation_requested_at = datetime.now(timezone.utc)
            self.db.add(account)
            self.commit()
        return self._account_out(tenant)

    def upload_proof(self, tenant_id: str, purpose: str, content: bytes) -> LicenseAccountOut:
        tenant = self._require_tenant(tenant_id)
        account_out = self._account_out(tenant)
        kind = (purpose or PURPOSE_RENEWAL).strip().lower()
        if kind not in {PURPOSE_RENEWAL, PURPOSE_DEACTIVATION}:
            raise AppError("El tipo de pago no es válido.")
        if kind == PURPOSE_DEACTIVATION and account_out.deactivation_status == "none":
            raise AppError("Primero debes solicitar la desvinculación.")
        if kind == PURPOSE_RENEWAL and account_out.phase == "current":
            raise AppError("La licencia todavía está vigente.")
        file_url = MediaService().save_bytes(content)
        amount = (
            account_out.deactivation_amount
            if kind == PURPOSE_DEACTIVATION
            else account_out.debt_amount
        )
        proof = LicensePaymentProof(
            tenant_id=tenant.id,
            purpose=kind,
            amount=amount,
            currency=account_out.currency,
            file_url=file_url,
            status=STATUS_PENDING,
        )
        self.db.add(proof)
        if kind == PURPOSE_DEACTIVATION:
            account = self._account_row(tenant.id)
            account.deactivation_status = "payment_submitted"
            self.db.add(account)
        self.commit()
        return self._account_out(tenant)

    def list_proofs(self) -> list[LicenseProofOut]:
        rows = (
            self.db.query(LicensePaymentProof)
            .order_by(LicensePaymentProof.created_at.desc())
            .all()
        )
        tenants = {
            row.id: row.name
            for row in self.db.query(Tenant).filter(
                Tenant.id.in_({proof.tenant_id for proof in rows} or {""})
            )
        }
        return [self._proof_out(row, tenants.get(row.tenant_id, "")) for row in rows]

    def review_proof(self, proof_id: str, status: str, notes: str = "") -> LicenseProofOut:
        proof = self.db.get(LicensePaymentProof, proof_id)
        if proof is None:
            raise NotFoundError("Comprobante no encontrado")
        decision = (status or "").strip().lower()
        if decision not in {STATUS_APPROVED, STATUS_REJECTED}:
            raise AppError("El estado del comprobante no es válido.")
        if proof.status != STATUS_PENDING:
            raise AppError("Este comprobante ya fue revisado.")
        proof.status = decision
        proof.notes = (notes or "").strip()
        proof.reviewed_at = datetime.now(timezone.utc)
        self.db.add(proof)
        if decision == STATUS_APPROVED and proof.purpose == PURPOSE_RENEWAL:
            self._reactivate_licenses(proof.tenant_id)
        if decision == STATUS_APPROVED and proof.purpose == PURPOSE_DEACTIVATION:
            self._complete_unlink(proof.tenant_id)
        self.commit()
        tenant = self.db.get(Tenant, proof.tenant_id)
        return self._proof_out(proof, tenant.name if tenant else "")

    def delete_proof(self, proof_id: str) -> None:
        """Remove a pending or rejected proof. Approved payments stay as history."""
        proof = self.db.get(LicensePaymentProof, proof_id)
        if proof is None:
            raise NotFoundError("Comprobante no encontrado")
        if proof.status == STATUS_APPROVED:
            raise AppError("No se puede eliminar un comprobante aprobado.")
        self.db.delete(proof)
        self.commit()

    def user_limit_for_tenant(self, tenant_id: str) -> int:
        settings = (
            self.db.query(StoreSettings)
            .filter(StoreSettings.tenant_id == tenant_id)
            .first()
        )
        if settings and (
            settings.whatsapp_bot_enabled
            or settings.facebook_bot_enabled
            or settings.instagram_bot_enabled
        ):
            return 3
        return 1

    def _availability(self, tenant: Tenant) -> StoreAvailabilityOut:
        account = self._account_out(tenant)
        if not account.store_closed:
            return StoreAvailabilityOut(closed=False, store_name=tenant.name)
        deactivation = account.deactivation_status != "none"
        return StoreAvailabilityOut(
            closed=True,
            reason="deactivation" if deactivation else "payment",
            title=(
                STORE_CLOSED_DEACTIVATION_TITLE
                if deactivation
                else STORE_CLOSED_PAYMENT_TITLE
            ),
            message=(
                STORE_CLOSED_DEACTIVATION_MESSAGE
                if deactivation
                else STORE_CLOSED_PAYMENT_MESSAGE
            ),
            store_name=tenant.name,
        )

    def _account_out(self, tenant: Tenant) -> LicenseAccountOut:
        licenses = self._licenses(tenant.id)
        settings = (
            self.db.query(StoreSettings)
            .filter(StoreSettings.tenant_id == tenant.id)
            .first()
        )
        currency = (
            (getattr(settings, "google_shopping_currency", None) or "CLP").strip().upper()
            or "CLP"
        )
        symbol = _currency_symbol(currency)
        account = self._account_row(tenant.id, create=False)
        deactivation_status = account.deactivation_status if account else "none"
        governing = ecommerce_license(licenses)
        phase = license_phase(governing)
        store_closed = phase.name != "current" or deactivation_closes_store(deactivation_status)
        admin_locked = phase.name in {"locked", "inactive"} or deactivation_closes_store(
            deactivation_status
        )
        if governing is None:
            store_closed = True
            admin_locked = True
            phase_name = "inactive"
        else:
            phase_name = phase.name

        debt_amount = 0
        if phase_name in {"grace", "locked"}:
            debt_amount = sum(
                self._license_monthly_amount(row)
                for row in licenses
                if row.status == "active" and license_phase(row).name in {"grace", "locked"}
            )
        deactivation_amount = sum(
            self._license_monthly_amount(row) * 12 for row in licenses if row.status == "active"
        )
        expired_message = ""
        lock_message = ""
        if deactivation_status != "none":
            lock_message = (
                "Solicitaste la desvinculación. La tienda quedó cerrada. "
                "Para que Binfrix realice la desvinculación de Facebook, Instagram y WhatsApp, "
                "debes pagar el valor de las licencias activas por un año completo."
            )
        elif phase_name == "grace":
            expired_message = (
                "Tu licencia está vencida. Tienes 2 días de gracia para regularizar el pago. "
                "Mientras tanto la tienda permanece cerrada."
            )
        elif phase_name in {"locked", "inactive"}:
            lock_message = (
                "Tu licencia está vencida. Regulariza el pago para reactivar el servicio."
            )

        products = {row.id: row for row in self.db.query(PlatformProduct).all()}
        lines = []
        for row in licenses:
            row_phase = license_phase(row)
            product = products.get(row.platform_product_id)
            monthly_amount = self._license_monthly_amount(row)
            lines.append(
                LicenseLineOut(
                    id=row.id,
                    product_id=row.platform_product_id,
                    product_name=product.name if product else row.platform_product_id,
                    status=row.status,
                    ends_at=row.ends_at,
                    days_remaining=row_phase.days_remaining,
                    monthly_amount=monthly_amount,
                    monthly_amount_label=self._amount_label(monthly_amount, symbol, currency),
                    phase=row_phase.name,
                )
            )
        proofs = (
            self.db.query(LicensePaymentProof)
            .filter(LicensePaymentProof.tenant_id == tenant.id)
            .order_by(LicensePaymentProof.created_at.desc())
            .all()
        )
        return LicenseAccountOut(
            phase=phase_name,
            admin_locked=admin_locked,
            store_closed=store_closed,
            grace_days_left=phase.grace_days_left if governing else 0,
            days_remaining=phase.days_remaining if governing else None,
            ends_at=governing.ends_at if governing else None,
            expired_message=expired_message,
            lock_message=lock_message,
            debt_amount=debt_amount,
            debt_label=self._amount_label(debt_amount, symbol, currency),
            deactivation_amount=deactivation_amount,
            deactivation_label=self._amount_label(deactivation_amount, symbol, currency),
            currency=currency,
            deactivation_status=deactivation_status,
            user_limit=self.user_limit_for_tenant(tenant.id),
            licenses=lines,
            proofs=[self._proof_out(row, tenant.name) for row in proofs],
        )

    def _license_monthly_amount(self, row: TenantLicense) -> int:
        """Use the license amount when set; otherwise the platform product price."""
        license_amount = int(row.monthly_amount or 0)
        if license_amount > 0:
            return license_amount
        product = row.platform_product or self.db.get(PlatformProduct, row.platform_product_id)
        return int(getattr(product, "monthly_amount", 0) or 0)

    def _amount_label(self, amount: int, symbol: str, currency: str) -> str:
        if amount <= 0:
            return "Monto según la licencia contratada"
        return format_money(amount, symbol, currency=currency)

    def _licenses(self, tenant_id: str) -> list[TenantLicense]:
        return (
            self.db.query(TenantLicense)
            .options(joinedload(TenantLicense.platform_product))
            .filter(TenantLicense.tenant_id == tenant_id)
            .all()
        )

    def _account_row(self, tenant_id: str, create: bool = True) -> TenantLicenseAccount | None:
        row = (
            self.db.query(TenantLicenseAccount)
            .filter(TenantLicenseAccount.tenant_id == tenant_id)
            .first()
        )
        if row is None and create:
            row = TenantLicenseAccount(tenant_id=tenant_id, deactivation_status="none")
            self.db.add(row)
            self.db.flush()
        return row

    def _require_tenant(self, tenant_id: str) -> Tenant:
        tenant = self.db.get(Tenant, tenant_id)
        if tenant is None:
            raise NotFoundError("Cliente no encontrado")
        return tenant

    def _proof_out(self, row: LicensePaymentProof, client_name: str) -> LicenseProofOut:
        symbol = _currency_symbol(row.currency)
        return LicenseProofOut(
            id=row.id,
            tenant_id=row.tenant_id,
            client_name=client_name,
            purpose=row.purpose,
            amount=int(row.amount or 0),
            amount_label=self._amount_label(int(row.amount or 0), symbol, row.currency),
            currency=row.currency,
            file_url=row.file_url,
            status=row.status,
            notes=row.notes or "",
            created_at=row.created_at,
            reviewed_at=row.reviewed_at,
        )

    def _reactivate_licenses(self, tenant_id: str) -> None:
        today = date.today()
        for row in self._licenses(tenant_id):
            if row.status not in {"active", "expired"}:
                continue
            row.status = "active"
            start = row.ends_at if row.ends_at and row.ends_at >= today else today
            row.ends_at = add_calendar_month(start)
            self.db.add(row)

    def _complete_unlink(self, tenant_id: str) -> None:
        """Disconnect messaging channels after the deactivation payment is approved."""
        settings = (
            self.db.query(StoreSettings)
            .filter(StoreSettings.tenant_id == tenant_id)
            .first()
        )
        if settings is not None:
            settings.whatsapp_bot_enabled = False
            settings.whatsapp_cloud_enabled = False
            settings.whatsapp_meta_access_token = ""
            settings.whatsapp_phone_number_id = ""
            settings.facebook_bot_enabled = False
            settings.instagram_bot_enabled = False
            settings.facebook_messenger_enabled = False
            settings.instagram_messaging_enabled = False
            settings.facebook_page_access_token = ""
            self.db.add(settings)
        account = self._account_row(tenant_id)
        if account is not None:
            account.deactivation_status = "completed"
            account.unlink_completed_at = datetime.now(timezone.utc)
            self.db.add(account)
        for row in self._licenses(tenant_id):
            row.status = "suspended"
            self.db.add(row)
