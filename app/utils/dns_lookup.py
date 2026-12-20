"""DNS-over-HTTPS lookups used to verify custom storefront hostnames."""

from __future__ import annotations

import httpx

DOH_URL = "https://cloudflare-dns.com/dns-query"
CNAME_TYPE = 5
A_TYPE = 1
AAAA_TYPE = 28


def _query(name: str, record_type: str) -> list[dict]:
    response = httpx.get(
        DOH_URL,
        params={"name": name, "type": record_type},
        headers={"accept": "application/dns-json"},
        timeout=8.0,
    )
    response.raise_for_status()
    payload = response.json()
    answers = payload.get("Answer") or []
    return answers if isinstance(answers, list) else []


def lookup_cname_chain(hostname: str) -> list[str]:
    """Follow CNAME records up to 8 hops."""
    chain: list[str] = []
    current = hostname.strip(".").lower()
    seen = {current}
    for _ in range(8):
        answers = _query(current, "CNAME")
        nxt = ""
        for row in answers:
            if int(row.get("type") or 0) == CNAME_TYPE:
                nxt = str(row.get("data") or "").strip(".").lower()
                break
        if not nxt or nxt in seen:
            break
        chain.append(nxt)
        seen.add(nxt)
        current = nxt
    return chain


def lookup_ips(hostname: str) -> set[str]:
    ips: set[str] = set()
    for record_type, expected in (("A", A_TYPE), ("AAAA", AAAA_TYPE)):
        try:
            answers = _query(hostname, record_type)
        except httpx.HTTPError:
            continue
        for row in answers:
            if int(row.get("type") or 0) == expected:
                value = str(row.get("data") or "").strip()
                if value:
                    ips.add(value)
    return ips


def lookup_txt(hostname: str) -> list[str]:
    values: list[str] = []
    try:
        answers = _query(hostname, "TXT")
    except httpx.HTTPError:
        return values
    for row in answers:
        raw = str(row.get("data") or "").strip().strip('"')
        if raw:
            values.append(raw)
    return values
