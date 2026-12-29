"""Definición y normalización de medios de pago (sandbox o production)."""

from __future__ import annotations

ENVIRONMENTS = ("sandbox", "production")
SECRET_FIELDS = ("api_key", "api_secret")


def _environment(value: object, default: str = "sandbox") -> str:
    env = str(value or default).strip().lower()
    return env if env in ENVIRONMENTS else "sandbox"


def _text(value: object) -> str:
    return str(value or "").strip()


def _enabled(bucket: dict, key: str, default: bool) -> bool:
    raw = bucket.get(key) if isinstance(bucket.get(key), dict) else {}
    if "enabled" not in raw:
        return default
    return bool(raw.get("enabled"))


def _keep_secret(incoming: dict, previous: dict, field: str) -> str:
    value = _text(incoming.get(field))
    if value:
        return value
    return _text(previous.get(field))


def _transfer_fields(bucket: dict, raw: dict, default_enabled: bool) -> dict:
    """Normalize a bank-transfer method bucket."""
    return {
        "enabled": _enabled(bucket, "transfer", default_enabled),
        "environment": _environment(raw.get("environment")),
        "bank": _text(raw.get("bank")),
        "account_holder": _text(raw.get("account_holder")),
        "account_number": _text(raw.get("account_number")),
        "account_type": _text(raw.get("account_type")),
        "identity_number": _text(raw.get("identity_number")),
    }


def _copy_transfer_if_empty(target: dict, source: dict) -> dict:
    """Reuse saved bank details when a new country bucket is still empty."""
    if _text(target.get("account_number")) or not _text(source.get("account_number")):
        return target
    copied = dict(target)
    for key in ("bank", "account_holder", "account_number", "account_type", "identity_number"):
        if not _text(copied.get(key)):
            copied[key] = _text(source.get(key))
    return copied


def default_payment_methods() -> dict:
    return {
        "CL": {
            "webpay": {"enabled": False, "environment": "sandbox"},
            "transfer": {
                "enabled": True,
                "environment": "sandbox",
                "bank": "",
                "account_holder": "",
                "account_number": "",
                "account_type": "",
                "identity_number": "",
            },
        },
        "VE": {
            "pago_movil": {
                "enabled": False,
                "environment": "sandbox",
                "bank": "",
                "rif": "",
                "phone": "",
                "mode": "manual",
            },
            "zelle": {
                "enabled": False,
                "environment": "sandbox",
                "holder_name": "",
                "email": "",
                "phone": "",
            },
            "binance": {
                "enabled": False,
                "environment": "sandbox",
                "merchant_id": "",
                "api_key": "",
                "api_secret": "",
                "currency": "USDT",
            },
        },
        "CO": {
            "payu": {
                "enabled": False,
                "environment": "sandbox",
                "merchant_id": "",
                "account_id": "",
                "api_key": "",
            },
            "wompi": {
                "enabled": False,
                "environment": "sandbox",
                "public_key": "",
                "private_key": "",
                "integrity": "",
            },
            "transfer": {
                "enabled": True,
                "environment": "sandbox",
                "bank": "",
                "account_holder": "",
                "account_number": "",
                "account_type": "",
                "identity_number": "",
            },
        },
        "HN": {
            "transfer": {
                "enabled": True,
                "environment": "sandbox",
                "bank": "",
                "account_holder": "",
                "account_number": "",
                "account_type": "",
                "identity_number": "",
            },
        },
    }


