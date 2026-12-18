# Zero-Knowledge Digital Business Card

A **free, open-source, self-hosted, privacy-hardened** digital business card generator for individuals—giving you a modern digital contact card at \$0 on Cloudflare Workers without relying on third-party SaaS platforms or exposing your personal contact details to search engines, Certificate Transparency (CT) log scrapers, or the Wayback Machine.

Built with **client-side AES-256-GCM encryption** where the decryption key lives exclusively in the URL `#fragment`—so **zero plaintext personal data** ever exists on your hosting provider or server logs.

---

## Why Zero-Knowledge `#fragment` Encryption?

Hosting a normal static business card at `card.yourdomain.com` leaks your personal phone number and email almost immediately:
1. **Certificate Transparency (CT) Logs:** Issuing an SSL cert for a new subdomain permanently publishes that hostname in public CT logs (`crt.sh`), which bots scrape within minutes.
2. **Guessable Paths & Archives:** Wordlist scanners and web archivers index static HTML and `.vcf` files.

### How This Architecture Solves It
* **URL format:** `https://your-existing-domain.com/c/#<256-bit-base64url-key>`
* **Browsers never transmit `#fragment` over HTTP:** The decryption key never hits Cloudflare, server access logs, proxy logs, or `Referer` headers.
* **Zero plaintext on the server:** `index.html` contains only an AES-256-GCM ciphertext blob (`{ iv, ct }`) and vanilla Web Crypto API (`crypto.subtle`) decryption code. No `.vcf` file exists on the server.
* **Zero new CT log entries:** Deploys as a path route (`/c/*`) on a domain you already own using a single Cloudflare Worker—no new subdomain needed.
* **Instant revocation:** Run `python src/build.py --rotate-key` and redeploy to cryptographically invalidate every previously shared link.

---

## Features

* **Client-Side AES-256-GCM Decryption:** Unlocks locally in Safari/Chrome via Web Crypto API. Opening the URL without a valid `#key` displays a clean locked state with zero leaked metadata.
* **In-Memory vCard 3.0 (`.vcf`) Generation:** Tapping **Save Contact** builds a `.vcf` in browser memory (`Blob` URL) with an embedded compressed headshot thumbnail so iOS/Android Contacts auto-populates your photo.
* **3D Flippable Card + Holographic GCM Seal:**
  * Minimalist Titanium White aesthetic with a deep dark holographic **Save Contact** CTA.
  * Iridescent holographic foil & **`AES-256-GCM • VERIFIED •`** seal reacting to desktop cursor, mobile touch-drag, and 60fps iOS/Android gyroscope tilt.
  * Flips 180° to a crisp, high-contrast scannable QR code (embedded inside the encrypted payload).
* **Multi-Photo Avatar:** Pack 1–3 compressed WebP photos *inside* the encrypted blob; tap the avatar to cycle through them.
* **OpenPGP Public Key + Advanced WKD Support:** Optional PGP fingerprint & one-tap in-memory `.asc` download on the card back, plus a ready-to-deploy Cloudflare Worker template ([wkd/worker.example.js](wkd/worker.example.js)) for OpenPGP Web Key Directory (`openpgpkey.<domain>`).
* **Self-Hosted Two-Column HTML Email Signature:** Auto-generated from the same config, with assets served under `/hotlink-ok/` (Cloudflare's official Hotlink Protection bypass path) so Gmail/Outlook load your photo while Hotlink Protection stays enabled for the rest of your domain.
* **NFC & Apple Wallet Ready:** Outputs a 1000×1000 high-res QR PNG (`dist/local-artifacts/apple-wallet-qr.png`) and a compact ~65-byte URL that fits easily on standard **NTAG213** NFC stickers.

---

## Quick Start

### 1. Prerequisites
* Python 3.10+
* Install Python dependencies:
  ```bash
  pip install pillow pillow-heif cryptography qrcode
  ```

### 2. Configure Locally (Stays Private — Gitignored)
```bash
cp config/card.example.json config/card.json
```
Edit `config/card.json` with your details, drop 1–3 photos into `photos/`, and (optionally) place your ASCII-armored OpenPGP public key at `config/pgp_public.asc`.

*(All personal files — `config/card.json`, `config/card.key`, `config/*.asc`, `photos/`, `.env`, and `dist/` — are `.gitignore`d so your secrets never enter Git.)*

### 3. Build the Encrypted Card & Artifacts
```bash
python src/build.py
```
This creates:
* `dist/worker.js` — Single-file Cloudflare Worker bundle (zero plaintext)
* `dist/c/index.html` — Standalone encrypted card HTML
* `dist/local-artifacts/apple-wallet-qr.png` — 1000×1000 scannable QR PNG
* `dist/local-artifacts/email-signature.html` — Copy-pasteable two-column HTML email signature

### 4. Test Locally
Web Crypto (`crypto.subtle`) requires a Secure Context (`https://` or `http://localhost`):
```bash
python -m http.server 8787 --directory dist --bind 127.0.0.1
```
Open the **Local test URL** printed by `build.py` (`http://localhost:8787/c/#<key>`).

### 5. Deploy to Cloudflare Workers
Add a scoped Cloudflare API token (**Account → Workers Scripts: Edit**, **Zone → Workers Routes: Edit**, **Zone → Zone: Read**) to `.env`:
```text
CLOUDFLARE_API_TOKEN=your_scoped_token_here
```
Then deploy in one command:
```bash
python src/deploy.py
```
Future updates (editing details/photos while keeping existing QR codes, NFC stickers, and email signatures valid):
```bash
python src/build.py && python src/deploy.py
```
To revoke all previously shared links with a new 256-bit key:
```bash
python src/build.py --rotate-key && python src/deploy.py
```

---

## License

Copyright (c) 2026 Riyashdeen Abdul Rahman

This project is licensed under the **GNU Affero General Public License v3.0 (AGPL-3.0)** — see [LICENSE](LICENSE) for details. Commercial / dual-licensing inquiries welcome.
