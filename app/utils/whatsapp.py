"""Pure helpers for WhatsApp Cloud API payloads and phone numbers."""

from __future__ import annotations

import hashlib
import hmac
import re
from typing import Any


def digits_only(phone: str) -> str:
    """Return international digits without '+' or punctuation."""
    return re.sub(r"\D", "", phone or "")


def extract_inbound_text(message: dict[str, Any]) -> str:
    """Turn a Cloud API message object into a short inbox preview."""
    msg_type = str(message.get("type") or "").strip().lower()
    if msg_type == "text":
        return str((message.get("text") or {}).get("body") or "").strip()
    if msg_type == "button":
        return str((message.get("button") or {}).get("text") or "").strip()
    if msg_type == "interactive":
        interactive = message.get("interactive") or {}
        for key in ("button_reply", "list_reply"):
            reply = interactive.get(key) or {}
            title = str(reply.get("title") or reply.get("id") or "").strip()
            if title:
                return title
    if msg_type == "image":
        caption = str((message.get("image") or {}).get("caption") or "").strip()
        return caption or "[Imagen]"
    if msg_type == "video":
        caption = str((message.get("video") or {}).get("caption") or "").strip()
        return caption or "[Video]"
    if msg_type == "document":
        filename = str((message.get("document") or {}).get("filename") or "").strip()
        return filename or "[Documento]"
    if msg_type == "audio":
        return "[Audio]"
    if msg_type == "sticker":
        return "[Sticker]"
    if msg_type == "location":
        return "[Ubicación]"
    if msg_type == "reaction":
        emoji = str((message.get("reaction") or {}).get("emoji") or "").strip()
        return f"Reacción: {emoji}" if emoji else "[Reacción]"
    return ""


def is_whatsapp_webhook(payload: dict[str, Any]) -> bool:
    return str(payload.get("object") or "") in {"whatsapp_business_account", "whatsapp"}


def webhook_phone_number_id(payload: dict[str, Any]) -> str:
    """Read metadata.phone_number_id from the first change, if present."""
    for entry in payload.get("entry") or []:
        if not isinstance(entry, dict):
            continue
        for change in entry.get("changes") or []:
            if not isinstance(change, dict):
                continue
            value = change.get("value") or {}
            if not isinstance(value, dict):
                continue
            phone_id = str((value.get("metadata") or {}).get("phone_number_id") or "").strip()
            if phone_id:
                return phone_id
    return ""


def iter_inbound_messages(payload: dict[str, Any]) -> list[dict[str, str]]:
    """Normalize a Meta webhook into inbound customer messages."""
    rows: list[dict[str, str]] = []
    if not is_whatsapp_webhook(payload):
        return rows

    for entry in payload.get("entry") or []:
        if not isinstance(entry, dict):
            continue
        for change in entry.get("changes") or []:
            if not isinstance(change, dict):
                continue
            if str(change.get("field") or "") != "messages":
                continue
            value = change.get("value") or {}
            if not isinstance(value, dict):
                continue
            contacts = {
                digits_only(str(item.get("wa_id") or "")): str(
                    ((item.get("profile") or {}).get("name") or "")
                ).strip()
                for item in (value.get("contacts") or [])
                if isinstance(item, dict)
            }
            display = digits_only(
                str((value.get("metadata") or {}).get("display_phone_number") or "")
            )
            for message in value.get("messages") or []:
                if not isinstance(message, dict):
                    continue
                phone = digits_only(str(message.get("from") or ""))
                if not phone or (display and phone == display):
                    continue
                text = extract_inbound_text(message)
                message_id = str(message.get("id") or "").strip()
                if not text or not message_id:
                    continue
                msg_type = str(message.get("type") or "text")
                media = message.get(msg_type) if isinstance(message.get(msg_type), dict) else {}
                rows.append(
                    {
                        "phone": phone,
                        "contact_name": contacts.get(phone, ""),
                        "text": text,
                        "message_id": message_id,
                        "message_type": msg_type,
                        "media_id": str((media or {}).get("id") or "").strip(),
                    }
                )
    return rows


def iter_smb_message_echoes(payload: dict[str, Any]) -> list[dict[str, str]]:
    """Normalize WhatsApp Business app echoes into staff outbound messages."""
    rows: list[dict[str, str]] = []
    if not is_whatsapp_webhook(payload):
        return rows

    for entry in payload.get("entry") or []:
        if not isinstance(entry, dict):
            continue
        for change in entry.get("changes") or []:
            if not isinstance(change, dict):
                continue
            if str(change.get("field") or "") != "smb_message_echoes":
                continue
            value = change.get("value") or {}
            if not isinstance(value, dict):
                continue
            display = digits_only(
                str((value.get("metadata") or {}).get("display_phone_number") or "")
            )
            for message in value.get("message_echoes") or []:
                if not isinstance(message, dict):
                    continue
                phone = digits_only(str(message.get("to") or ""))
                sender = digits_only(str(message.get("from") or ""))
                if display and phone == display and sender and sender != display:
                    phone = sender
                if not phone or (display and phone == display):
                    continue
                text = extract_inbound_text(message)
                message_id = str(message.get("id") or "").strip()
                if not text or not message_id:
                    continue
                msg_type = str(message.get("type") or "text")
                media = message.get(msg_type) if isinstance(message.get(msg_type), dict) else {}
                rows.append(
                    {
                        "phone": phone,
                        "text": text,
                        "message_id": message_id,
                        "message_type": msg_type,
                        "media_id": str((media or {}).get("id") or "").strip(),
                    }
                )
    return rows


def verify_meta_signature(app_secret: str, body: bytes, header: str) -> bool:
    """Validate X-Hub-Signature-256 when an app secret is configured."""
    secret = (app_secret or "").strip()
    if not secret:
        return True
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, (header or "").strip())