def merge_payment_methods(raw: dict | None, previous: dict | None = None) -> dict:
    defaults = default_payment_methods()
    source = raw if isinstance(raw, dict) else {}
    prior = previous if isinstance(previous, dict) else {}
    cl = source.get("CL") if isinstance(source.get("CL"), dict) else {}
    ve = source.get("VE") if isinstance(source.get("VE"), dict) else {}
    prior_ve = prior.get("VE") if isinstance(prior.get("VE"), dict) else {}
    prior_co = prior.get("CO") if isinstance(prior.get("CO"), dict) else {}
    co = source.get("CO") if isinstance(source.get("CO"), dict) else {}
    webpay = cl.get("webpay") if isinstance(cl.get("webpay"), dict) else {}
    transfer = cl.get("transfer") if isinstance(cl.get("transfer"), dict) else {}
    pago = ve.get("pago_movil") if isinstance(ve.get("pago_movil"), dict) else {}
    zelle = ve.get("zelle") if isinstance(ve.get("zelle"), dict) else {}
    binance = ve.get("binance") if isinstance(ve.get("binance"), dict) else {}
    prior_binance = prior_ve.get("binance") if isinstance(prior_ve.get("binance"), dict) else {}
    payu = co.get("payu") if isinstance(co.get("payu"), dict) else {}
    prior_payu = prior_co.get("payu") if isinstance(prior_co.get("payu"), dict) else {}
    wompi = co.get("wompi") if isinstance(co.get("wompi"), dict) else {}
    prior_wompi = prior_co.get("wompi") if isinstance(prior_co.get("wompi"), dict) else {}
    co_transfer = co.get("transfer") if isinstance(co.get("transfer"), dict) else {}
    hn = source.get("HN") if isinstance(source.get("HN"), dict) else {}
    hn_transfer = hn.get("transfer") if isinstance(hn.get("transfer"), dict) else {}
    prior_hn = prior.get("HN") if isinstance(prior.get("HN"), dict) else {}
    prior_hn_transfer = prior_hn.get("transfer") if isinstance(prior_hn.get("transfer"), dict) else {}
    prior_cl = prior.get("CL") if isinstance(prior.get("CL"), dict) else {}
    prior_cl_transfer = prior_cl.get("transfer") if isinstance(prior_cl.get("transfer"), dict) else {}
    cl_transfer_now = {
        "bank": _text(transfer.get("bank")),
        "account_holder": _text(transfer.get("account_holder")),
        "account_number": _text(transfer.get("account_number")),
        "account_type": _text(transfer.get("account_type")),
        "identity_number": _text(transfer.get("identity_number")),
    }

    honduras_transfer = _copy_transfer_if_empty(
        _copy_transfer_if_empty(
            _transfer_fields(hn, hn_transfer, defaults["HN"]["transfer"]["enabled"]),
            prior_hn_transfer,
        ),
        cl_transfer_now if _text(cl_transfer_now.get("account_number")) else prior_cl_transfer,
    )

    return {
        "CL": {
            "webpay": {
                "enabled": _enabled(cl, "webpay", defaults["CL"]["webpay"]["enabled"]),
                "environment": _environment(webpay.get("environment")),
            },
            "transfer": {
                "enabled": _enabled(cl, "transfer", defaults["CL"]["transfer"]["enabled"]),
                "environment": _environment(transfer.get("environment")),
                "bank": _text(transfer.get("bank")),
                "account_holder": _text(transfer.get("account_holder")),
                "account_number": _text(transfer.get("account_number")),
                "account_type": _text(transfer.get("account_type")),
                "identity_number": _text(transfer.get("identity_number")),
            },
        },
        "VE": {
            "pago_movil": {
                "enabled": _enabled(ve, "pago_movil", False),
                "environment": _environment(pago.get("environment")),
                "bank": _text(pago.get("bank")),
                "rif": _text(pago.get("rif")),
                "phone": _text(pago.get("phone")),
                "mode": "automatic" if _text(pago.get("mode")).lower() == "automatic" else "manual",
            },
            "zelle": {
                "enabled": _enabled(ve, "zelle", False),
                "environment": _environment(zelle.get("environment")),
                "holder_name": _text(zelle.get("holder_name")),
                "email": _text(zelle.get("email")),
                "phone": _text(zelle.get("phone")),
            },
            "binance": {
                "enabled": _enabled(ve, "binance", False),
                "environment": _environment(binance.get("environment")),
                "merchant_id": _text(binance.get("merchant_id")),
                "api_key": _keep_secret(binance, prior_binance, "api_key"),
                "api_secret": _keep_secret(binance, prior_binance, "api_secret"),
                "currency": _text(binance.get("currency") or "USDT").upper() or "USDT",
            },
        },
        "CO": {
            "payu": {
                "enabled": _enabled(co, "payu", False),
                "environment": _environment(payu.get("environment")),
                "merchant_id": _text(payu.get("merchant_id")),
                "account_id": _text(payu.get("account_id")),
                "api_key": _keep_secret(payu, prior_payu, "api_key"),
            },
            "wompi": {
                "enabled": _enabled(co, "wompi", False),
                "environment": _environment(wompi.get("environment")),
                "public_key": _text(wompi.get("public_key")),
                "private_key": _keep_secret(wompi, prior_wompi, "private_key"),
                "integrity": _keep_secret(wompi, prior_wompi, "integrity"),
            },
            "transfer": {
                "enabled": _enabled(co, "transfer", True),
                "environment": _environment(co_transfer.get("environment")),
                "bank": _text(co_transfer.get("bank")),
                "account_holder": _text(co_transfer.get("account_holder")),
                "account_number": _text(co_transfer.get("account_number")),
                "account_type": _text(co_transfer.get("account_type")),
                "identity_number": _text(co_transfer.get("identity_number")),
            },
        },
        "HN": {
            "transfer": honduras_transfer,
        },
    }


def public_payment_methods(methods: dict) -> dict:
    """Quita secretos antes de enviar la config a la tienda pública."""
    safe = merge_payment_methods(methods)
    binance = safe["VE"]["binance"]
    binance["api_key_configured"] = bool(binance.pop("api_key", ""))
    binance["api_secret_configured"] = bool(binance.pop("api_secret", ""))
    payu = safe["CO"]["payu"]
    payu["api_key_configured"] = bool(payu.pop("api_key", ""))
    wompi = safe["CO"]["wompi"]
    wompi["private_key_configured"] = bool(wompi.pop("private_key", ""))
    wompi["integrity_configured"] = bool(wompi.pop("integrity", ""))
    return safe


def admin_payment_methods(methods: dict) -> dict:
    safe = public_payment_methods(methods)
    return safe
