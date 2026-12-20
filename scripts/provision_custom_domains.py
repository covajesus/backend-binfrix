"""Provision HTTPS for registered merchant custom domains on Apache.

Run periodically on the Binfrix server. Each registered hostname, including its
www or apex alias, receives a certificate from Certbot and an Apache virtual host
that serves the Firebase storefront. Existing Apache sites are left unchanged.
"""

from __future__ import annotations

import argparse
import fcntl
import subprocess
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import get_settings  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.services.store_custom_domain_service import StoreCustomDomainService  # noqa: E402

ACME_ROOT = Path("/var/www/binfrix-acme")
SITES_AVAILABLE = Path("/etc/apache2/sites-available")
SITES_ENABLED = Path("/etc/apache2/sites-enabled")
SITE_PREFIX = "zz-binfrix-custom-"
LOCK_PATH = Path("/run/binfrix-custom-domains.lock")
CERT_EMAIL = "hola@binfrix.io"


def run(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, check=False, text=True, capture_output=True)


def site_name(hostname: str) -> str:
    return f"{SITE_PREFIX}{hostname}.conf"


def http_vhost(hostname: str) -> str:
    return f"""<VirtualHost *:80>
    ServerName {hostname}

    Alias /.well-known/acme-challenge/ {ACME_ROOT}/.well-known/acme-challenge/

    <Directory {ACME_ROOT}/.well-known/acme-challenge/>
        Options -Indexes
        Require all granted
    </Directory>

    RewriteEngine On
    RewriteCond %{{REQUEST_URI}} !^/\\.well-known/acme-challenge/
    RewriteRule ^ https://%{{HTTP_HOST}}%{{REQUEST_URI}} [R=301,L]
</VirtualHost>
"""


def https_vhost(hostname: str, origin: str) -> str:
    origin_host = origin.removeprefix("https://").removeprefix("http://").rstrip("/")
    cert_dir = Path("/etc/letsencrypt/live") / hostname
    return f"""
<IfModule mod_ssl.c>
<VirtualHost *:443>
    ServerName {hostname}

    SSLEngine on
    SSLCertificateFile {cert_dir}/fullchain.pem
    SSLCertificateKeyFile {cert_dir}/privkey.pem

    SSLProxyEngine On
    ProxyPreserveHost Off
    RequestHeader set Host "{origin_host}"
    RequestHeader set X-Forwarded-Host "{hostname}"
    RequestHeader set X-Forwarded-Proto "https"

    ProxyPass / {origin.rstrip('/')}/
    ProxyPassReverse / {origin.rstrip('/')}/
</VirtualHost>
</IfModule>
"""


def write_if_changed(path: Path, content: str) -> bool:
    if path.exists() and path.read_text(encoding="utf-8") == content:
        return False
    path.write_text(content, encoding="utf-8", newline="\n")
    return True


def enable_site(name: str) -> bool:
    link = SITES_ENABLED / name
    target = SITES_AVAILABLE / name
    if link.is_symlink() and link.resolve() == target.resolve():
        return False
    if link.exists() or link.is_symlink():
        link.unlink()
    link.symlink_to(target)
    return True


def disable_site(name: str) -> bool:
    changed = False
    link = SITES_ENABLED / name
    available = SITES_AVAILABLE / name
    if link.exists() or link.is_symlink():
        link.unlink()
        changed = True
    if available.exists():
        available.unlink()
        changed = True
    return changed


def certificate_exists(hostname: str) -> bool:
    cert_dir = Path("/etc/letsencrypt/live") / hostname
    return (cert_dir / "fullchain.pem").is_file() and (cert_dir / "privkey.pem").is_file()


def issue_certificate(hostname: str) -> bool:
    if certificate_exists(hostname):
        return True
    result = run(
        [
            "certbot",
            "certonly",
            "--webroot",
            "-w",
            str(ACME_ROOT),
            "-d",
            hostname,
            "--non-interactive",
            "--agree-tos",
            "--email",
            CERT_EMAIL,
            "--keep-until-expiring",
        ]
    )
    if result.returncode != 0:
        print(f"Certificate request failed for {hostname}: {result.stderr.strip() or result.stdout.strip()}")
        return False
    return certificate_exists(hostname)


