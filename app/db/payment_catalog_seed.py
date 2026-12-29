"""Idempotent seed for banks, account types, and identity documents by country."""

from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models.payment_catalog import PaymentAccountType, PaymentBank, PaymentIdentityDocument

PAYMENT_BANKS: tuple[tuple[str, str, str], ...] = (
    ("HN", "atlantida", "Banco Atlántida"),
    ("HN", "bac", "BAC Credomatic"),
    ("HN", "ficohsa", "Banco Ficohsa"),
    ("HN", "occidente", "Banco de Occidente"),
    ("HN", "banpais", "Banpaís"),
    ("HN", "davivienda", "Banco Davivienda"),
    ("HN", "lafise", "Banco Lafise"),
    ("HN", "promerica", "Banco Promerica"),
    ("HN", "bantrab", "Banco de los Trabajadores"),
    ("HN", "popular", "Banco Popular"),
    ("HN", "azteca", "Banco Azteca"),
    ("HN", "cuscatlan", "Banco Cuscatlán"),
    ("HN", "banhcafe", "BANHCAFE"),
    ("CL", "chile", "Banco de Chile"),
    ("CL", "estado", "BancoEstado"),
    ("CL", "santander", "Santander"),
    ("CL", "bci", "BCI"),
    ("CL", "scotiabank", "Scotiabank"),
    ("CL", "itau", "Itaú"),
    ("CL", "security", "Banco Security"),
    ("CL", "falabella", "Banco Falabella"),
    ("CL", "ripley", "Banco Ripley"),
    ("CL", "bice", "BICE"),
    ("CL", "consorcio", "Banco Consorcio"),
    ("CL", "internacional", "Banco Internacional"),
    ("CO", "bancolombia", "Bancolombia"),
    ("CO", "bogota", "Banco de Bogotá"),
    ("CO", "davivienda", "Davivienda"),
    ("CO", "bbva", "BBVA Colombia"),
    ("CO", "occidente", "Banco de Occidente"),
    ("CO", "popular", "Banco Popular"),
    ("CO", "avvillas", "Banco AV Villas"),
    ("CO", "colpatria", "Scotiabank Colpatria"),
    ("CO", "cajasocial", "Banco Caja Social"),
    ("CO", "agrario", "Banco Agrario"),
    ("CO", "falabella", "Banco Falabella"),
    ("VE", "bancamiga", "Bancamiga"),
    ("VE", "banesco", "Banesco"),
    ("VE", "mercantil", "Mercantil"),
    ("VE", "venezuela", "Banco de Venezuela"),
    ("VE", "provincial", "Provincial"),
    ("VE", "bnc", "BNC"),
    ("VE", "bod", "BOD"),
    ("VE", "bicentenario", "Bicentenario"),
)

PAYMENT_ACCOUNT_TYPES: tuple[tuple[str, str, str], ...] = (
    ("HN", "savings", "Cuenta de ahorro"),
    ("HN", "checking", "Cuenta de cheques"),
    ("CL", "checking", "Cuenta corriente"),
    ("CL", "vista", "Cuenta vista"),
    ("CL", "savings", "Cuenta de ahorro"),
    ("CL", "rut", "Cuenta RUT"),
    ("CO", "savings", "Cuenta de ahorros"),
    ("CO", "checking", "Cuenta corriente"),
    ("VE", "savings", "Cuenta de ahorro"),
    ("VE", "checking", "Cuenta corriente"),
)

PAYMENT_IDENTITY_DOCUMENTS: tuple[tuple[str, str, str], ...] = (
    ("HN", "dni", "Tarjeta de identidad (DNI)"),
    ("CL", "rut", "RUT"),
    ("VE", "cedula", "Cédula de identidad"),
    ("CO", "cedula", "Cédula de ciudadanía"),
)


def _upsert(
    db: Session,
    model,
    rows: tuple[tuple[str, str, str], ...],
) -> bool:
    existing = {(row.country_code, row.code): row for row in db.query(model).all()}
    changed = False
    for index, (country, code, name) in enumerate(rows):
        current = existing.get((country, code))
        if current is None:
            db.add(
                model(
                    country_code=country,
                    code=code,
                    name=name,
                    sort_order=index,
                    is_active=True,
                )
            )
            changed = True
            continue
        if current.name != name or current.sort_order != index or not current.is_active:
            current.name = name
            current.sort_order = index
            current.is_active = True
            changed = True
    return changed


def seed_payment_catalog(db: Session) -> None:
    """Insert or refresh country payment catalog rows."""
    changed = False
    changed = _upsert(db, PaymentBank, PAYMENT_BANKS) or changed
    changed = _upsert(db, PaymentAccountType, PAYMENT_ACCOUNT_TYPES) or changed
    changed = _upsert(db, PaymentIdentityDocument, PAYMENT_IDENTITY_DOCUMENTS) or changed
    if changed:
        db.commit()


def ensure_payment_catalog() -> None:
    """Run the payment catalog seed during init_db()."""
    db = SessionLocal()
    try:
        seed_payment_catalog(db)
    finally:
        db.close()
