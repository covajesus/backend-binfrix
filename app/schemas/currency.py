"""DTOs for countries and currencies."""

from pydantic import BaseModel


class CountryOut(BaseModel):
    id: str
    code: str
    name: str
    phone_code: str = ""

    model_config = {"from_attributes": True}


class CurrencyOut(BaseModel):
    id: str
    country_id: str
    country_code: str
    country_name: str
    code: str
    name: str
    symbol: str
    locale: str = "es-CL"
    decimals: int = 0
