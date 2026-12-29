"""Unit tests for WhatsApp Cloud API helpers."""

from app.utils.whatsapp import (
    digits_only,
    iter_inbound_messages,
    iter_smb_message_echoes,
    verify_meta_signature,
    webhook_phone_number_id,
)


SAMPLE_WEBHOOK = {
    "object": "whatsapp_business_account",
    "entry": [
        {
            "changes": [
                {
                    "field": "messages",
                    "value": {
                        "metadata": {
                            "display_phone_number": "50499998888",
                            "phone_number_id": "1234567890",
                        },
                        "contacts": [
                            {"wa_id": "50488887777", "profile": {"name": "Ana"}}
                        ],
                        "messages": [
                            {
                                "from": "50488887777",
                                "id": "wamid.ABC",
                                "type": "text",
                                "text": {"body": "Hola, tienen queen?"},
                            }
                        ],
                    },
                }
            ]
        }
    ],
}


def test_digits_only_strips_symbols():
    assert digits_only("+504 8888-7777") == "50488887777"


def test_webhook_extracts_phone_number_id_and_message():
    assert webhook_phone_number_id(SAMPLE_WEBHOOK) == "1234567890"
    rows = iter_inbound_messages(SAMPLE_WEBHOOK)
    assert len(rows) == 1
    assert rows[0]["phone"] == "50488887777"
    assert rows[0]["contact_name"] == "Ana"
    assert rows[0]["text"] == "Hola, tienen queen?"


def test_signature_is_optional_without_secret():
    assert verify_meta_signature("", b"{}", "") is True


def test_signature_rejects_mismatch():
    assert verify_meta_signature("secret", b"{}", "sha256=deadbeef") is False


def test_business_app_echo_keeps_the_customer_phone():
    payload = {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "changes": [
                    {
                        "field": "smb_message_echoes",
                        "value": {
                            "metadata": {
                                "display_phone_number": "50499998888",
                                "phone_number_id": "1234567890",
                            },
                            "message_echoes": [
                                {
                                    "from": "50499998888",
                                    "to": "50488887777",
                                    "id": "wamid.ECHO",
                                    "type": "text",
                                    "text": {"body": "Te confirmo el pedido"},
                                }
                            ],
                        },
                    }
                ]
            }
        ],
    }

    rows = iter_smb_message_echoes(payload)
    assert len(rows) == 1
    assert rows[0]["phone"] == "50488887777"
    assert rows[0]["text"] == "Te confirmo el pedido"
    assert iter_inbound_messages(payload) == []
