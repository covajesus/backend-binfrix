"""Customer-facing money labels."""

from app.utils.catalog_offers import asks_for_offers, compare_at_price
from app.utils.money import format_money


def test_format_money_uses_space_and_honduras_comma_thousands():
    assert format_money(800, "L") == "L 800"
    assert format_money(1000, "L") == "L 1,000"
    assert format_money(1395, "L") == "L 1,395"
    assert format_money(5700, "$", currency="CLP") == "$ 5.700"
    assert format_money(5700, "L", currency="HNL", locale="es-HN") == "L 5,700"
    assert format_money(60, "US$", currency="USD") == "US$ 60"
    assert format_money(1500, "US$", currency="USD") == "US$ 1,500"


def test_compare_at_price_reads_regular_price_note():
    assert compare_at_price(1395, 0, "Precio regular: L 1,800.") == 1800
    assert compare_at_price(1395, 1800, "") == 1800
    assert compare_at_price(1395, 0, "Sin oferta") == 0


def test_asks_for_offers_matches_customer_wording():
    assert asks_for_offers("Hay rebajas? O ofertas?")
    assert not asks_for_offers("Edredon")
