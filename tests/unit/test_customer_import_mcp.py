"""Store customer import through the ChatGPT MCP tools."""

from datetime import date

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.db.base import Base
from app.models.customer import Customer
from app.models.tenant import Tenant
from app.services.chatgpt_mcp_service import ChatGptMcpService
from app.services.customer_service import CustomerService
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


def _store(db):
    tenant = Tenant(id="tenant-1", name="Comfy", slug="comfy", status="active")
    db.add(tenant)
    db.flush()
    customer = Customer(
        id="cust-1",
        tenant_id=tenant.id,
        first_name="Ana",
        last_name="Lopez",
        email="ana@example.com",
        phone="9999",
        created_at=date(2026, 1, 1),
    )
    db.add(customer)
    db.commit()
    return tenant, customer


def test_import_keeps_existing_customers_and_skips_duplicates(db):
    tenant, existing = _store(db)
    service = CustomerService(db, tenant_id=tenant.id)
    payload = [
        {
            "first_name": "Ana",
            "last_name": "Changed",
            "email": "ANA@example.com",
            "phone": "1111",
        },
        {
            "first_name": "Carlos",
            "last_name": "Ruiz",
            "email": "carlos@example.com",
            "phone": "8888",
            "city": "Tegucigalpa",
            "created_at": "2025-11-02",
        },
    ]
    first = service.import_customers(payload)
    second = service.import_customers(payload)
    db.refresh(existing)

    assert first["inserted"] == 1
    assert first["skipped_existing"] == 1
    assert first["deleted"] == 0
    assert second["inserted"] == 0
    assert second["skipped_existing"] == 2
    assert existing.last_name == "Lopez"
    assert existing.phone == "9999"
    stored = db.query(Customer).filter(Customer.email == "carlos@example.com").one()
    assert stored.password_hash == ""
    assert stored.testing_status_id == 0
    assert stored.created_at == date(2025, 11, 2)
    assert db.query(Customer).count() == 2


def test_import_allows_fake_customers_when_testing_status_id_is_1(db):
    tenant, existing = _store(db)
    service = ChatGptMcpService(db, tenant.id)
    loaded = service.call_tool(
        "import_customers",
        {
            "customers": [
                {
                    "first_name": "Cliente",
                    "last_name": "Prueba",
                    "email": "prueba1@example.com",
                    "testing_status_id": 1,
                }
            ]
        },
    )
    listed = service.call_tool("list_customers", {})
    stored = db.query(Customer).filter(Customer.email == "prueba1@example.com").one()
    db.refresh(existing)

    assert loaded["inserted"] == 1
    assert stored.testing_status_id == 1
    assert existing.testing_status_id == 0
    assert any(row["email"] == "prueba1@example.com" and row["testing_status_id"] == 1 for row in listed["customers"])
    description = next(tool["description"] for tool in service.tool_definitions() if tool["name"] == "import_customers")
    assert "testing_status_id is 1" in description


def test_chatgpt_mcp_lists_customer_tools_and_whatsapp_does_not(db):
    tenant, _customer = _store(db)
    chatgpt = ChatGptMcpService(db, tenant.id)
    names = {tool["name"] for tool in chatgpt.tool_definitions()}
    whatsapp = {tool["name"] for tool in StoreMcpService(db, tenant.id).tool_definitions()}

    assert "import_customers" in names
    assert "list_customers" in names
    assert "import_customers" not in whatsapp
    assert "list_customers" not in whatsapp

    response = handle_mcp_request(
        chatgpt,
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "import_customers",
                "arguments": {
                    "customers": [
                        {
                            "first_name": "Luis",
                            "last_name": "Perez",
                            "email": "luis@example.com",
                        }
                    ]
                },
            },
        },
        instructions="Never invent customers.",
    )
    text = response["result"]["content"][0]["text"]
    assert '"inserted": 1' in text


def test_import_rejects_missing_email_and_does_not_return_passwords(db):
    tenant, _customer = _store(db)
    service = ChatGptMcpService(db, tenant.id)
    rejected = service.call_tool(
        "import_customers",
        {"customers": [{"first_name": "Luis", "last_name": "Perez"}]},
    )
    listed = service.call_tool("list_customers", {})

    assert rejected["inserted"] == 0
    assert rejected["errors"]
    assert listed["count"] == 1
    assert listed["customers"][0]["testing_status_id"] == 0
    assert "password_hash" not in listed["customers"][0]
    assert "password" not in listed["customers"][0]
