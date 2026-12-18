#!/usr/bin/env python3
"""
Zero-Knowledge Digital Card Generator (Option 4A: AES-256-GCM #fragment)
Reads config/card.json, encrypts profile + photos + QR + PGP key locally,
and builds:
  - dist/c/index.html                         (zero-plaintext encrypted card)
  - dist/a/<hash>.jpg + <hash>.png            (self-hosted email signature assets)
  - dist/_headers                             (Cloudflare Pages noindex & security headers)
  - dist/local-artifacts/apple-wallet-qr.png  (high-res QR for Apple Wallet / Photos)
  - dist/local-artifacts/email-signature.html (ready-to-paste 2-column HTML signature)
  - dist/local-artifacts/email-signature-preview.html (local light/dark preview)
"""

import argparse
import base64
import hashlib
import html
import io
import json
import os
from pathlib import Path

import qrcode
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from PIL import Image, ImageDraw, ImageOps

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:
    pass


ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config" / "card.json"
KEY_PATH = ROOT / "config" / "card.key"
TEMPLATE_PATH = ROOT / "src" / "template.html"
DIST_DIR = ROOT / "dist"


def b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64url_decode(text: str) -> bytes:
    pad = "=" * ((4 - len(text) % 4) % 4)
    return base64.urlsafe_b64decode(text + pad)


def load_or_create_key(rotate: bool = False) -> tuple[bytes, str]:
    if KEY_PATH.exists() and not rotate:
        key_b64 = KEY_PATH.read_text(encoding="utf-8").strip()
        key_bytes = b64url_decode(key_b64)
        if len(key_bytes) != 32:
            raise ValueError(f"Expected 32-byte key in {KEY_PATH}, got {len(key_bytes)} bytes")
        return key_bytes, key_b64

    key_bytes = os.urandom(32)
    key_b64 = b64url_encode(key_bytes)
    KEY_PATH.parent.mkdir(parents=True, exist_ok=True)
    KEY_PATH.write_text(key_b64 + "\n", encoding="utf-8")
    return key_bytes, key_b64


def square_crop(im: Image.Image, crop_y: float = 0.3, zoom: float = 1.0) -> Image.Image:
    im = ImageOps.exif_transpose(im).convert("RGB")
    w, h = im.size
    zoom = max(1.0, float(zoom))
    side = int(round(min(w, h) / zoom))
    left = (w - side) // 2
    max_top = h - side
    top = int(max(0, min(max_top, round(max_top * crop_y))))
    return im.crop((left, top, left + side, top + side))


def image_to_bytes(im: Image.Image, fmt: str, quality: int) -> bytes:
    buf = io.BytesIO()
    im.save(buf, format=fmt, quality=quality, optimize=True)
    return buf.getvalue()


