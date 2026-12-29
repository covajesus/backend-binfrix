"""Idempotent seed for countries and currencies tables."""

from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models.currency import Country, Currency

DEFAULT_COUNTRIES_AND_CURRENCIES = [
    # (country_code, country_name, phone_code, currency_code, currency_name, symbol, locale, decimals)
    ("HN", "Honduras", "+504", "HNL", "Lempira", "L", "es-HN", 0),
    ("CL", "Chile", "+56", "CLP", "Peso chileno", "$", "es-CL", 0),
    ("US", "Estados Unidos", "+1", "USD", "Dólar estadounidense", "US$", "en-US", 2),
    ("MX", "México", "+52", "MXN", "Peso mexicano", "MX$", "es-MX", 2),
    ("CO", "Colombia", "+57", "COP", "Peso colombiano", "COP$", "es-CO", 0),
    ("GT", "Guatemala", "+502", "GTQ", "Quetzal", "Q", "es-GT", 2),
    ("SV", "El Salvador", "+503", "USD", "Dólar (El Salvador)", "$", "es-SV", 2),
    ("CR", "Costa Rica", "+506", "CRC", "Colón costarricense", "₡", "es-CR", 0),
    ("NI", "Nicaragua", "+505", "NIO", "Córdoba", "C$", "es-NI", 2),
    ("PA", "Panamá", "+507", "PAB", "Balboa", "B/.", "es-PA", 2),
    ("PE", "Perú", "+51", "PEN", "Sol peruano", "S/", "es-PE", 2),
    ("DO", "República Dominicana", "+1", "DOP", "Peso dominicano", "RD$", "es-DO", 2),
    ("AR", "Argentina", "+54", "ARS", "Peso argentino", "ARS$", "es-AR", 0),
    ("VE", "Venezuela", "+58", "VES", "Bolívar", "Bs.", "es-VE", 2),
    ("ES", "España", "+34", "EUR", "Euro", "€", "es-ES", 2),
    ("EC", "Ecuador", "+593", "USD", "Dólar (Ecuador)", "$", "es-EC", 2),
    ("UY", "Uruguay", "+598", "UYU", "Peso uruguayo", "$U", "es-UY", 0),
    ("PY", "Paraguay", "+595", "PYG", "Guaraní", "₲", "es-PY", 0),
    ("BO", "Bolivia", "+591", "BOB", "Boliviano", "Bs", "es-BO", 2),
    ("BR", "Brasil", "+55", "BRL", "Real brasileño", "R$", "pt-BR", 2),
]


def seed_countries_and_currencies(db: Session) -> None:
    """Insert missing countries and their default currencies."""
    existing_countries = {c.code: c for c in db.query(Country).all()}
    existing_currencies = {
        (cur.country_id, cur.code): cur for cur in db.query(Currency).all()
    }

    changed = False
    for c_code, c_name, phone, cur_code, cur_name, symbol, locale, decimals in DEFAULT_COUNTRIES_AND_CURRENCIES:
        country = existing_countries.get(c_code)
        if country is None:
            country = Country(code=c_code, name=c_name, phone_code=phone, is_active=True)
            db.add(country)
            db.flush()
            existing_countries[c_code] = country
            changed = True

        if (country.id, cur_code) not in existing_currencies:
            currency = Currency(
                country_id=country.id,
                code=cur_code,
                name=cur_name,
                symbol=symbol,
                locale=locale,
                decimals=decimals,
                is_active=True,
            )
            db.add(currency)
            existing_currencies[(country.id, cur_code)] = currency
            changed = True
        elif cur_code == "HNL":
            currency = existing_currencies[(country.id, cur_code)]
            if currency.locale != locale:
                currency.locale = locale
                changed = True

    if changed:
        db.commit()


def ensure_countries_and_currencies() -> None:
    """Run idempotent country/currency seed during init_db()."""
    db = SessionLocal()
    try:
        seed_countries_and_currencies(db)
    finally:
        db.close()
