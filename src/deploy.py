#!/usr/bin/env python3
"""
Automated Cloudflare Worker Deployer for Zero-Knowledge Digital Card.
Reads CLOUDFLARE_API_TOKEN from .env (or environment) and hosting/zone settings
from config/card.json, uploads dist/worker.js as an ES Module Worker, and binds
the configured Worker Routes automatically.
"""

import json
import os
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT / ".env"
CONFIG_PATH = ROOT / "config" / "card.json"
WORKER_PATH = ROOT / "dist" / "worker.js"


def load_env_var(key: str) -> str:
    val = os.environ.get(key, "").strip()
    if not val and ENV_PATH.exists():
        for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == key:
                val = v.strip().strip('"').strip("'")
                break
    return val


def cf_request(token: str, method: str, path: str, body: bytes | None = None, content_type: str | None = None) -> dict:
    url = f"https://api.cloudflare.com/client/v4{path}"
    headers = {
        "Authorization": f"Bearer {token}",
        "User-Agent": "digital-card-deployer/1.0",
    }
    if content_type:
        headers["Content-Type"] = content_type
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Cloudflare API {method} {path} failed ({e.code}): {err_body}") from None


def upload_worker(token: str, account_id: str, worker_name: str, script_text: str) -> dict:
    boundary = f"----cfboundary{uuid.uuid4().hex}"
    metadata = json.dumps({
        "main_module": "worker.js",
        "compatibility_date": "2025-01-01",
    })
    parts = [
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="metadata"\r\n'
        f"Content-Type: application/json\r\n\r\n"
        f"{metadata}\r\n",
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="worker.js"; filename="worker.js"\r\n'
        f"Content-Type: application/javascript+module\r\n\r\n"
        f"{script_text}\r\n",
        f"--{boundary}--\r\n",
    ]
    payload = "".join(parts).encode("utf-8")
    return cf_request(
        token,
        "PUT",
        f"/accounts/{account_id}/workers/scripts/{worker_name}",
        body=payload,
        content_type=f"multipart/form-data; boundary={boundary}",
    )


def ensure_routes(token: str, zone_id: str, worker_name: str, routes: list[str]) -> None:
    existing = cf_request(token, "GET", f"/zones/{zone_id}/workers/routes").get("result", [])
    by_pattern = {r["pattern"]: r for r in existing}

    for pattern in routes:
        if pattern in by_pattern:
            route = by_pattern[pattern]
            if route.get("script") == worker_name:
                print(f"  Route OK (already bound): {pattern} -> {worker_name}")
            else:
                body = json.dumps({"pattern": pattern, "script": worker_name}).encode("utf-8")
                cf_request(token, "PUT", f"/zones/{zone_id}/workers/routes/{route['id']}", body=body, content_type="application/json")
                print(f"  Route updated           : {pattern} -> {worker_name}")
        else:
            body = json.dumps({"pattern": pattern, "script": worker_name}).encode("utf-8")
            cf_request(token, "POST", f"/zones/{zone_id}/workers/routes", body=body, content_type="application/json")
            print(f"  Route created           : {pattern} -> {worker_name}")


def main() -> None:
    if not CONFIG_PATH.exists():
        raise FileNotFoundError(f"Missing {CONFIG_PATH}. Copy config/card.example.json to config/card.json first.")
    if not WORKER_PATH.exists():
        raise FileNotFoundError(f"Missing {WORKER_PATH}. Run python src/build.py first.")

    token = load_env_var("CLOUDFLARE_API_TOKEN")
    if not token:
        raise RuntimeError(f"CLOUDFLARE_API_TOKEN not found in environment or {ENV_PATH}")

    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    hosting = cfg["hosting"]
    parsed = urllib.parse.urlparse(hosting["base_url"])
    host = parsed.netloc
    zone_name = hosting.get("cloudflare_zone") or ".".join(host.split(".")[-2:])
    worker_name = hosting.get("cloudflare_worker", "digital-card")
    card_prefix = "/" + hosting.get("card_path", "/c/").strip("/")
    assets_prefix = "/" + hosting.get("assets_path", "/hotlink-ok/").strip("/") + "/"
    routes = [f"{host}{card_prefix}*", f"{host}{assets_prefix}*"]

    # 1. Discover zone ID and account ID from Cloudflare zone metadata
    zones = cf_request(token, "GET", f"/zones?name={urllib.parse.quote(zone_name)}").get("result", [])
    if not zones:
        raise RuntimeError(f"Zone '{zone_name}' not found for this API token.")
    zone = zones[0]
    zone_id = zone["id"]
    account_id = zone.get("account", {}).get("id") or load_env_var("CLOUDFLARE_ACCOUNT_ID")
    if not account_id:
        raise RuntimeError("Could not determine Cloudflare Account ID; set CLOUDFLARE_ACCOUNT_ID in .env.")

    print(f"Cloudflare Zone   : {zone_name} ({zone_id})")
    print(f"Cloudflare Account: {account_id}")

    # 2. Upload Worker script
    script_text = WORKER_PATH.read_text(encoding="utf-8")
    upload_worker(token, account_id, worker_name, script_text)
    print(f"Worker uploaded   : {worker_name} ({len(script_text.encode('utf-8')) / 1024:.1f} KB)")

    # 3. Bind Worker Routes
    ensure_routes(token, zone_id, worker_name, routes)
    print("Deploy complete!")


if __name__ == "__main__":
    main()
