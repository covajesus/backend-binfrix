"""Persistence for tenant custom storefront domains."""

from sqlalchemy.orm import Session

from app.models.store_custom_domain import StoreCustomDomain


class StoreCustomDomainRepository:
    """Queries custom domains globally or scoped to one tenant."""

    def __init__(self, db: Session, tenant_id: str | None = None):
        self.db = db
        self.tenant_id = tenant_id

    def get_for_tenant(self) -> StoreCustomDomain | None:
        if not self.tenant_id:
            return None
        return (
            self.db.query(StoreCustomDomain)
            .filter(StoreCustomDomain.tenant_id == self.tenant_id)
            .first()
        )

    def find_by_hostname(self, hostname: str) -> StoreCustomDomain | None:
        return (
            self.db.query(StoreCustomDomain)
            .filter(StoreCustomDomain.hostname == hostname)
            .first()
        )

    def find_by_hostname_or_alias(self, hostname: str) -> StoreCustomDomain | None:
        """Find an exact hostname, then the matching apex or www hostname."""
        from app.utils.custom_domains import hostname_aliases

        aliases = hostname_aliases(hostname)
        if not aliases:
            return None
        exact = self.find_by_hostname(aliases[0])
        if exact is not None:
            return exact
        for alias in aliases[1:]:
            row = self.find_by_hostname(alias)
            if row is not None:
                return row
        return None

    def list_all(self) -> list[StoreCustomDomain]:
        return self.db.query(StoreCustomDomain).order_by(StoreCustomDomain.hostname).all()

    def list_pending(self) -> list[StoreCustomDomain]:
        return (
            self.db.query(StoreCustomDomain)
            .filter(StoreCustomDomain.status == "pending")
            .all()
        )

    def list_registered_hostnames(self) -> list[str]:
        rows = self.db.query(StoreCustomDomain.hostname).all()
        return [row[0] for row in rows]

    def add(self, row: StoreCustomDomain) -> StoreCustomDomain:
        self.db.add(row)
        return row

    def delete(self, row: StoreCustomDomain) -> None:
        self.db.delete(row)
