"""Single-session login and DeepSeek daily spend helpers."""

from datetime import datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.core.security import (
    create_access_token,
    decode_access_token,
    get_password_hash,
    session_is_active,
)
from app.db.base import Base
from app.models.deepseek_expense import DeepSeekBalanceSnapshot, DeepSeekUsageEvent
from app.models.store_settings import StoreSettings
from app.models.tenant import Tenant
from app.models.user import User
from app.schemas.auth import LoginRequest
from app.services.auth_service import AuthService
from app.services.deepseek_expense_service import DeepSeekExpenseService
from app.utils.deepseek_expense import parse_balance_payload, snapshot_spend


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()
    Base.metadata.drop_all(engine)


def test_session_is_active_rejects_rotated_token():
    assert session_is_active(None, None) is True
    assert session_is_active("sid-2", "sid-2") is True
    assert session_is_active("sid-2", "sid-1") is False
    assert session_is_active("sid-2", None) is False


def test_access_token_carries_session_id():
    token = create_access_token("user-1", "a@b.com", "sid-9")
    payload = decode_access_token(token)
    assert payload["session_id"] == "sid-9"


def test_second_login_rotates_session(db):
    user = User(
        email="cliente1@binfrix.com",
        name="Cliente",
        password_hash=get_password_hash("secret"),
        is_superadmin=False,
    )
    db.add(user)
    db.commit()

    first = AuthService(db).login(LoginRequest(email="cliente1@binfrix.com", password="secret"))
    first_sid = decode_access_token(first.token)["session_id"]
    second = AuthService(db).login(LoginRequest(email="cliente1@binfrix.com", password="secret"))
    second_sid = decode_access_token(second.token)["session_id"]
    db.refresh(user)

    assert first_sid != second_sid
    assert user.session_id == second_sid
    assert session_is_active(user.session_id, first_sid) is False


def test_parse_balance_and_daily_spend_ignores_topup():
    parsed = parse_balance_payload(
        {
            "is_available": True,
            "balance_infos": [
                {
                    "currency": "USD",
                    "total_balance": "12.50",
                    "granted_balance": "2.50",
                    "topped_up_balance": "10.00",
                }
            ],
        }
    )
    assert parsed["total_balance"] == "12.50"
    spent = snapshot_spend(
        {"total_balance": "10.00", "granted_balance": "0", "topped_up_balance": "10.00"},
        {"total_balance": "12.00", "granted_balance": "0", "topped_up_balance": "15.00"},
    )
    assert spent == Decimal("3.00")


def test_expense_report_groups_usage_by_day(db, monkeypatch):
    tenant = Tenant(name="Comfy", slug="comfy")
    db.add(tenant)
    db.flush()
    db.add(
        StoreSettings(
            tenant_id=tenant.id,
            deepseek_api_key="sk-test",
        )
    )
    yesterday = datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc)
    today = datetime(2026, 12, 28, 10, 0, tzinfo=timezone.utc)
    db.add(
        DeepSeekBalanceSnapshot(
            tenant_id=tenant.id,
            currency="USD",
            total_balance="10.00",
            granted_balance="0.00",
            topped_up_balance="10.00",
            is_available=True,
            captured_at=yesterday,
        )
    )
    db.add(
        DeepSeekUsageEvent(
            tenant_id=tenant.id,
            model="deepseek-flash",
            prompt_tokens=100,
            completion_tokens=40,
            total_tokens=140,
            created_at=today,
        )
    )
    db.commit()

    monkeypatch.setattr(
        "app.services.deepseek_expense_service.DeepSeekClient.balance",
        lambda self: {
            "is_available": True,
            "currency": "USD",
            "total_balance": "9.40",
            "granted_balance": "0.00",
            "topped_up_balance": "10.00",
        },
    )
    monkeypatch.setattr(
        "app.services.deepseek_expense_service.datetime",
        type(
            "FixedDateTime",
            (),
            {
                "now": staticmethod(lambda tz=None: today),
            },
        ),
    )

    report = DeepSeekExpenseService(db, tenant.id).get_report(days=2)
    assert report.configured is True
    assert report.balance.total_balance == "9.40"
    today_row = next(day for day in report.days if day.date == "2026-12-28")
    assert today_row.spend == "0.60"
    assert today_row.total_tokens == 140
    assert today_row.requests == 1
