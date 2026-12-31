"""Send transactional email through SMTP when mail settings are configured."""

from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

from app.config import get_settings

logger = logging.getLogger(__name__)


class MailService:
    """SMTP mailer. Missing configuration skips delivery without failing checkout."""

    def is_configured(self) -> bool:
        settings = get_settings()
        return bool(settings.smtp_host and (settings.smtp_from or settings.smtp_user))

    def send(self, to_email: str, subject: str, text_body: str, html_body: str) -> bool:
        """Deliver one message. Returns False when mail is skipped or SMTP fails."""
        recipient = (to_email or "").strip()
        if not recipient:
            return False
        settings = get_settings()
        if not self.is_configured():
            logger.warning("Order email skipped because SMTP is not configured")
            return False

        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = settings.smtp_from or settings.smtp_user
        message["To"] = recipient
        message.set_content(text_body)
        message.add_alternative(html_body, subtype="html")

        try:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as client:
                if settings.smtp_use_tls:
                    client.starttls()
                if settings.smtp_user:
                    client.login(settings.smtp_user, settings.smtp_password)
                client.send_message(message)
            return True
        except Exception:
            logger.exception("Could not send order email to %s", recipient)
            return False
