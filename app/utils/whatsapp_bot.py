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

CATALOG_TOOL_NAMES = frozenset(
    {"search_products", "get_product", "list_categories", "get_product_images", "send_product_images"}
)

SALES_FLOW_INSTRUCTIONS = """
Si el cliente pide fotos, imágenes o quiere ver un producto, busca ese producto y llama a send_product_images. No digas que enviaste una foto si la herramienta no la envió.
Cuando el cliente quiera comprar, cerrar un pedido o pagar, llama a list_payment_methods y pregunta con qué medio de pago quiere pagar. Ofrece únicamente los medios que esa herramienta devuelva como habilitados en esta tienda. No inventes medios de pago, cuentas ni pasarelas.
""".strip()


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


def unknown_reply() -> str:
    """Tell the customer that a person will help with an unanswered question."""
    return (
        "No tengo una respuesta segura para eso. "
        "Ya pedí ayuda a una persona del equipo para que te escriba por este chat."
    )


def catalog_lookup_reply() -> str:
    """Professional notice sent before product catalog tools run."""
    return "Estoy revisando la información de productos. Un momento, por favor."
