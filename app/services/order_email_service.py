"""Professional customer emails for a new purchase and later status changes."""

from __future__ import annotations

from html import escape

from sqlalchemy.orm import Session

from app.models.order import Order
from app.models.store_settings import StoreSettings
from app.models.tenant import Tenant
from app.services.mail_service import MailService
from app.utils.order_status import order_status_label


class OrderEmailService:
    """Builds and sends purchase and status emails for one store order."""

    def __init__(self, db: Session, mailer: MailService | None = None):
        self.db = db
        self.mailer = mailer
        self._default_mailer = mailer

    def send_purchase_confirmation(self, order: Order) -> bool:
        """Email the customer after checkout is complete."""
        store_name, currency = self._store_context(order.tenant_id)
        status_label = order_status_label(order.status)
        subject = f"Recibimos tu pedido {order.order_number} — {store_name}"
        intro = (
            f"Hola {order.customer_name}, recibimos tu compra en {store_name}. "
            f"El pedido {order.order_number} quedó en estado {status_label}."
        )
        return self._send(order, store_name, currency, subject, intro, status_label)

    def send_status_update(self, order: Order) -> bool:
        """Email the customer when the order status changes."""
        store_name, currency = self._store_context(order.tenant_id)
        status_label = order_status_label(order.status)
        subject = f"Tu pedido {order.order_number} está {status_label}"
        intro = (
            f"Hola {order.customer_name}, el estado de tu pedido {order.order_number} "
            f"en {store_name} ahora es {status_label}."
        )
        return self._send(order, store_name, currency, subject, intro, status_label)

    def _store_context(self, tenant_id: str) -> tuple[str, str]:
        tenant = self.db.get(Tenant, tenant_id)
        settings = (
            self.db.query(StoreSettings)
            .filter(StoreSettings.tenant_id == tenant_id)
            .first()
        )
        store_name = (tenant.name if tenant else "") or "la tienda"
        currency = ""
        if settings is not None:
            currency = str(getattr(settings, "google_shopping_currency", "") or "")
        return store_name, currency

    def _send(
        self,
        order: Order,
        store_name: str,
        currency: str,
        subject: str,
        intro: str,
        status_label: str,
    ) -> bool:
        text_body = self._text_body(order, intro, status_label, currency)
        html_body = self._html_body(order, store_name, intro, status_label, currency)
        mailer = self._default_mailer or MailService.for_tenant(self.db, order.tenant_id)
        return mailer.send(order.customer_email, subject, text_body, html_body)

    def _money(self, amount: int, currency: str) -> str:
        formatted = f"{int(amount or 0):,}".replace(",", ".")
        return f"{currency} {formatted}".strip() if currency else formatted

    def _text_body(self, order: Order, intro: str, status_label: str, currency: str) -> str:
        lines = [
            intro,
            "",
            f"Pedido: {order.order_number}",
            f"Estado: {status_label}",
            f"Cliente: {order.customer_name}",
            f"Correo: {order.customer_email}",
            f"Teléfono: {order.customer_phone}",
            f"Dirección: {order.shipping_address}, {order.city}",
            "",
            "Productos:",
        ]
        for item in order.items or []:
            title = item.get("product_title") or "Producto"
            qty = item.get("quantity") or 1
            price = int(item.get("unit_price") or 0) * int(qty)
            lines.append(f"- {title} x{qty}: {self._money(price, currency)}")
        lines.extend(["", f"Total: {self._money(order.total, currency)}"])
        return "\n".join(lines)

    def _html_body(
        self,
        order: Order,
        store_name: str,
        intro: str,
        status_label: str,
        currency: str,
    ) -> str:
        rows = []
        for item in order.items or []:
            title = escape(str(item.get("product_title") or "Producto"))
            qty = int(item.get("quantity") or 1)
            price = int(item.get("unit_price") or 0) * qty
            rows.append(
                "<tr>"
                f"<td style='padding:10px 0;border-bottom:1px solid #eee;'>{title}</td>"
                f"<td style='padding:10px 0;border-bottom:1px solid #eee;text-align:center;'>{qty}</td>"
                f"<td style='padding:10px 0;border-bottom:1px solid #eee;text-align:right;'>{escape(self._money(price, currency))}</td>"
                "</tr>"
            )
        items_html = "".join(rows) or (
            "<tr><td colspan='3' style='padding:10px 0;'>Sin productos</td></tr>"
        )
        return f"""
        <div style="background:#f5f5f5;padding:24px;font-family:Arial,sans-serif;color:#111;">
          <div style="max-width:560px;margin:0 auto;background:#fff;border-radius:12px;overflow:hidden;">
            <div style="background:#111;color:#fff;padding:20px 24px;">
              <p style="margin:0;font-size:12px;letter-spacing:.08em;text-transform:uppercase;">{escape(store_name)}</p>
              <h1 style="margin:8px 0 0;font-size:22px;">Pedido {escape(order.order_number)}</h1>
            </div>
            <div style="padding:24px;">
              <p style="margin:0 0 16px;line-height:1.5;">{escape(intro)}</p>
              <p style="margin:0 0 20px;">
                <span style="display:inline-block;background:#f3f4f6;border-radius:999px;padding:6px 12px;font-weight:700;">
                  {escape(status_label)}
                </span>
              </p>
              <table style="width:100%;border-collapse:collapse;font-size:14px;">
                <thead>
                  <tr>
                    <th align="left" style="padding-bottom:8px;">Producto</th>
                    <th style="padding-bottom:8px;">Cant.</th>
                    <th align="right" style="padding-bottom:8px;">Importe</th>
                  </tr>
                </thead>
                <tbody>{items_html}</tbody>
              </table>
              <p style="margin:16px 0 20px;text-align:right;font-size:18px;font-weight:700;">
                Total {escape(self._money(order.total, currency))}
              </p>
              <div style="background:#f8fafc;border-radius:8px;padding:14px 16px;font-size:14px;line-height:1.5;">
                <strong>Datos de entrega</strong><br />
                {escape(order.customer_name)}<br />
                {escape(order.customer_email)} · {escape(order.customer_phone)}<br />
                {escape(order.shipping_address)}, {escape(order.city)}
              </div>
            </div>
          </div>
        </div>
        """
