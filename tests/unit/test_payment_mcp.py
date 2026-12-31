"""Payment method MCP stays tenant-scoped and never returns secrets."""

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.db.base import Base
from app.models.store_settings import StoreSettings
from app.models.tenant import Tenant
from app.services.payment_methods_mcp_service import PaymentMethodsMcpService
from app.services.product_mcp_protocol import handle_mcp_request
from app.services.store_mcp_service import StoreMcpService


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


def _seed_payments(db, tenant_id: str, slug: str, country: str, methods: dict) -> None:
    db.add(Tenant(id=tenant_id, name=slug, slug=slug))
    db.flush()
    db.add(
        StoreSettings(
            tenant_id=tenant_id,
            store_url=f"https://{slug}.example",
            payment_country=country,
            payment_methods=methods,
            product_mcp_token=f"mcp-{slug}",
        )
    )
    db.commit()


def test_list_payment_methods_returns_only_enabled_store_methods(db):
    _seed_payments(
        db,
        "tenant-a",
        "comfy",
        "CL",
        {
            "CL": {
                "webpay": {"enabled": False, "environment": "sandbox"},
                "transfer": {
                    "enabled": True,
                    "environment": "sandbox",
                    "bank": "BAC",
                    "account_holder": "Comfy",
                    "account_number": "998877",
                },
            },
            "CO": {"transfer": {"enabled": True, "environment": "sandbox"}},
        },
    )

    result = PaymentMethodsMcpService(db, "tenant-a").list_payment_methods()

    assert result["payment_country"] == "CL"
    assert [item["id"] for item in result["methods"]] == ["transfer"]
    assert result["methods"][0]["account_number"] == "998877"
    assert result["checkout_url"] == "https://comfy.example/checkout"


def test_honduras_lists_only_transfer(db):
    _seed_payments(
        db,
        "tenant-hn",
        "comfy-hn",
        "HN",
        {
            "HN": {
                "transfer": {
                    "enabled": True,
                    "environment": "sandbox",
                    "bank": "BAC",
                    "account_holder": "Comfy",
                    "account_number": "998877",
                },
            },
        },
    )

    result = PaymentMethodsMcpService(db, "tenant-hn").list_payment_methods()

    assert result["payment_country"] == "HN"
    assert [item["id"] for item in result["methods"]] == ["transfer"]
    assert result["methods"][0]["account_number"] == "998877"


def test_honduras_lists_every_transfer_account(db):
    _seed_payments(
        db,
        "tenant-hn-many",
        "comfy-many",
        "HN",
        {
            "HN": {
                "transfer": {
                    "enabled": True,
                    "environment": "sandbox",
                    "accounts": [
                        {
                            "bank": "BAC Credomatic",
                            "account_holder": "Yankel Fernandez",
                            "account_number": "111",
                        },
                        {
                            "bank": "Banco Ficohsa",
                            "account_holder": "Yankel Fernandez",
                            "account_number": "222",
                        },
                    ],
                },
            },
        },
    )

    result = PaymentMethodsMcpService(db, "tenant-hn-many").list_payment_methods()

    assert result["methods"][0]["account_number"] == "111"
    assert [row["bank"] for row in result["methods"][0]["accounts"]] == [
        "BAC Credomatic",
        "Banco Ficohsa",
    ]


def test_list_payment_methods_omits_secrets_and_other_tenants(db):
    _seed_payments(
        db,
        "tenant-a",
        "comfy",
        "VE",
        {
            "VE": {
                "zelle": {
                    "enabled": True,
                    "environment": "sandbox",
                    "holder_name": "Comfy",
                    "email": "pagos@comfy.example",
                    "phone": "",
                },
                "binance": {
                    "enabled": True,
                    "environment": "sandbox",
                    "merchant_id": "m-1",
                    "api_key": "secret-key",
                    "api_secret": "secret-secret",
                    "currency": "USDT",
                },
            }
        },
    )
    _seed_payments(
        db,
        "tenant-b",
        "otra",
        "CL",
        {"CL": {"transfer": {"enabled": True, "environment": "sandbox"}}},
    )

    result = PaymentMethodsMcpService(db, "tenant-a").list_payment_methods()
    dumped = str(result)

    assert {item["id"] for item in result["methods"]} == {"zelle", "binance"}
    assert "secret-key" not in dumped
    assert "secret-secret" not in dumped
    assert "transfer" not in dumped


def test_mcp_lists_payment_methods_for_the_token_tenant(db):
    _seed_payments(
        db,
        "tenant-a",
        "comfy",
        "CL",
        {
            "CL": {
                "transfer": {
                    "enabled": True,
                    "environment": "sandbox",
                    "account_number": "998877",
                }
            }
        },
    )
    service = StoreMcpService(db, "tenant-a")

    listed = handle_mcp_request(
        service,
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
    )
    names = [tool["name"] for tool in listed["result"]["tools"]]
    called = handle_mcp_request(
        service,
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "list_payment_methods", "arguments": {}},
        },
    )

    assert "list_payment_methods" in names
    assert "get_product_images" in names
    assert "transfer" in called["result"]["content"][0]["text"]


def test_transfer_without_account_asks_for_human_help(db):
    _seed_payments(
        db,
        "tenant-a",
        "comfy",
        "CL",
        {"CL": {"transfer": {"enabled": True, "environment": "sandbox"}}},
    )

    result = PaymentMethodsMcpService(db, "tenant-a").list_payment_methods()

    assert result["methods"] == []
    assert result["needs_human"] is True
    assert result["handoff_reason"] == "payment_unavailable"
