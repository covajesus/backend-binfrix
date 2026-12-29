"""Pure helpers for Facebook Messenger and Instagram webhook payloads."""

from __future__ import annotations

from typing import Any

SOCIAL_CHANNELS = frozenset({"facebook", "instagram"})


def is_social_webhook(payload: dict[str, Any]) -> bool:
    """True when Meta sent a Page or Instagram messaging payload."""
    return str(payload.get("object") or "") in {"page", "instagram"}


def social_channel_from_payload(payload: dict[str, Any]) -> str:
    """Map a Meta webhook object to facebook or instagram."""
    obj = str(payload.get("object") or "")
    if obj == "instagram":
        return "instagram"
    if obj == "page":
        return "facebook"
    return ""


def webhook_social_account_id(payload: dict[str, Any]) -> str:
    """Read the Page or Instagram account id from the first entry."""
    for entry in payload.get("entry") or []:
        if not isinstance(entry, dict):
            continue
        account_id = str(entry.get("id") or "").strip()
        if account_id:
            return account_id
    return ""


def _attachment_preview(attachments: list[Any]) -> tuple[str, str, str]:
    """Return message type, preview text, and media URL from Messenger attachments."""
    if not attachments or not isinstance(attachments[0], dict):
        return "text", "", ""
    first = attachments[0]
    kind = str(first.get("type") or "file").strip().lower() or "file"
    payload = first.get("payload") if isinstance(first.get("payload"), dict) else {}
    media_url = str((payload or {}).get("url") or "").strip()
    labels = {
        "image": "[Imagen]",
        "video": "[Video]",
        "audio": "[Audio]",
        "file": "[Documento]",
        "share": "[Enlace]",
        "story_mention": "[Mención]",
    }
    return kind, labels.get(kind, "[Adjunto]"), media_url


def iter_inbound_social_messages(payload: dict[str, Any]) -> list[dict[str, str]]:
    """Normalize Messenger or Instagram DM events into inbound customer messages."""
    rows: list[dict[str, str]] = []
    if not is_social_webhook(payload):
        return rows
    channel = social_channel_from_payload(payload)
    for entry in payload.get("entry") or []:
        if not isinstance(entry, dict):
            continue
        account_id = str(entry.get("id") or "").strip()
        for event in entry.get("messaging") or []:
            if not isinstance(event, dict):
                continue
            message = event.get("message") if isinstance(event.get("message"), dict) else {}
            if not message or message.get("is_echo"):
                continue
            sender_id = str((event.get("sender") or {}).get("id") or "").strip()
            if not sender_id or (account_id and sender_id == account_id):
                continue
            text = str(message.get("text") or "").strip()
            message_type = "text"
            media_url = ""
            attachments = message.get("attachments") if isinstance(message.get("attachments"), list) else []
            if attachments:
                message_type, preview, media_url = _attachment_preview(attachments)
                text = text or preview
            message_id = str(message.get("mid") or "").strip()
            if not text or not message_id:
                continue
            rows.append(
                {
                    "channel": channel,
                    "thread_type": "message",
                    "external_user_id": sender_id,
                    "post_id": "",
                    "contact_name": "",
                    "text": text,
                    "message_id": message_id,
                    "message_type": message_type,
                    "media_url": media_url,
                }
            )
    return rows


def iter_inbound_social_comments(payload: dict[str, Any]) -> list[dict[str, str]]:
    """Normalize Facebook feed comments and Instagram comment webhooks."""
    rows: list[dict[str, str]] = []
    if not is_social_webhook(payload):
        return rows
    channel = social_channel_from_payload(payload)
    for entry in payload.get("entry") or []:
        if not isinstance(entry, dict):
            continue
        account_id = str(entry.get("id") or "").strip()
        for change in entry.get("changes") or []:
            if not isinstance(change, dict):
                continue
            field = str(change.get("field") or "").strip().lower()
            value = change.get("value") if isinstance(change.get("value"), dict) else {}
            if channel == "facebook" and field == "feed":
                item = str(value.get("item") or "").strip().lower()
                verb = str(value.get("verb") or "add").strip().lower()
                if item != "comment" or verb not in {"add", "edited"}:
                    continue
                comment_id = str(value.get("comment_id") or value.get("id") or "").strip()
                post_id = str(value.get("post_id") or "").strip()
                author = value.get("from") if isinstance(value.get("from"), dict) else {}
                author_id = str(author.get("id") or "").strip()
                if not comment_id or not post_id or (account_id and author_id == account_id):
                    continue
                text = str(value.get("message") or "").strip() or "[Comentario]"
                rows.append(
                    {
                        "channel": "facebook",
                        "thread_type": "comment",
                        "external_user_id": author_id or comment_id,
                        "post_id": post_id,
                        "contact_name": str(author.get("name") or "").strip(),
                        "text": text,
                        "message_id": comment_id,
                        "message_type": "comment",
                        "media_url": "",
                    }
                )
            if channel == "instagram" and field in {"comments", "live_comments"}:
                comment_id = str(value.get("id") or "").strip()
                media = value.get("media") if isinstance(value.get("media"), dict) else {}
                post_id = str(media.get("id") or value.get("media_id") or "").strip()
                author = value.get("from") if isinstance(value.get("from"), dict) else {}
                author_id = str(author.get("id") or value.get("from_id") or "").strip()
                if not comment_id or (account_id and author_id == account_id):
                    continue
                text = str(value.get("text") or "").strip() or "[Comentario]"
                rows.append(
                    {
                        "channel": "instagram",
                        "thread_type": "comment",
                        "external_user_id": author_id or comment_id,
                        "post_id": post_id,
                        "contact_name": str(author.get("username") or author.get("name") or "").strip(),
                        "text": text,
                        "message_id": comment_id,
                        "message_type": "comment",
                        "media_url": "",
                    }
                )
    return rows
