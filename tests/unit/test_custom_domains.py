from app.utils.custom_domains import (
    dns_points_to_target,
    hostname_aliases,
    is_apex_hostname,
    is_valid_custom_hostname,
    normalize_hostname,
)


def test_normalize_hostname_strips_url_parts():
    assert normalize_hostname("https://WWW.MiTienda.com/checkout") == "www.mitienda.com"


def test_rejects_platform_and_invalid_hosts():
    assert is_valid_custom_hostname("acme.binfrix.io") is False
    assert is_valid_custom_hostname("localhost") is False
    assert is_valid_custom_hostname("www.mitienda.com") is True


def test_apex_hostname_detection():
    assert is_apex_hostname("mitienda.com") is True
    assert is_apex_hostname("www.mitienda.com") is False


def test_hostname_aliases_pair_apex_and_www():
    assert hostname_aliases("comfyhonduras.com") == ["comfyhonduras.com", "www.comfyhonduras.com"]
    assert hostname_aliases("www.comfyhonduras.com") == ["www.comfyhonduras.com", "comfyhonduras.com"]
    assert hostname_aliases("shop.mitienda.com") == ["shop.mitienda.com"]


def test_dns_match_accepts_cname_or_shared_a_records():
    assert dns_points_to_target(
        hostname="www.mitienda.com",
        cname_target="stores.binfrix.io",
        cname_chain=["stores.binfrix.io"],
        host_ips=set(),
        target_ips=set(),
    )
    assert dns_points_to_target(
        hostname="mitienda.com",
        cname_target="stores.binfrix.io",
        cname_chain=[],
        host_ips={"203.0.113.10"},
        target_ips={"203.0.113.10"},
    )
    assert (
        dns_points_to_target(
            hostname="www.mitienda.com",
            cname_target="stores.binfrix.io",
            cname_chain=["other.example"],
            host_ips={"198.51.100.2"},
            target_ips={"203.0.113.10"},
        )
        is False
    )