def make_linkedin_icon_png(size: int = 36) -> bytes:
    """Draws a crisp, self-hosted LinkedIn rounded-square PNG icon (zero external CDN)."""
    scale = 4
    s = size * scale
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    # Rounded square in refined slate-indigo
    radius = int(s * 0.22)
    draw.rounded_rectangle([0, 0, s - 1, s - 1], radius=radius, fill=(28, 25, 48, 255))
    # Crisp white "in" glyph
    white = (255, 255, 255, 255)
    # Dot of 'i'
    r_dot = int(s * 0.068)
    cx_i = int(s * 0.29)
    cy_dot = int(s * 0.29)
    draw.ellipse([cx_i - r_dot, cy_dot - r_dot, cx_i + r_dot, cy_dot + r_dot], fill=white)
    # Stem of 'i'
    w_stem = int(s * 0.115)
    draw.rectangle([cx_i - w_stem // 2, int(s * 0.43), cx_i + w_stem // 2, int(s * 0.77)], fill=white)
    # Left stem of 'n'
    x_n1 = int(s * 0.45)
    draw.rectangle([x_n1, int(s * 0.43), x_n1 + w_stem, int(s * 0.77)], fill=white)
    # Arch + right leg of 'n'
    x_n2 = int(s * 0.68)
    draw.pieslice([x_n1 + int(w_stem * 0.35), int(s * 0.42), x_n2 + w_stem, int(s * 0.72)], 180, 360, fill=white)
    draw.rectangle([x_n2, int(s * 0.56), x_n2 + w_stem, int(s * 0.77)], fill=white)
    # Hollow arch interior
    draw.pieslice([x_n1 + w_stem, int(s * 0.53), x_n2, int(s * 0.72)], 180, 360, fill=(28, 25, 48, 255))
    draw.rectangle([x_n1 + w_stem, int(s * 0.59), x_n2, int(s * 0.77)], fill=(28, 25, 48, 255))

    im = im.resize((size, size), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def make_qr_svg(url: str) -> str:
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=1,
        border=2,
    )
    qr.add_data(url)
    qr.make(fit=True)
    matrix = qr.get_matrix()
    size = len(matrix)
    paths = []
    for y, row in enumerate(matrix):
        for x, cell in enumerate(row):
            if cell:
                paths.append(f"M{x},{y}h1v1h-1z")
    d = "".join(paths)
    return (
        f'<svg viewBox="0 0 {size} {size}" shape-rendering="crispEdges" '
        f'xmlns="http://www.w3.org/2000/svg">'
        f'<rect width="{size}" height="{size}" fill="#ffffff"/>'
        f'<path fill="#0b0c10" d="{d}"/></svg>'
    )


def make_qr_png(url: str, out_path: Path) -> None:
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=24,
        border=4,
    )
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0b0c10", back_color="#ffffff").convert("RGB")
    img = img.resize((1000, 1000), Image.Resampling.NEAREST)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG", optimize=True)


def build_email_signature_html(
    profile: dict,
    card_url: str,
    avatar_url: str,
    linkedin_icon_url: str,
    include_phone: bool,
) -> str:
    esc = html.escape
    name = esc(profile["full_name"])
    certs = esc(", ".join(profile.get("credentials", [])))
    role = esc(profile["title"])
    email = esc(profile["email"])
    website = esc(profile["website"])
    website_label = esc(profile.get("website_label", profile["website"]))
    linkedin = esc(profile.get("linkedin", ""))
    phone = esc(profile.get("phone", ""))
    phone_href = esc(profile.get("phone", "").replace(" ", ""))

    contact_parts = []
    if include_phone and phone:
        contact_parts.append(
            f'<a href="tel:{phone_href}" style="color:#475569;text-decoration:none;">{phone}</a>'
        )
    contact_parts.append(
        f'<a href="mailto:{email}" style="color:#475569;text-decoration:none;">{email}</a>'
    )
    contact_line_1 = " &nbsp;&middot;&nbsp; ".join(contact_parts)

    linkedin_cell = ""
    if linkedin:
        linkedin_cell = (
            f'<td style="vertical-align:middle;">'
            f'<a href="{linkedin}" target="_blank" rel="noopener noreferrer" style="text-decoration:none;display:inline-block;">'
            f'<img src="{esc(linkedin_icon_url)}" alt="LinkedIn" width="24" height="24" border="0" '
            f'style="display:block;width:24px;height:24px;border:none;border-radius:5px;" />'
            f'</a></td>'
        )

    return f"""<table border="0" cellpadding="0" cellspacing="0" role="presentation" style="border-collapse:collapse;mso-table-lspace:0pt;mso-table-rspace:0pt;font-family:Arial, Helvetica, sans-serif;max-width:540px;width:100%;">
  <tbody>
    <tr>
      <td style="padding:0 20px 0 0;vertical-align:top;width:84px;" width="84">
        <a href="{esc(card_url)}" target="_blank" rel="noopener noreferrer" style="display:block;text-decoration:none;">
          <img src="{esc(avatar_url)}" alt="{name}" width="76" height="76" border="0" style="display:block;width:76px;height:76px;border-radius:50%;object-fit:cover;border:2px solid #cbd5e1;" />
        </a>
      </td>
      <td style="border-left:2px solid #cbd5e1;padding:2px 0 2px 20px;vertical-align:top;">
        <div style="font-size:16px;font-weight:700;line-height:20px;color:#111827;">{name}</div>
        <div style="font-size:10px;font-weight:600;line-height:15px;color:#64748b;margin-top:2px;">{certs}</div>
        <div style="font-size:12px;font-weight:700;line-height:16px;color:#334155;margin-top:6px;margin-bottom:8px;">{role}</div>
        <div style="font-size:12px;line-height:18px;color:#475569;">
          {contact_line_1}<br />
          <a href="{website}" target="_blank" rel="noopener noreferrer" style="color:#475569;text-decoration:none;">{website_label}</a>
        </div>
        <table border="0" cellpadding="0" cellspacing="0" role="presentation" style="margin-top:10px;border-collapse:collapse;">
          <tbody>
            <tr>
              <td style="padding-right:10px;vertical-align:middle;">
                <a href="{esc(card_url)}" target="_blank" rel="noopener noreferrer" style="display:inline-block;background-color:#1c1930;color:#ffffff;font-size:11px;font-weight:700;text-decoration:none;padding:6px 12px;border-radius:6px;letter-spacing:0.01em;">Save Contact &#8599;</a>
              </td>
              {linkedin_cell}
            </tr>
          </tbody>
        </table>
      </td>
    </tr>
  </tbody>
</table>"""


def build_signature_preview_page(raw_sig_html: str, local_sig_html: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Email Signature Preview</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #eef0f5; color: #111318; margin: 0; padding: 32px 16px; display: flex; flex-direction: column; align-items: center; gap: 20px; }}
    .box {{ width: 100%; max-width: 640px; background: #fff; border: 1px solid rgba(15,23,42,.1); border-radius: 18px; padding: 20px; box-shadow: 0 12px 30px rgba(15,23,42,.08); }}
    .head {{ display: flex; align-items: center; justify-content: space-between; margin-bottom: 14px; gap: 10px; flex-wrap: wrap; }}
    .btn {{ border: 1px solid rgba(15,23,42,.15); background: #fff; color: #111318; padding: 7px 12px; border-radius: 999px; font-size: 12px; font-weight: 600; cursor: pointer; }}
    .btn.active {{ background: #111318; color: #fff; border-color: #111318; }}
    .canvas {{ border-radius: 12px; padding: 22px; border: 1px solid rgba(128,128,128,.2); }}
    .canvas.light {{ background: #ffffff; }}
    .canvas.dark {{ background: #1c1e24; }}
    .canvas.dark div, .canvas.dark a {{ color: #cbd5e1 !important; }}
    .canvas.dark a[style*="background-color"] {{ background-color: #e2e8f0 !important; color: #0f172a !important; }}
    textarea {{ width: 100%; height: 150px; font-family: ui-monospace, monospace; font-size: 11px; border: 1px solid rgba(15,23,42,.15); border-radius: 10px; padding: 10px; margin-top: 12px; }}
  </style>
</head>
<body>
  <div class="box">
    <div class="head">
      <strong>Two-Column Email Signature (Local Preview)</strong>
      <div>
        <button class="btn active" id="bLight" type="button">Mail Light</button>
        <button class="btn" id="bDark" type="button">Mail Dark</button>
        <button class="btn" id="bCopy" type="button">Copy Production HTML</button>
      </div>
    </div>
    <div class="canvas light" id="cv">{local_sig_html}</div>
    <textarea id="rawHtml" readonly>{html.escape(raw_sig_html)}</textarea>
  </div>
  <script>
    const cv = document.getElementById('cv');
    const bLight = document.getElementById('bLight');
    const bDark = document.getElementById('bDark');
    bLight.onclick = () => {{ cv.className = 'canvas light'; bLight.classList.add('active'); bDark.classList.remove('active'); }};
    bDark.onclick = () => {{ cv.className = 'canvas dark'; bDark.classList.add('active'); bLight.classList.remove('active'); }};
    document.getElementById('bCopy').onclick = async () => {{
      await navigator.clipboard.writeText(document.getElementById('rawHtml').value);
      document.getElementById('bCopy').textContent = 'Copied!';
      setTimeout(() => document.getElementById('bCopy').textContent = 'Copy Production HTML', 1800);
    }};
  </script>
</body>
</html>"""


def build_worker_js(
    card_path: str,
    assets_path: str,
    card_html: str,
    extra_assets: list[tuple[str, str, bytes]],
) -> str:
    """Bundles the encrypted card HTML and static assets into a single Cloudflare Worker."""
    card_html_json = json.dumps(card_html)
    asset_entries = []
    for fname, mime, raw in extra_assets:
        b64 = base64.b64encode(raw).decode("ascii")
        asset_entries.append(f'  "{fname}": {{\n    type: "{mime}",\n    b64: "{b64}",\n  }},')
    assets_js = "\n".join(asset_entries)
    card_prefix = card_path.rstrip("/")
    assets_prefix = assets_path.rstrip("/") + "/"

    return f"""/**
 * Cloudflare Worker: Zero-Knowledge Digital Card + Static Assets
 * Routes:
 *   - <host>{card_prefix}*
 *   - <host>{assets_prefix}*
 *
 * Zero plaintext personal data exists in this script.
 */

const CARD_HTML = {card_html_json};

const ASSETS = {{
{assets_js}
}};

const SECURITY_HEADERS = {{
  "X-Robots-Tag": "noindex, nofollow, noarchive, nosnippet",
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "no-referrer",
}};

function b64ToBytes(b64) {{
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}}

export default {{
  async fetch(request) {{
    if (request.method !== "GET" && request.method !== "HEAD") {{
      return new Response("Method Not Allowed", {{ status: 405, headers: SECURITY_HEADERS }});
    }}

    const url = new URL(request.url);
    const path = url.pathname;

    // Redirect /c -> /c/ so relative paths & canonical URL stay consistent
    if (path === "{card_prefix}") {{
      return Response.redirect(url.origin + "{card_prefix}/" + url.search, 301);
    }}

    if (path === "{card_prefix}/" || path === "{card_prefix}/index.html") {{
      return new Response(request.method === "HEAD" ? null : CARD_HTML, {{
        status: 200,
        headers: {{
          ...SECURITY_HEADERS,
          "Content-Type": "text/html; charset=utf-8",
          "Cache-Control": "public, max-age=300",
        }},
      }});
    }}

    if (path.startsWith("{assets_prefix}")) {{
      const name = path.slice("{assets_prefix}".length);
      const asset = ASSETS[name];
      if (asset) {{
        return new Response(request.method === "HEAD" ? null : b64ToBytes(asset.b64), {{
          status: 200,
          headers: {{
            ...SECURITY_HEADERS,
            "Content-Type": asset.type,
            "Cache-Control": "public, max-age=604800",
          }},
        }});
      }}
    }}

    return new Response("Not Found", {{
      status: 404,
      headers: {{
        ...SECURITY_HEADERS,
        "Content-Type": "text/plain; charset=utf-8",
      }},
    }});
  }},
}};
"""


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Zero-Knowledge Digital Card")
    parser.add_argument("--rotate-key", action="store_true", help="Generate a new AES-256 key (revokes old links)")
    args = parser.parse_args()

    if not CONFIG_PATH.exists():
        raise FileNotFoundError(f"Missing {CONFIG_PATH}. Copy config/card.example.json to config/card.json first.")

    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    key_bytes, key_b64 = load_or_create_key(rotate=args.rotate_key)

    base_url = cfg["hosting"]["base_url"].rstrip("/")
    card_path = "/" + cfg["hosting"].get("card_path", "/c/").strip("/") + "/"
    assets_path = "/" + cfg["hosting"].get("assets_path", "/a/").strip("/") + "/"
    live_card_url = f"{base_url}{card_path}#{key_b64}"

    # 1. Process photos
    packed_photos = []
    vcf_photo_b64 = ""
    sig_avatar_bytes = b""

    for idx, p_cfg in enumerate(cfg.get("photos", [])):
        p_path = ROOT / p_cfg["path"]
        if not p_path.exists():
            raise FileNotFoundError(f"Photo not found: {p_path}")
        with Image.open(p_path) as im:
            sq = square_crop(
                im,
                crop_y=float(p_cfg.get("crop_y", 0.3)),
                zoom=float(p_cfg.get("zoom", 1.0)),
            )
            # Card avatar (360x360 WebP inside encrypted blob)
            card_webp = image_to_bytes(sq.resize((360, 360), Image.Resampling.LANCZOS), "WEBP", quality=84)
            packed_photos.append({
                "label": p_cfg.get("label", f"Photo {idx + 1}"),
                "data_uri": "data:image/webp;base64," + base64.b64encode(card_webp).decode("ascii"),
            })
            if idx == 0:
                # Tiny JPEG for vCard PHOTO field
                vcf_jpg = image_to_bytes(sq.resize((180, 180), Image.Resampling.LANCZOS), "JPEG", quality=78)
                vcf_photo_b64 = base64.b64encode(vcf_jpg).decode("ascii")
                # Self-hosted avatar for email signature
                sig_avatar_bytes = image_to_bytes(sq.resize((160, 160), Image.Resampling.LANCZOS), "JPEG", quality=85)

    # 2. Load optional PGP public key
    pgp_cfg = cfg.get("pgp", {})
    pgp_payload = {"enabled": False}
    if pgp_cfg.get("enabled"):
        asc_path = ROOT / pgp_cfg["public_key_file"]
        if not asc_path.exists():
            raise FileNotFoundError(f"PGP public key not found: {asc_path}")
        pgp_payload = {
            "enabled": True,
            "fingerprint": pgp_cfg["fingerprint"],
            "download_filename": pgp_cfg.get("download_filename", "public.asc"),
            "public_key_armored": asc_path.read_text(encoding="utf-8").strip() + "\n",
        }

    # 3. Build encrypted payload
    qr_svg = make_qr_svg(live_card_url)
    payload = {
        "profile": cfg["profile"],
        "photos": packed_photos,
        "vcf_photo_b64": vcf_photo_b64,
        "qr_svg": qr_svg,
        "pgp": pgp_payload,
    }
    plaintext = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")

    iv = os.urandom(12)
    ciphertext = AESGCM(key_bytes).encrypt(iv, plaintext, None)
    bundle_json = json.dumps({
        "iv": b64url_encode(iv),
        "ct": b64url_encode(ciphertext),
    }, separators=(",", ":"))

    # 4. Write dist/c/index.html
    card_out = DIST_DIR / card_path.strip("/") / "index.html"
    card_out.parent.mkdir(parents=True, exist_ok=True)
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    if "__ENCRYPTED_BUNDLE__" not in template:
        raise RuntimeError("Template missing __ENCRYPTED_BUNDLE__ placeholder")
    rendered_html = (
        template.replace("__ENCRYPTED_BUNDLE__", bundle_json)
        .replace("__FAVICON_URL__", f"{assets_path}card-favicon.png")
        .replace("__APPLE_ICON_URL__", f"{assets_path}card-apple-touch-icon.png")
    )
    card_out.write_text(rendered_html, encoding="utf-8")

    # 5. Write self-hosted email signature & icon assets to dist/<assets_path>/
    assets_out_dir = DIST_DIR / assets_path.strip("/")
    assets_out_dir.mkdir(parents=True, exist_ok=True)
    avatar_hash = hashlib.sha256(sig_avatar_bytes).hexdigest()[:10]
    avatar_filename = f"p-{avatar_hash}.jpg"
    (assets_out_dir / avatar_filename).write_bytes(sig_avatar_bytes)

    li_png = make_linkedin_icon_png(36)
    li_hash = hashlib.sha256(li_png).hexdigest()[:10]
    li_filename = f"li-{li_hash}.png"
    (assets_out_dir / li_filename).write_bytes(li_png)

    extra_assets = [
        (avatar_filename, "image/jpeg", sig_avatar_bytes),
        (li_filename, "image/png", li_png),
    ]
    for icon_name in ("card-favicon.png", "card-apple-touch-icon.png"):
        icon_src = ROOT / "config" / icon_name
        if not icon_src.exists():
            icon_src = ROOT / "src" / icon_name
        if icon_src.exists():
            icon_bytes = icon_src.read_bytes()
            (assets_out_dir / icon_name).write_bytes(icon_bytes)
            extra_assets.append((icon_name, "image/png", icon_bytes))

    # 6. Write Cloudflare Pages _headers
    headers_content = f"""{card_path}*
  X-Robots-Tag: noindex, nofollow, noarchive, nosnippet
  X-Content-Type-Options: nosniff
  Referrer-Policy: no-referrer

{assets_path}*
  X-Robots-Tag: noindex, nofollow, noarchive, nosnippet
  X-Content-Type-Options: nosniff
  Cache-Control: public, max-age=604800
"""
    (DIST_DIR / "_headers").write_text(headers_content, encoding="utf-8")

    # 6b. Write single-file Cloudflare Worker (Option 2: Worker Routes on bio.rahmanr.com/c* & /hotlink-ok/*)
    worker_js = build_worker_js(
        card_path,
        assets_path,
        rendered_html,
        extra_assets,
    )
    worker_out = DIST_DIR / "worker.js"
    worker_out.write_text(worker_js, encoding="utf-8")

    # 7. Write local-only artifacts (NEVER upload local-artifacts/ to Cloudflare!)
    local_dir = DIST_DIR / "local-artifacts"
    local_dir.mkdir(parents=True, exist_ok=True)
    qr_png_path = local_dir / "apple-wallet-qr.png"
    make_qr_png(live_card_url, qr_png_path)

    include_phone = bool(cfg.get("email_signature", {}).get("include_phone", True))
    prod_avatar_url = f"{base_url}{assets_path}{avatar_filename}"
    prod_li_url = f"{base_url}{assets_path}{li_filename}"
    prod_sig_html = build_email_signature_html(
        cfg["profile"], live_card_url, prod_avatar_url, prod_li_url, include_phone
    )
    (local_dir / "email-signature.html").write_text(prod_sig_html, encoding="utf-8")

    local_sig_html = build_email_signature_html(
        cfg["profile"],
        f"http://localhost:8787{card_path}#{key_b64}",
        f"{assets_path}{avatar_filename}",
        f"{assets_path}{li_filename}",
        include_phone,
    )
    (local_dir / "email-signature-preview.html").write_text(
        build_signature_preview_page(prod_sig_html, local_sig_html),
        encoding="utf-8",
    )

    print("Build complete!")
    print(f"  Encrypted card : {card_out} ({card_out.stat().st_size / 1024:.1f} KB)")
    print(f"  Worker bundle  : {worker_out} ({worker_out.stat().st_size / 1024:.1f} KB)")
    print(f"  Plaintext size : {len(plaintext) / 1024:.1f} KB (encrypted with AES-256-GCM)")
    print(f"  Live 4A URL    : {live_card_url}")
    print(f"  Local test URL : http://localhost:8787{card_path}#{key_b64}")
    print(f"  Locked test URL: http://localhost:8787{card_path}")
    print(f"  Sig preview URL: http://localhost:8787/local-artifacts/email-signature-preview.html")
    print(f"  Apple Wallet QR: {qr_png_path}")


if __name__ == "__main__":
    main()
