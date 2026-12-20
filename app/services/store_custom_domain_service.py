"""Attach, verify, and resolve merchant custom storefront domains."""

from __future__ import annotations

import secrets
from datetime import datetime, timezone

import httpx

from app.config import get_settings
from app.core.exceptions import AppError, ConflictError, NotFoundError
from app.models.store_custom_domain import StoreCustomDomain
from app.models.tenant import Tenant
from app.repositories.store_custom_domain_repository import StoreCustomDomainRepository
from app.schemas.store_custom_domain import DnsRecordOut, StoreCustomDomainOut
from app.services.base import BaseService
from app.services.custom_domain_cache import invalidate_custom_domain_cache
from app.services.store_settings_service import StoreSettingsService
from app.utils.custom_domains import (
    hostname_aliases,
    is_apex_hostname,
    is_valid_custom_hostname,
    normalize_hostname,
    relative_dns_name,
)
from app.utils.dns_lookup import lookup_ips, lookup_txt


class StoreCustomDomainService(BaseService):
    """Merchant custom domains: DNS instructions, verification, and host lookup."""

    def __init__(self, db, tenant_id: str | None = None):
        super().__init__(db)
        self.tenant_id = tenant_id
        self.settings = get_settings()
        self.repo = StoreCustomDomainRepository(db, tenant_id=tenant_id)

    def _cname_target(self) -> str:
        return self.settings.storefront_cname_target.strip().lower().rstrip(".")

    def _platform_store_url(self, slug: str) -> str:
        return f"https://{slug}.binfrix.io"

    def _server_ipv4(self) -> str:
        return self.settings.storefront_server_ipv4.strip()

    def _dns_records(self, hostname: str, token: str) -> list[DnsRecordOut]:
        server_ip = self._server_ipv4()
        records: list[DnsRecordOut] = []
        if is_apex_hostname(hostname):
            records.append(DnsRecordOut(type="A", name="@", host=hostname, value=server_ip))
            records.append(
                DnsRecordOut(type="A", name="www", host=f"www.{hostname}", value=server_ip)
            )
        elif hostname.startswith("www.") and is_apex_hostname(hostname[4:]):
            apex = hostname[4:]
            records.append(DnsRecordOut(type="A", name="@", host=apex, value=server_ip))
            records.append(DnsRecordOut(type="A", name="www", host=hostname, value=server_ip))
        else:
            records.append(
                DnsRecordOut(
                    type="A",
                    name=relative_dns_name(hostname),
                    host=hostname,
                    value=server_ip,
                )
            )
        records.append(
            DnsRecordOut(
                type="TXT",
                name=f"_binfrix.{hostname}",
                host=f"_binfrix.{hostname}",
                value=f"binfrix-verify={token}",
            )
        )
        return records

    def _serialize(self, row: StoreCustomDomain | None) -> StoreCustomDomainOut:
        target = self._cname_target()
        if row is None:
            return StoreCustomDomainOut(cname_target=target, status="none")
        storefront_url = (
            f"https://{row.hostname}" if row.status == "active" else ""
        )
        return StoreCustomDomainOut(
            hostname=row.hostname,
            status=row.status,
            cname_target=target,
            storefront_url=storefront_url,
            dns_records=self._dns_records(row.hostname, row.verification_token),
            last_error=row.last_error or "",
            verified_at=row.verified_at,
        )

    def get_domain(self) -> StoreCustomDomainOut:
        row = self.repo.get_for_tenant()
        if row is not None and row.status == "pending":
            self._verify_row(row, persist=True)
            row = self.repo.get_for_tenant()
        return self._serialize(row)

    def attach_domain(self, raw_hostname: str) -> StoreCustomDomainOut:
        hostname = normalize_hostname(raw_hostname)
        if not is_valid_custom_hostname(hostname):
            raise AppError("El dominio no es válido. Usa un host como www.mitienda.com", 400)

        for candidate in hostname_aliases(hostname):
            taken = self.repo.find_by_hostname(candidate)
            if taken is not None and taken.tenant_id != self.tenant_id:
                raise ConflictError("Ese dominio ya está conectado a otra tienda")

        row = self.repo.get_for_tenant()
        token = secrets.token_hex(16)
        if row is None:
            row = StoreCustomDomain(
                tenant_id=self.tenant_id or "",
                hostname=hostname,
                status="pending",
                verification_token=token,
            )
            self.repo.add(row)
        else:
            row.hostname = hostname
            row.status = "pending"
            row.verification_token = token
            row.last_error = ""
            row.verified_at = None

        self.commit()
        invalidate_custom_domain_cache()
        self._verify_row(row, persist=True)
        return self._serialize(self.repo.get_for_tenant())

    def verify_domain(self) -> StoreCustomDomainOut:
        row = self.repo.get_for_tenant()
        if row is None:
            raise NotFoundError("No hay un dominio personalizado configurado")
        self._verify_row(row, persist=True)
        return self._serialize(self.repo.get_for_tenant())

    def remove_domain(self) -> StoreCustomDomainOut:
        row = self.repo.get_for_tenant()
        if row is None:
            return self._serialize(None)
        tenant = self.db.get(Tenant, row.tenant_id)
        self.repo.delete(row)
        if tenant is not None:
            StoreSettingsService(self.db, tenant_id=tenant.id).update_settings_store_url(
                self._platform_store_url(tenant.slug)
            )
        self.commit()
        invalidate_custom_domain_cache()
        return self._serialize(None)

    def resolve_active_hostname(self, raw_hostname: str) -> StoreCustomDomain:
        hostname = normalize_hostname(raw_hostname)
        row = StoreCustomDomainRepository(self.db).find_by_hostname_or_alias(hostname)
        if row is None:
            raise NotFoundError("Tienda no encontrada")
        if row.status != "active":
            self._verify_row(row, persist=True)
        if row.status != "active":
            raise NotFoundError("Tienda no encontrada")
        return row

    def tls_allowed(self, raw_hostname: str) -> bool:
        """Caddy on-demand TLS may issue a cert only for known custom domains."""
        hostname = normalize_hostname(raw_hostname)
        if not hostname:
            return False
        if hostname == self._cname_target():
            return True
        row = StoreCustomDomainRepository(self.db).find_by_hostname_or_alias(hostname)
        if row is None:
            return False
        if row.status != "active":
            self._verify_row(row, persist=True)
        if row.status == "active":
            return True
        return self._host_points_to_server(hostname)

    def verify_pending(self) -> None:
        for row in StoreCustomDomainRepository(self.db).list_pending():
            self._verify_row(row, persist=True)

    def _txt_verified(self, row: StoreCustomDomain) -> bool:
        expected = f"binfrix-verify={row.verification_token}"
        values = lookup_txt(f"_binfrix.{row.hostname}")
        return expected in values

    def _host_points_to_server(self, hostname: str) -> bool:
        server_ip = self._server_ipv4()
        if not server_ip:
            return False
        try:
            host_ips = lookup_ips(hostname)
        except httpx.HTTPError:
            return False
        return host_ips == {server_ip}

    def _dns_ready(self, row: StoreCustomDomain) -> bool:
        return any(self._host_points_to_server(alias) for alias in hostname_aliases(row.hostname))

    def list_for_provisioning(self) -> list[dict]:
        """Return registered custom domains and their www/apex aliases for certificate automation."""
        items: list[dict] = []
        for row in StoreCustomDomainRepository(self.db).list_all():
            for hostname in hostname_aliases(row.hostname):
                items.append(
                    {
                        "hostname": hostname,
                        "registered_hostname": row.hostname,
                        "status": row.status,
                        "dns_ready": self._host_points_to_server(hostname),
                        "owner_verified": row.status == "active" or self._txt_verified(row),
                    }
                )
        return items

    def _verify_row(self, row: StoreCustomDomain, persist: bool) -> None:
        routing_ok = self._dns_ready(row)
        owner_ok = routing_ok or self._txt_verified(row)
        if routing_ok:
            row.status = "active"
            row.last_error = ""
            row.verified_at = datetime.now(timezone.utc)
            tenant = self.db.get(Tenant, row.tenant_id)
            if tenant is not None:
                StoreSettingsService(self.db, tenant_id=tenant.id).update_settings_store_url(
                    f"https://{row.hostname}"
                )
            invalidate_custom_domain_cache()
        elif owner_ok:
            row.status = "pending"
            row.last_error = (
                "El dominio está verificado, pero aún no apunta a "
                f"{self._server_ipv4()}"
            )
        else:
            row.status = "pending"
            row.last_error = (
                "Aún no vemos el registro A hacia "
                f"{self._server_ipv4()}. Espera la propagación DNS y vuelve a verificar."
            )
        if persist:
            self.commit()
