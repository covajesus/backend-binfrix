"""Pure helpers for WhatsApp bot greetings, audio, and human handoff."""

from __future__ import annotations

import re
import unicodedata

HUMAN_REQUEST_PATTERNS = (
    r"\bejecutiv[oa]s?\b",
    r"\basesor(?:a|es|as)?\b",
    r"\boperador(?:a)?\b",
    r"atencion humana",
    r"hablar con (?:un |una )?(?:ejecutiv[oa]|asesor(?:a)?|agente|humano|persona|alguien)",
    r"(?:necesito|quiero|pido) (?:un |una |hablar con )?(?:ejecutiv[oa]|asesor(?:a)?|agente|humano|persona)",
    r"un humano",
)

CATALOG_REQUEST_PATTERNS = (
    r"\bcatalogos?\b",
    r"\bcatalogues?\b",
    r"\bcatalogs?\b",
    r"lista de productos",
    r"todos (?:los |sus |tus )?productos",
    r"(?:ver|manda|envia|pasa|muestra(?:me)?|mostrar) (?:el |tu |su )?(?:catalogo|catalog)",
)

CATALOG_TOOL_NAMES = frozenset(
    {
        "search_products",
        "get_product",
        "list_categories",
        "list_offers",
        "get_product_images",
        "send_product_images",
    }
)

SALES_FLOW_INSTRUCTIONS = """
Si el cliente pide fotos, imágenes o quiere ver un producto, busca ese producto y llama a send_product_images. No digas que enviaste una foto si la herramienta no la envió.
Atiende la compra paso a paso, una pregunta por mensaje:
1. Confirma el producto, la talla, el color y la cantidad.
2. Pide la ciudad o la dirección de envío.
3. Llama a quote_order_total y dile el subtotal, el costo de envío de get_shipping_cost y el total. No inventes el envío.
4. Llama a list_payment_methods y pregunta el medio de pago. Ofrece solo los medios habilitados.
5. Si elige transferencia, comparte todas las cuentas que devuelva la herramienta: banco, titular, número de cuenta, tipo de cuenta e identificación. Pide que envíe el comprobante por este chat.
Si list_payment_methods no devuelve medios listos, o la transferencia no tiene número de cuenta y no hay otro medio, no inventes datos. Di con respeto que una persona del equipo le atenderá para completar el pago y llama a request_human_assistance.
No inventes medios de pago, cuentas ni pasarelas.
Escribe cada precio con el símbolo, un espacio y coma de miles en Honduras: L 800, L 1,000, L 1,395. Usa price_label, shipping_label y total_label.
Si preguntan por ofertas, rebajas, descuentos o promociones, llama a list_offers y responde con esos productos, el precio actual y el precio regular. No digas que no hay ofertas sin consultar list_offers. No pidas ayuda humana solo porque preguntaron por ofertas.
Si piden el catálogo, la lista completa o ver todos los productos, no listes el catálogo en el chat. Envía el enlace de la tienda en línea.
""".strip()


def is_payment_proof_message(message_type: str, body: str) -> bool:
    """True when the customer sends an image or document that may be a payment receipt."""
    kind = (message_type or "").strip().lower()
    return kind in {"image", "document"}


def payment_proof_reply() -> str:
    """Acknowledge a payment receipt and explain the next shipping step."""
    return (
        "Gracias, ya recibí tu comprobante. "
        "Lo revisaremos con cuidado y, una vez verificado el pago, procederemos con el envío de tu pedido. "
        "Si necesitas agregar algún dato, escríbelo por este chat."
    )


def normalize_text(value: str) -> str:
    """Lowercase text and strip accents for stable phrase matching."""
    decomposed = unicodedata.normalize("NFD", value or "")
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", stripped).strip().lower()


def requests_human(text: str) -> bool:
    """True when the customer asks to speak with a person or executive."""
    normalized = normalize_text(text)
    if not normalized:
        return False
    return any(re.search(pattern, normalized) for pattern in HUMAN_REQUEST_PATTERNS)


def requests_catalog(text: str) -> bool:
    """True when the customer asks for the full catalog instead of one product."""
    normalized = normalize_text(text)
    if not normalized:
        return False
    return any(re.search(pattern, normalized) for pattern in CATALOG_REQUEST_PATTERNS)


def catalog_website_reply(store_url: str) -> str:
    """Send the customer to the public storefront instead of listing products."""
    url = (store_url or "").strip().rstrip("/")
    if not url:
        return (
            "Puedes ver todos los productos en la tienda en línea. "
            "Si buscas algo en particular, dime el nombre y te ayudo."
        )
    return (
        f"Puedes ver el catálogo completo en nuestra tienda: {url}\n"
        "Ahí encuentras productos, tallas y precios. "
        "Si buscas algo en particular, escríbeme y te ayudo."
    )


def is_audio_message(message_type: str, body: str) -> bool:
    """True for WhatsApp audio or voice notes stored in the inbox."""
    kind = (message_type or "").strip().lower()
    preview = (body or "").strip()
    return kind in {"audio", "voice"} or preview == "[Audio]"


def greeting_text(store_name: str) -> str:
    """Friendly first reply that identifies the virtual assistant."""
    name = (store_name or "").strip() or "la tienda"
    return (
        f"¡Hola! Soy el asistente virtual de {name}. "
        "Con gusto te ayudo."
    )


def with_greeting(store_name: str, reply: str, *, first_reply: bool) -> str:
    """Prefix the first bot reply with the virtual-assistant greeting."""
    text = (reply or "").strip()
    if not first_reply:
        return text
    greeting = greeting_text(store_name)
    if "asistente virtual" in normalize_text(text):
        return text
    if not text:
        return greeting
    return f"{greeting}\n\n{text}"


def audio_reply_text() -> str:
    """Ask the customer to write instead of sending audio."""
    return (
        "Gracias por tu mensaje. Soy un asistente virtual y no puedo escuchar audios. "
        "¿Me lo puedes escribir, por favor? Con gusto te ayudo."
    )


def human_request_reply() -> str:
    """Tell the customer that a person will continue the chat."""
    return (
        "Claro. Ya avisé al equipo para que una persona continúe contigo por este chat. "
        "En un momento te escriben."
    )


def payment_unavailable_reply() -> str:
    """Tell the customer that a person will help complete the payment."""
    return (
        "Con gusto te ayudo. En este momento no puedo completar el cobro por este chat. "
        "Ya avisé al equipo para que una persona te atienda y te indique cómo pagar. "
        "Gracias por tu paciencia."
    )


def unknown_reply() -> str:
    """Tell the customer that a person will help with an unanswered question."""
    return (
        "No tengo una respuesta segura para eso. "
        "Ya pedí ayuda a una persona del equipo para que te escriba por este chat."
    )


def catalog_lookup_reply() -> str:
    """Professional notice sent before product catalog tools run."""
    return "Estoy revisando la información de productos. Un momento, por favor."
