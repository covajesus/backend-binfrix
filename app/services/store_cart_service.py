"""Persist storefront carts and send abandoned-cart reminders."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from html import escape

from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.exceptions import NotFoundError
from app.models.customer import Customer
from app.models.store_cart import StoreCart
from app.models.store_settings import StoreSettings
from app.models.tenant import Tenant
from app.repositories.store_cart_repository import StoreCartRepository
from app.schemas.store_cart import StoreCartOut, StoreCartUpdate
from app.services.base import BaseService
from app.services.mail_service import MailService

REMINDER_HOURS = 4
MAX_REMINDERS = 6
MAX_LINES = 50


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class StoreCartService(BaseService):
    """Keeps one cart per guest token or signed-in customer."""

    def __init__(self, db: Session):
        super().__init__(db)
        self.repo = StoreCartRepository(db)

    def get_cart(
        self,
        tenant_slug: str,
        cart_id: str = "",
        customer: Customer | None = None,
    ) -> StoreCartOut:
        tenant = self._tenant(tenant_slug)
        self.repo.tenant_id = tenant.id
        cart = self._resolve_cart(tenant.id, cart_id, customer, create=False)
        if cart is None:
            return StoreCartOut(cart_id="", items=[])
        return self._to_out(cart)

    def save_cart(
        self,
        tenant_slug: str,
        payload: StoreCartUpdate,
        customer: Customer | None = None,
    ) -> StoreCartOut:
        tenant = self._tenant(tenant_slug)
        self.repo.tenant_id = tenant.id
        cart = self._resolve_cart(tenant.id, payload.cart_id, customer, create=True)
        if customer is not None:
            self._merge_guest_cart(tenant.id, payload.cart_id, cart)
            cart.customer_id = customer.id
            if not payload.customer_email:
                payload.customer_email = customer.email
            if not payload.customer_name:
                payload.customer_name = f"{customer.first_name} {customer.last_name}".strip()

        cart.items = self._normalize_items(payload.items)
        flag_modified(cart, "items")
        if payload.customer_email.strip():
            cart.customer_email = payload.customer_email.strip()
        if payload.customer_name.strip():
            cart.customer_name = payload.customer_name.strip()
        cart.updated_at = utcnow()
        if not cart.items:
            cart.reminder_count = 0
            cart.last_reminded_at = None
        self.commit()
        self.db.refresh(cart)
        return self._to_out(cart)

    def clear_cart(
        self,
        tenant_slug: str,
        cart_id: str = "",
        customer: Customer | None = None,
    ) -> StoreCartOut:
        return self.save_cart(
            tenant_slug,
            StoreCartUpdate(cart_id=cart_id, items=[]),
            customer,
        )

    def send_due_reminders(self) -> int:
        """Email shoppers who signed in or already entered a checkout email."""
        cutoff = utcnow() - timedelta(hours=REMINDER_HOURS)
        carts = self.repo.list_remindable()
        sent = 0
        for cart in carts:
            if not cart.items:
                continue
            if cart.customer_id:
                customer = self.db.get(Customer, cart.customer_id)
                if customer is None or not (customer.email or "").strip():
                    continue
                cart.customer_email = customer.email.strip()
                if not cart.customer_name:
                    cart.customer_name = f"{customer.first_name} {customer.last_name}".strip()
            elif not (cart.customer_email or "").strip():
                continue
            if cart.reminder_count >= MAX_REMINDERS:
                continue
            updated = cart.updated_at or cart.created_at
            if updated and updated.tzinfo is None:
                updated = updated.replace(tzinfo=timezone.utc)
            if updated and updated > cutoff:
                continue
            last = cart.last_reminded_at
            if last and last.tzinfo is None:
                last = last.replace(tzinfo=timezone.utc)
            if last and last > cutoff:
                continue
            if self._send_reminder(cart):
                cart.reminder_count = int(cart.reminder_count or 0) + 1
                cart.last_reminded_at = utcnow()
                sent += 1
        if sent:
            self.commit()
        return sent

    def _send_reminder(self, cart: StoreCart) -> bool:
        tenant = self.db.get(Tenant, cart.tenant_id)
        store_name = (tenant.name if tenant else "") or "la tienda"
        settings = (
            self.db.query(StoreSettings)
            .filter(StoreSettings.tenant_id == cart.tenant_id)
            .first()
        )
        store_url = (settings.store_url if settings else "") or ""
        name = cart.customer_name or "hola"
        lines = []
        html_rows = []
        for item in cart.items or []:
            title = str(item.get("name") or "Producto")
            qty = int(item.get("quantity") or 1)
            lines.append(f"- {title} x{qty}")
            html_rows.append(
                f"<li>{escape(title)} · Cant. {qty}</li>"
            )
        checkout_url = f"{store_url.rstrip('/')}/checkout" if store_url else "/checkout"
        subject = f"Olvidaste tu carrito en {store_name}"
        intro = (
            f"Hola {name}, dejaste productos en tu carrito de {store_name}. "
            "Siguen guardados para que termines la compra cuando quieras."
        )
        text_body = "\n".join([intro, "", "Productos:", *lines, "", f"Continuar: {checkout_url}"])
        html_body = f"""
        <div style="background:#f5f5f5;padding:24px;font-family:Arial,sans-serif;color:#111;">
          <div style="max-width:560px;margin:0 auto;background:#fff;border-radius:12px;padding:24px;">
            <p style="margin:0 0 8px;font-size:12px;letter-spacing:.08em;text-transform:uppercase;">{escape(store_name)}</p>
            <h1 style="margin:0 0 16px;font-size:22px;">Tu carrito te espera</h1>
            <p style="margin:0 0 16px;line-height:1.5;">{escape(intro)}</p>
            <ul>{''.join(html_rows)}</ul>
            <p style="margin:20px 0 0;">
              <a href="{escape(checkout_url)}" style="display:inline-block;background:#111;color:#fff;padding:12px 18px;border-radius:8px;text-decoration:none;">
                Volver al carrito
              </a>
            </p>
          </div>
        </div>
        """
        mailer = MailService.for_tenant(self.db, cart.tenant_id)
        return mailer.send(cart.customer_email, subject, text_body, html_body)

    def _tenant(self, tenant_slug: str) -> Tenant:
        tenant = (
            self.db.query(Tenant)
            .filter(Tenant.slug == tenant_slug, Tenant.status == "active")
            .first()
        )
        if tenant is None:
            raise NotFoundError("Tienda no encontrada")
        return tenant

    def _resolve_cart(
        self,
        tenant_id: str,
        cart_id: str,
        customer: Customer | None,
        create: bool,
    ) -> StoreCart | None:
        guest = self.repo.get_by_cart_id(cart_id) if cart_id else None
        cart = None
        if customer is not None:
            cart = self.repo.get_by_customer(customer.id)
            if cart is not None and guest is not None and guest.id != cart.id:
                self._merge_guest_cart(tenant_id, cart_id, cart)
                self.commit()
            elif cart is None:
                cart = guest
        elif guest is not None:
            cart = guest

        if cart is None and create:
            new_id = str(uuid.uuid4())
            cart = StoreCart(
                id=new_id,
                tenant_id=tenant_id,
                guest_token=new_id,
                items=[],
            )
            self.repo.add(cart)
        return cart

    def _merge_guest_cart(self, tenant_id: str, cart_id: str, target: StoreCart) -> None:
        if not cart_id or cart_id == target.id:
            return
        guest = self.repo.get_by_cart_id(cart_id)
        if guest is None or guest.id == target.id:
            return
        merged = {item.get("key"): dict(item) for item in (target.items or []) if item.get("key")}
        for item in guest.items or []:
            key = item.get("key")
            if not key:
                continue
            if key in merged:
                merged[key]["quantity"] = int(merged[key].get("quantity") or 0) + int(
                    item.get("quantity") or 0
                )
            else:
                merged[key] = dict(item)
        target.items = list(merged.values())
        flag_modified(target, "items")
        if guest.customer_email and not target.customer_email:
            target.customer_email = guest.customer_email
        guest.items = []
        flag_modified(guest, "items")
        guest.customer_id = None

    def _normalize_items(self, items) -> list[dict]:
        normalized = []
        for raw in items[:MAX_LINES]:
            data = raw.model_dump(by_alias=True) if hasattr(raw, "model_dump") else dict(raw)
            product_id = str(data.get("productId") or data.get("product_id") or "").strip()
            name = str(data.get("name") or "").strip()
            if not product_id or not name:
                continue
            size = str(data.get("size") or "").strip()
            key = str(data.get("key") or f"{product_id}-{size}")
            normalized.append(
                {
                    "key": key,
                    "productId": product_id,
                    "sku": str(data.get("sku") or ""),
                    "name": name,
                    "subtitle": str(data.get("subtitle") or ""),
                    "image": str(data.get("image") or ""),
                    "price": max(0, int(data.get("price") or 0)),
                    "size": size,
                    "quantity": max(1, min(99, int(data.get("quantity") or 1))),
                }
            )
        return normalized

    def _to_out(self, cart: StoreCart) -> StoreCartOut:
        return StoreCartOut(
            cart_id=cart.id,
            customer_email=cart.customer_email or "",
            customer_name=cart.customer_name or "",
            items=list(cart.items or []),
        )
