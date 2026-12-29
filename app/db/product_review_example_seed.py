"""Insert labeled demonstration reviews when a product does not already have them.

Existing example rows are left unchanged. Authentic product_reviews rows are never written.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models.catalog import CatalogProduct
from app.models.product_review import ProductReviewExample
from app.models.tenant import Tenant

COTTON_DUVET_PRODUCT_ID = "07badf5e-e7a9-47a9-9e81-2006eb426e80"

_BASE_SAMPLES = (
    ("sample-1", "María L.", 5, "2026-12-18T15:10:00"),
    ("sample-2", "Carlos R.", 4, "2026-12-12T11:40:00"),
    ("sample-3", "Ana P.", 5, "2026-12-04T09:05:00"),
    ("sample-4", "Luis M.", 5, "2026-11-27T18:22:00"),
    ("sample-5", "Sofía G.", 5, "2026-11-19T13:48:00"),
)

_DUVET_COMMENTS = (
    "El edredón de algodón llegó suave y se siente fresco. Lo usamos en la cama matrimonial y no da calor.",
    "Buena calidad. El acolchado es parejo y el color se ve igual que en la foto. Le doy 4 porque el empaque llegó un poco arrugado, pero el edredón estaba bien.",
    "Muy cómodo.",
    "El tamaño sirve y el algodón se siente natural. Después del primer lavado no se deformó y el relleno quedó parejo. Lo dejaría así: cómodo para usarlo todas las noches.",
    "Lo compré para el cuarto de visitas. Abriga sin pesar y las fundas combinan bien. Lo volvería a pedir.",
)

_SHEET_COMMENTS = (
    "Las sábanas llegaron suaves y el color gris se ve parejo. En la cama quedan frescas y no se arrugan tanto.",
    "Buena calidad. El juego cubre bien el colchón. Le doy 4 porque una funda llegó un poco marcada del empaque, pero la tela estaba bien.",
    "Muy suaves.",
    "Las uso todas las noches y después del lavado siguen suaves. El elástico sujeta bien y el tamaño coincide con lo pedido.",
    "Las compré para renovar el cuarto. Abrigan sin dar calor y combinan con el edredón. Las volvería a pedir.",
)


def _generic_comments(product_name: str) -> tuple[str, ...]:
    name = product_name or "este producto"
    return (
        f"{name} se ve bien y llegó en buen estado.",
        f"Usé {name} varios días. La calidad es correcta y el acabado se nota cuidado. El envío tardó un poco más de lo esperado.",
        "Me gustó.",
        f"{name} cumple para el uso diario. No es perfecto: el empaque venía marcado, pero el producto estaba completo y sin daños. Lo seguiría usando.",
        f"Buena compra. {name} coincide con la descripción y es cómodo de usar.",
    )


def samples_for_product(product: CatalogProduct) -> list[dict]:
    """Return the five labeled demonstration samples for one catalog product."""
    title = product.title or ""
    if product.id == COTTON_DUVET_PRODUCT_ID or "edredones de algod" in title.lower():
        comments = _DUVET_COMMENTS
    elif "sábana" in title.lower() or "sabana" in title.lower():
        comments = _SHEET_COMMENTS
    else:
        comments = _generic_comments(title)
    rows = []
    for index, (sample_key, display_name, rating, created_at) in enumerate(_BASE_SAMPLES):
        rows.append(
            {
                "sample_key": sample_key,
                "display_name": display_name,
                "rating": rating,
                "comment": comments[index],
                "created_at": datetime.fromisoformat(created_at).replace(tzinfo=timezone.utc),
            }
        )
    return rows


def seed_product_review_examples(db: Session) -> int:
    """Insert missing demonstration reviews. Never updates or deletes stored rows."""
    inserted = 0
    tenants = db.query(Tenant).all()
    for tenant in tenants:
        products = db.query(CatalogProduct).filter(CatalogProduct.tenant_id == tenant.id).all()
        existing = {
            (row.product_id, row.sample_key)
            for row in db.query(ProductReviewExample.product_id, ProductReviewExample.sample_key)
            .filter(ProductReviewExample.tenant_id == tenant.id)
            .all()
        }
        for product in products:
            for sample in samples_for_product(product):
                key = (product.id, sample["sample_key"])
                if key in existing:
                    continue
                db.add(
                    ProductReviewExample(
                        tenant_id=tenant.id,
                        product_id=product.id,
                        sample_key=sample["sample_key"],
                        display_name=sample["display_name"],
                        rating=sample["rating"],
                        comment=sample["comment"],
                        is_visible=False,
                        testing_status_id=1,
                        created_at=sample["created_at"],
                    )
                )
                existing.add(key)
                inserted += 1
    if inserted:
        db.commit()
    return inserted