def apache_config_ok() -> bool:
    result = run(["apache2ctl", "configtest"])
    output = f"{result.stdout}\n{result.stderr}"
    if result.returncode != 0 or "Syntax OK" not in output:
        print(output.strip())
        return False
    return True


def reload_apache() -> bool:
    result = run(["systemctl", "reload", "apache2"])
    if result.returncode != 0:
        print(result.stderr.strip() or result.stdout.strip())
        return False
    return True


def load_domains() -> list[dict]:
    db = SessionLocal()
    try:
        return StoreCustomDomainService(db).list_for_provisioning()
    finally:
        db.close()


def snapshot_generated_sites() -> dict[Path, tuple[str | None, str | None]]:
    """Remember generated site contents and enabled links before changing them."""
    snapshot: dict[Path, tuple[str | None, str | None]] = {}
    paths = set(SITES_AVAILABLE.glob(f"{SITE_PREFIX}*.conf"))
    paths.update(SITES_ENABLED.glob(f"{SITE_PREFIX}*.conf"))
    for path in paths:
        content = None
        link_target = None
        if path.is_symlink():
            link_target = str(path.readlink())
        elif path.is_file():
            content = path.read_text(encoding="utf-8")
        snapshot[path] = (content, link_target)
    return snapshot


def restore_previous_sites(snapshot: dict[Path, tuple[str | None, str | None]]) -> None:
    """Restore generated site files when Apache rejects the new configuration."""
    current = set(SITES_AVAILABLE.glob(f"{SITE_PREFIX}*.conf"))
    current.update(SITES_ENABLED.glob(f"{SITE_PREFIX}*.conf"))
    for path in current - set(snapshot):
        if path.exists() or path.is_symlink():
            path.unlink()
    for path, (content, link_target) in snapshot.items():
        if path.exists() or path.is_symlink():
            path.unlink()
        if link_target is not None:
            path.symlink_to(link_target)
        elif content is not None:
            path.write_text(content, encoding="utf-8", newline="\n")


def apply_apache_changes(snapshot: dict[Path, tuple[str | None, str | None]]) -> bool:
    if apache_config_ok() and reload_apache():
        return True
    restore_previous_sites(snapshot)
    print("Restored the previous custom-domain Apache sites.")
    if apache_config_ok():
        reload_apache()
    return False


def provision(dry_run: bool) -> int:
    settings = get_settings()
    origin = settings.storefront_origin_url
    domains = load_domains()
    registered = {item["hostname"] for item in domains}
    desired = {
        item["hostname"]
        for item in domains
        if item["dns_ready"] and item["owner_verified"]
    }

    if dry_run:
        for hostname in sorted(desired):
            print(f"Would configure {hostname}; certificate present: {certificate_exists(hostname)}")
        for path in SITES_AVAILABLE.glob(f"{SITE_PREFIX}*.conf"):
            hostname = path.name[len(SITE_PREFIX) : -len(".conf")]
            if hostname not in registered:
                print(f"Would remove Apache site for {hostname}")
        return 0

    ACME_ROOT.joinpath(".well-known", "acme-challenge").mkdir(parents=True, exist_ok=True)
    snapshot = snapshot_generated_sites()
    changed = False

    for path in list(SITES_AVAILABLE.glob(f"{SITE_PREFIX}*.conf")):
        hostname = path.name[len(SITE_PREFIX) : -len(".conf")]
        if hostname not in registered:
            changed = disable_site(path.name) or changed

    for hostname in sorted(desired):
        name = site_name(hostname)
        available = SITES_AVAILABLE / name
        content = http_vhost(hostname)
        has_certificate = certificate_exists(hostname)

        if not has_certificate:
            http_changed = write_if_changed(available, content)
            http_changed = enable_site(name) or http_changed
            if http_changed and not apply_apache_changes(snapshot):
                return 1
            if not issue_certificate(hostname):
                continue
            has_certificate = True

        if has_certificate:
            content += https_vhost(hostname, origin)
        changed = write_if_changed(available, content) or changed
        changed = enable_site(name) or changed
        print(f"Configured {hostname}")

    if not changed:
        return 0
    if not apply_apache_changes(snapshot):
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Provision custom-domain HTTPS on Apache.")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOCK_PATH.open("w", encoding="utf-8") as lock_file:
        try:
            fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("Another provisioning run is active.")
            return 0
        return provision(args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
