"""Print Facebook readiness flags and inbox counts without secrets."""

from sqlalchemy import text

from app.db.session import engine


def main() -> None:
    with engine.connect() as conn:
        row = conn.execute(
            text(
                """
                SELECT
                  t.id AS tenant_id,
                  t.slug,
                  ss.facebook_messenger_enabled,
                  ss.facebook_bot_enabled,
                  CASE WHEN COALESCE(ss.facebook_page_id, '') <> '' THEN 1 ELSE 0 END AS has_page_id,
                  CASE WHEN ss.facebook_page_id = '100828762347116' THEN 1 ELSE 0 END AS page_id_matches_screenshot,
                  CASE WHEN COALESCE(ss.facebook_page_access_token, '') <> '' THEN 1 ELSE 0 END AS has_page_token,
                  CASE WHEN COALESCE(ss.whatsapp_meta_access_token, '') <> '' THEN 1 ELSE 0 END AS has_whatsapp_token,
                  CASE WHEN COALESCE(ss.whatsapp_verify_token, '') <> '' THEN 1 ELSE 0 END AS has_verify_token,
                  CASE WHEN COALESCE(ss.deepseek_api_key, '') <> '' THEN 1 ELSE 0 END AS has_deepseek
                FROM store_settings ss
                JOIN tenants t ON t.id = ss.tenant_id
                WHERE t.slug = 'comfy'
                """
            )
        ).mappings().first()
        if row is None:
            print("comfy_settings=missing")
            return
        for key, value in row.items():
            if key == "tenant_id":
                continue
            print(f"{key}={value}")
        counts = conn.execute(
            text(
                """
                SELECT thread_type, COUNT(*) AS total
                FROM social_conversations
                WHERE tenant_id = :tenant_id AND channel = 'facebook'
                GROUP BY thread_type
                """
            ),
            {"tenant_id": row["tenant_id"]},
        ).mappings().all()
        if not counts:
            print("facebook_conversations=0")
        for item in counts:
            print(f"facebook_{item['thread_type']}={item['total']}")


if __name__ == "__main__":
    main()
