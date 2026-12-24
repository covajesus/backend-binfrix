"""Public & admin catalog endpoints for countries and currencies."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.currency import CountryOut, CurrencyOut
from app.services.currency_service import CurrencyService

router = APIRouter(prefix="/currencies", tags=["currencies"])


@router.get("", response_model=list[CurrencyOut])
def list_currencies(db: Session = Depends(get_db)) -> list[CurrencyOut]:
    """Return all active currencies with their linked country metadata."""
    return CurrencyService(db).list_currencies()


@router.get("/countries", response_model=list[CountryOut])
def list_countries(db: Session = Depends(get_db)) -> list[CountryOut]:
    """Return all active countries."""
    return CurrencyService(db).list_countries()
