"""Send transactional email through SMTP when mail settings are configured."""

from __future__ import annotations

import logging
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.store_settings import StoreSettings

logger = logging.getLogger(__name__)


@dataclass
class SmtpConfig:
    host: str
    port: int
    user: str
    password: str
    from_email: str
    use_tls: bool


class MailService:
    """SMTP mailer. Missing configuration skips delivery without failing checkout."""

    def __init__(self, smtp: SmtpConfig | None = None):
        self.smtp = smtp or self._from_env()

    @classmethod
    def for_tenant(cls, db: Session, tenant_id: str) -> "MailService":
        """Send only with this store mailbox. Never reuse another tenant or a global from-address."""
        row = db.query(StoreSettings).filter(StoreSettings.tenant_id == tenant_id).first()
        host = (getattr(row, "smtp_host", None) or "").strip() if row is not None else ""
        from_email = (getattr(row, "smtp_from", None) or "").strip() if row is not None else ""
        user = (getattr(row, "smtp_user", None) or "").strip() if row is not None else ""
        password = (getattr(row, "smtp_password", None) or "") if row is not None else ""
        if host and (from_email or user) and password:
            return cls(
                SmtpConfig(
                    host=host,
                    port=int(getattr(row, "smtp_port", 587) or 587),
                    user=user,
                    password=password,
                    from_email=from_email or user,
                    use_tls=bool(getattr(row, "smtp_use_tls", True)),
                )
            )
        return cls(
            SmtpConfig(host="", port=587, user="", password="", from_email="", use_tls=True)
        )

    def is_configured(self) -> bool:
        return bool(self.smtp.host and (self.smtp.from_email or self.smtp.user))

    def send(self, to_email: str, subject: str, text_body: str, html_body: str) -> bool:
        """Deliver one message. Returns False when mail is skipped or SMTP fails."""
        recipient = (to_email or "").strip()
        if not recipient:
            return False
        if not self.is_configured():
            logger.warning("Store email skipped because this tenant has no outgoing mailbox configured")
            return False

        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = self.smtp.from_email or self.smtp.user
        message["To"] = recipient
        message.set_content(text_body)
        message.add_alternative(html_body, subtype="html")

        try:
            with smtplib.SMTP(self.smtp.host, self.smtp.port, timeout=20) as client:
                if self.smtp.use_tls:
                    client.starttls()
                if self.smtp.user:
                    client.login(self.smtp.user, self.smtp.password)
                client.send_message(message)
            return True
        except Exception:
            logger.exception("Could not send order email to %s", recipient)
            return False

    def _from_env(self) -> SmtpConfig:
        settings = get_settings()
        return SmtpConfig(
            host=settings.smtp_host,
            port=settings.smtp_port,
            user=settings.smtp_user,
            password=settings.smtp_password,
            from_email=settings.smtp_from or settings.smtp_user,
            use_tls=settings.smtp_use_tls,
        )
