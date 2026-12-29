from datetime import date, datetime
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.customer import Customer
from app.repositories.base import BaseRepository
from app.schemas.customer import CustomerCreate, CustomerUpdate
from app.services.base import BaseService


class CustomerRepository(BaseRepository[Customer]):
    model = Customer

    def get_by_email(self, email: str) -> Customer | None:
        """Return the tenant customer with this email, ignoring case."""
        normalized = (email or "").strip().lower()
        if not normalized:
            return None
        return (
            self._base_query()
            .filter(func.lower(Customer.email) == normalized)
            .first()
        )


class CustomerService(BaseService):
    def __init__(self, db: Session, tenant_id: str):
        super().__init__(db)
        self.repo = CustomerRepository(db, tenant_id=tenant_id)

    def list_customers(self) -> list[Customer]:
        return self.repo.list_all(order_by=Customer.created_at.desc())

    def get_customer(self, customer_id: str) -> Customer:
        return self.repo.get_by_id(customer_id)

    def create_customer(self, payload: CustomerCreate) -> Customer:
        customer = Customer(
            tenant_id=self.repo.tenant_id,
            first_name=payload.first_name.strip(),
            last_name=payload.last_name.strip(),
            email=str(payload.email),
            phone=payload.phone,
            city=payload.city,
            status=payload.status,
            notes=payload.notes,
            testing_status_id=0,
            created_at=date.today(),
        )
        self.repo.add(customer)
        self.commit()
        return self.repo.refresh(customer)

    def update_customer(self, customer_id: str, payload: CustomerUpdate) -> Customer:
        customer = self.repo.get_by_id(customer_id)
        for field, value in payload.model_dump(exclude_unset=True).items():
            setattr(customer, field, str(value) if field == "email" and value else value)
        self.commit()
        return self.repo.refresh(customer)

    def delete_customer(self, customer_id: str) -> None:
        customer = self.repo.get_by_id(customer_id)
        self.repo.delete(customer)
        self.commit()

    def get_by_email(self, email: str) -> Customer | None:
        """Return the tenant customer with this email, if one already exists."""
        return self.repo.get_by_email(email)

    def import_customers(self, rows: list[dict[str, Any]]) -> dict[str, Any]:
        """Insert missing store customers. Existing emails stay unchanged.

        Real customers use testing_status_id 0. Fake or test customers must use 1.
        """
        inserted = 0
        skipped_existing = 0
        errors: list[str] = []
        for index, raw in enumerate(rows, start=1):
            if not isinstance(raw, dict):
                errors.append(f"Row {index}: customer must be an object")
                continue
            first_name = str(raw.get("first_name") or "").strip()
            last_name = str(raw.get("last_name") or "").strip()
            email = str(raw.get("email") or "").strip().lower()
            if not first_name or not last_name or not _valid_email(email):
                errors.append(f"Row {index}: first_name, last_name, and a valid email are required")
                continue
            testing_status_id = _parse_testing_status_id(raw.get("testing_status_id"))
            if testing_status_id is None:
                errors.append(f"Row {index}: testing_status_id must be 0 or 1")
                continue
            if self.get_by_email(email) is not None:
                skipped_existing += 1
                continue
            self.repo.add(
                Customer(
                    tenant_id=self.repo.tenant_id,
                    first_name=first_name,
                    last_name=last_name,
                    email=email,
                    phone=str(raw.get("phone") or "").strip(),
                    city=str(raw.get("city") or "").strip(),
                    status="active",
                    notes=str(raw.get("notes") or "").strip(),
                    password_hash="",
                    testing_status_id=testing_status_id,
                    created_at=_parse_created_at(raw.get("created_at")),
                )
            )
            inserted += 1
        if inserted:
            self.commit()
        return {
            "inserted": inserted,
            "skipped_existing": skipped_existing,
            "deleted": 0,
            "errors": errors,
        }


def _valid_email(email: str) -> bool:
    if "@" not in email or email.startswith("@") or email.endswith("@"):
        return False
    local, _, domain = email.partition("@")
    return bool(local) and "." in domain and " " not in email


def _parse_testing_status_id(value: Any) -> int | None:
    if value is None or value == "":
        return 0
    try:
        status_id = int(value)
    except (TypeError, ValueError):
        return None
    if status_id not in {0, 1}:
        return None
    return status_id


def _parse_created_at(value: Any) -> date:
    text = str(value or "").strip()
    if not text:
        return date.today()
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        try:
            return date.fromisoformat(text[:10])
        except ValueError:
            return date.today()
