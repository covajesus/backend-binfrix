"""Repository and service for countries and currencies."""

from sqlalchemy.orm import Session, joinedload

from app.models.currency import Country, Currency
from app.schemas.currency import CountryOut, CurrencyOut


class CurrencyRepository:
    def __init__(self, db: Session):
        self.db = db

    def list_countries(self) -> list[Country]:
        return (
            self.db.query(Country)
            .filter(Country.is_active.is_(True))
            .order_by(Country.name.asc())
            .all()
        )

    def list_currencies(self) -> list[Currency]:
        return (
            self.db.query(Currency)
            .options(joinedload(Currency.country))
            .join(Country, Currency.country_id == Country.id)
            .filter(Currency.is_active.is_(True), Country.is_active.is_(True))
            .order_by(Country.name.asc(), Currency.code.asc())
            .all()
        )

    def get_by_id(self, currency_id: str) -> Currency | None:
        return (
            self.db.query(Currency)
            .options(joinedload(Currency.country))
            .filter(Currency.id == currency_id)
            .first()
        )

    def get_by_code(self, code: str) -> Currency | None:
        normalized = (code or "").strip().upper()
        if not normalized:
            return None
        return (
            self.db.query(Currency)
            .options(joinedload(Currency.country))
            .filter(Currency.code == normalized, Currency.is_active.is_(True))
            .first()
        )


class CurrencyService:
    def __init__(self, db: Session):
        self.repo = CurrencyRepository(db)

    def list_countries(self) -> list[CountryOut]:
        return [CountryOut.model_validate(item) for item in self.repo.list_countries()]

    def list_currencies(self) -> list[CurrencyOut]:
        result: list[CurrencyOut] = []
        for item in self.repo.list_currencies():
            result.append(
                CurrencyOut(
                    id=item.id,
                    country_id=item.country_id,
                    country_code=item.country.code if item.country else "",
                    country_name=item.country.name if item.country else "",
                    code=item.code,
                    name=item.name,
                    symbol=item.symbol,
                    locale=item.locale,
                    decimals=item.decimals,
                )
            )
        return result
