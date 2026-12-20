"""Set the official Binfrix logo on one or more tenant stores."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.db.demo_assets import STORE_LOGO_URL  # noqa: E402
from app.db.session import SessionLocal, init_db  # noqa: E402
from app.models.store_settings import StoreSettings  # noqa: E402
from app.models.tenant import Tenant  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--slug",
        action="append",
        dest="slugs",
        help="Tenant slug (repeatable). Default: prueba and joyeria-muestra",
    )
    args = parser.parse_args()
    slugs = args.slugs or ["prueba", "joyeria-muestra"]

    init_db()
    db = SessionLocal()
    try:
        for slug in slugs:
            tenant = db.query(Tenant).filter(Tenant.slug == slug).first()
            if tenant is None:
                print(f"SKIP missing tenant: {slug}")
                continue
            settings = (
                db.query(StoreSettings)
                .filter(StoreSettings.tenant_id == tenant.id)
                .first()
            )
            if settings is None:
                print(f"SKIP missing settings: {slug}")
                continue
            settings.store_logo_url = STORE_LOGO_URL
            print(f"OK {slug} -> {STORE_LOGO_URL}")
        db.commit()
        return 0
    except Exception as exc:
        db.rollback()
        print(f"ERROR: {exc}")
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
