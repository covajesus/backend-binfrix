"""Each store sends mail only from its own SMTP mailbox."""

from types import SimpleNamespace

from app.services.mail_service import MailService


class FakeQuery:
    def __init__(self, row):
        self.row = row

    def filter(self, *_args, **_kwargs):
        return self

    def first(self):
        return self.row


class FakeDb:
    def __init__(self, row):
        self.row = row

    def query(self, _model):
        return FakeQuery(self.row)


def test_tenant_mailer_uses_that_store_mailbox():
    row = SimpleNamespace(
        smtp_host="smtp.gmail.com",
        smtp_port=587,
        smtp_user="store-a@example.com",
        smtp_password="secret",
        smtp_from="store-a@example.com",
        smtp_use_tls=True,
    )
    mailer = MailService.for_tenant(FakeDb(row), "tenant-a")
    assert mailer.smtp.from_email == "store-a@example.com"
    assert mailer.smtp.user == "store-a@example.com"
    assert mailer.is_configured() is True


def test_tenant_without_mailbox_does_not_send():
    mailer = MailService.for_tenant(FakeDb(SimpleNamespace()), "tenant-b")
    assert mailer.is_configured() is False
    assert mailer.send("buyer@example.com", "Hola", "texto", "<p>texto</p>") is False
