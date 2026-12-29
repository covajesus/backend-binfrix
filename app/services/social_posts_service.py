"""List Facebook and Instagram posts and reply to comments."""

from __future__ import annotations

from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.core.exceptions import AppError, ConflictError, NotFoundError
from app.models.social import SocialMessage
from app.models.store_settings import StoreSettings
from app.schemas.social import SocialCommentOut, SocialPostOut, SocialReplyIn
from app.services.base import BaseService
from app.services.social_inbox_service import (
    SocialInboxService,
    social_inbox_ready,
    social_page_token,
)

GRAPH_API_VERSION = "v21.0"


def social_posts_ready(row: StoreSettings | None, channel: str) -> bool:
    """True when posts can be listed for this channel."""
    if row is None:
        return False
    token = social_page_token(row)
    if not token:
        return False
    if channel == "facebook":
        return bool((getattr(row, "facebook_page_id", None) or "").strip())
    return bool((getattr(row, "instagram_account_id", None) or "").strip())


class SocialPostsService(BaseService):
    """Reads Page or Instagram posts and their comments for one tenant."""

    def __init__(self, db: Session, tenant_id: str, channel: str):
        super().__init__(db)
        self.tenant_id = tenant_id
        self.channel = channel

    def _settings(self) -> StoreSettings:
        row = (
            self.db.query(StoreSettings)
            .filter(StoreSettings.tenant_id == self.tenant_id)
            .first()
        )
        if not social_posts_ready(row, self.channel):
            raise ConflictError("Faltan el Page ID, la cuenta de Instagram o el token de Meta")
        return row  # type: ignore[return-value]

    def _graph_get(self, token: str, path: str, params: dict[str, Any]) -> dict[str, Any]:
        url = f"https://graph.facebook.com/{GRAPH_API_VERSION}/{path.lstrip('/')}"
        try:
            with httpx.Client(timeout=30.0) as client:
                response = client.get(
                    url,
                    params=params,
                    headers={"Authorization": f"Bearer {token}"},
                )
        except httpx.HTTPError as exc:
            raise AppError("No se pudo conectar con Meta", 502) from exc
        if response.status_code >= 400:
            raise AppError(f"Meta rechazó la consulta ({response.status_code})", 502)
        data = response.json() if response.content else {}
        return data if isinstance(data, dict) else {}

    def list_posts(self) -> list[SocialPostOut]:
        row = self._settings()
        token = social_page_token(row)
        if self.channel == "facebook":
            page_id = (row.facebook_page_id or "").strip()
            data = self._graph_get(
                token,
                f"{page_id}/posts",
                {
                    "fields": "id,message,created_time,full_picture,permalink_url,comments.summary(true)",
                    "limit": 25,
                },
            )
            posts: list[SocialPostOut] = []
            for item in data.get("data") or []:
                if not isinstance(item, dict):
                    continue
                comments = item.get("comments") if isinstance(item.get("comments"), dict) else {}
                summary = comments.get("summary") if isinstance(comments.get("summary"), dict) else {}
                posts.append(
                    SocialPostOut(
                        id=str(item.get("id") or ""),
                        channel="facebook",
                        caption=str(item.get("message") or ""),
                        media_url=str(item.get("full_picture") or ""),
                        permalink=str(item.get("permalink_url") or ""),
                        created_at=str(item.get("created_time") or ""),
                        comment_count=int(summary.get("total_count") or 0),
                    )
                )
            return [post for post in posts if post.id]
        account_id = (row.instagram_account_id or "").strip()
        data = self._graph_get(
            token,
            f"{account_id}/media",
            {
                "fields": "id,caption,media_type,media_url,thumbnail_url,permalink,timestamp,comments_count",
                "limit": 25,
            },
        )
        posts = []
        for item in data.get("data") or []:
            if not isinstance(item, dict):
                continue
            media_url = str(item.get("media_url") or item.get("thumbnail_url") or "")
            posts.append(
                SocialPostOut(
                    id=str(item.get("id") or ""),
                    channel="instagram",
                    caption=str(item.get("caption") or ""),
                    media_url=media_url,
                    permalink=str(item.get("permalink") or ""),
                    created_at=str(item.get("timestamp") or ""),
                    comment_count=int(item.get("comments_count") or 0),
                )
            )
        return [post for post in posts if post.id]

    def list_comments(self, post_id: str) -> list[SocialCommentOut]:
        row = self._settings()
        token = social_page_token(row)
        post_key = (post_id or "").strip()
        if not post_key:
            raise NotFoundError("Publicación no encontrada")
        fields = (
            "id,message,created_time,from"
            if self.channel == "facebook"
            else "id,text,timestamp,username,from"
        )
        data = self._graph_get(token, f"{post_key}/comments", {"fields": fields, "limit": 50})
        comments: list[SocialCommentOut] = []
        for item in data.get("data") or []:
            if not isinstance(item, dict):
                continue
            author = item.get("from") if isinstance(item.get("from"), dict) else {}
            comments.append(
                SocialCommentOut(
                    id=str(item.get("id") or ""),
                    post_id=post_key,
                    author_name=str(
                        author.get("name") or author.get("username") or item.get("username") or ""
                    ),
                    author_id=str(author.get("id") or ""),
                    body=str(item.get("message") or item.get("text") or ""),
                    created_at=str(item.get("created_time") or item.get("timestamp") or ""),
                )
            )
        comments.sort(key=lambda item: item.created_at, reverse=True)
        return [comment for comment in comments if comment.id]

    def reply_comment(self, comment_id: str, payload: SocialReplyIn) -> dict[str, str]:
        """Reply to a comment through Graph and keep the local inbox in sync when possible."""
        text = (payload.body or "").strip()
        if not text:
            raise AppError("El mensaje no puede estar vacío")
        inbox = SocialInboxService(self.db, self.tenant_id, self.channel)
        row = inbox.repo.settings_row()
        if row is None or not social_page_token(row):
            raise ConflictError("Falta el token de Meta")
        stored = (
            self.db.query(SocialMessage)
            .filter(
                SocialMessage.tenant_id == self.tenant_id,
                SocialMessage.external_message_id == comment_id,
            )
            .first()
        )
        conversation = None
        if stored is not None:
            conversation = inbox.repo.get_conversation(stored.conversation_id, self.channel)
        if conversation is not None and social_inbox_ready(row, self.channel):
            inbox.reply(conversation.id, text)
            return {"id": comment_id, "ok": "true"}
        token = social_page_token(row)
        path = f"{comment_id}/replies" if self.channel == "instagram" else f"{comment_id}/comments"
        inbox._graph_post(token, path, {"message": text[:2000]}, self.channel)
        return {"id": comment_id, "ok": "true"}
