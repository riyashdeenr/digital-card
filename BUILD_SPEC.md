# Digital Business Card — Architecture & Build Specification

> **Status:** Phase 4 — Live on Cloudflare Workers (Finishing Physical & Mail Setup)  
> **Architecture:** Zero-Knowledge `#fragment`-Encrypted Static Card via Cloudflare Worker Routes  
> **Live Endpoints:** `<your-domain>/c/*` (encrypted card), `<your-domain>/hotlink-ok/*` (email signature assets), `openpgpkey.<your-domain>` (OpenPGP Advanced WKD)

---

## 1. Objective

Build a **free, open-source, self-hosted, privacy-hardened** digital business card for individuals, hosted at \$0 on existing Cloudflare infrastructure without relying on third-party SaaS platforms.

Unlike a standard static page (which exposes contact details to Certificate Transparency log scrapers, search engines, and Wayback Machine), this card uses **client-side AES-256-GCM encryption** with the decryption key stored exclusively in the URL `#fragment`.

---

## 2. Security & OPSEC Architecture (Option 4A)

### How Zero-Knowledge `#fragment` Decryption Works
* **URL Format:** `https://bio.rahmanr.com/c/#<base64url-key>` *(exact path configurable before deploy)*
* **Why `#fragment`:** Browsers never transmit the `#fragment` over HTTP. It never appears in Cloudflare access logs, server logs, proxy logs, or `Referer` headers.
* **What lives on Cloudflare Pages:**
  * A single static `index.html` containing an **AES-256-GCM ciphertext blob** and lightweight vanilla JS using the browser's native **Web Crypto API** (`crypto.subtle.decrypt`).
  * **No plaintext contact details** and **no `.vcf` file** exist on the server.
* **What happens on scan/tap:**
  1. Recipient's browser fetches `index.html`.
  2. Client-side JS reads `window.location.hash`, decrypts the payload in memory, and renders the card.
  3. Tapping **Save Contact** dynamically constructs a vCard 3.0 `.vcf` file in memory (`Blob` URL) and triggers the native iOS/Android "Add to Contacts" sheet.

### Additional Hardening
* **No new CT log entry:** Deploy under an existing subdomain (e.g., `bio.rahmanr.com/c/`) rather than minting a guessable new subdomain like `card.rahmanr.com`.
* **Anti-indexing headers:** Ship a Cloudflare Pages `_headers` file with `X-Robots-Tag: noindex, nofollow, noarchive, nosnippet` plus `<meta name="robots" content="noindex, nofollow, noarchive">`.
* **Instant revocation:** Rotating the key in the local generator and re-deploying `dist/` immediately invalidates all previously shared links.
* **Local secrets stay local:** Plaintext `card.json`, source photos, and generated keys are strictly `.gitignore`d and never committed to Git.

---

## 3. Core Features

### A. Digital Card (`dist/c/index.html`)
* **Single Combined Card:** One unified personal + professional card.
* **Multi-Photo Support:** Support for 2–3 compressed WebP photos (e.g., professional headshot + alternate photo) packed *inside* the encrypted payload so even photos are zero-knowledge encrypted.
* **Digital Hologram / Cryptographic Seal:**
  * Iridescent metallic foil effect in pure CSS + lightweight JS, reacting to **gyroscope tilt on mobile** (`DeviceOrientationEvent`) and **pointer movement on desktop**.
  * Applied to a security seal badge and/or card border/frame (never overlaid on top of QR modules so camera scanning stays instant in low light).
  * **Real cryptographic meaning:** Tied directly to AES-256-GCM's authentication tag verification—the seal activates only after integrity verification succeeds (`GCM VERIFIED`).
* **One-Tap Actions:**
  * Primary CTA: **Save Contact** (in-memory `.vcf` with embedded thumbnail photo so the contact image auto-populates on iOS/Android).
  * Quick actions: Call, WhatsApp, Email, LinkedIn, `bio.rahmanr.com`, Copy details.
  * **Full-Screen QR Modal:** Built-in high-contrast QR view for quick in-person scanning from your own phone.
* **Graceful Fallback:** Visiting the URL without a valid `#key` displays a clean, minimal locked/unavailable state with zero leaked metadata.

### B. NFC Sticker / Card Integration
* Write the full 4A URL (`https://bio.rahmanr.com/c/#<key>`) as a standard **NDEF URI record** using **NFC Tools** (iOS/Android).
* Compatible with **NTAG213** (144 bytes) and larger (**NTAG215/216**) chips (full 4A URL is ~65–75 bytes).
* Tap → open banner → card decrypts instantly → one tap on **Save Contact**.

### C. Apple Wallet Pass (`.pkpass`)
* Generated via any Apple Wallet pass-signing tool (or self-signed if you hold an Apple Developer Pass Type ID certificate).
* Stores only non-sensitive display metadata (Name, Title, visual styling) + the **4A QR code**.
* Updating contact details on Cloudflare (while keeping the same key) keeps the Apple Wallet pass permanently up to date without re-issuing.

### D. HTML Email Signatures
* Generated automatically from the same local `card.json` config so contact details stay in sync (and typo-free).
* **Email-safe HTML `<table>` layouts** (clean two-column design) with:
  * Dark-mode-safe typography and clean inline CSS.
  * Zero third-party CDN or tracking pings.
  * A clickable **"Save Contact / Digital Card"** link pointing to the 4A `#fragment` URL.
  * Self-hosted tiny avatar + LinkedIn PNG icon placed under a non-guessable static path (e.g., `dist/a/<random>.jpg`) with `X-Robots-Tag: noindex` (since email clients block JS and Gmail blocks `data:` URIs).
* Optional: Auto-generated static QR signature banner PNG.

---

## 4. Planned Project Structure

```text
digital-card/
├── BUILD_SPEC.md              # This reference guide & progress tracker
├── .gitignore                 # Blocks card.json, card.key, .env, photos/, dist/
├── .env                       # CLOUDFLARE_API_TOKEN (GITIGNORED — local only)
├── config/
│   ├── card.example.json      # Safe template showing schema (committed)
│   ├── pgp_public.asc         # Public OpenPGP key for r@rahmanr.com (committed)
│   ├── wkd_key.bin            # Binary OpenPGP WKD payload (committed)
│   ├── card.json              # REAL personal details (GITIGNORED — local only)
│   └── card.key               # 256-bit AES key (GITIGNORED — local only)
├── photos/                    # Source & edited portraits (GITIGNORED — local only)
├── prototype/
│   └── index.html             # Phase 2 locked Theme C visual prototype
├── src/
│   ├── template.html          # Zero-knowledge Theme C card + Web Crypto + hologram CSS/JS
│   ├── build.py               # Local generator: crops photos, encrypts AES-256-GCM, builds Worker + QR + signature
│   └── deploy.py              # Automated Cloudflare Worker deployer + route binder
├── wkd/
│   └── worker.js              # Cloudflare Worker for openpgpkey.rahmanr.com (Advanced WKD)
└── dist/                      # Generated build output (GITIGNORED — local only)
    ├── worker.js              # Single-file Cloudflare Worker bundle (card + email assets)
    ├── _headers               # Cloudflare Pages fallback headers
    ├── c/index.html           # Standalone encrypted card HTML
    ├── a/                     # Self-hosted email signature avatar JPG + LinkedIn PNG
    └── local-artifacts/       # NEVER upload: apple-wallet-qr.png + email-signature.html
```

---

## 5. Roadmap & Progress

- [x] **Phase 1: Initial Setup**
  - Created project folder, `BUILD_SPEC.md`, and `.gitignore`
  - Installed GitHub CLI (`gh`) and pushed private repo `riyashdeenr/digital-card`
- [x] **Phase 2: Prototyping & Visual Design**
  - Prototyped 3 themes and locked **Theme C — Minimalist Light (Titanium White + Prismatic Holographic Foil)**
  - Added deep dark holographic metallic **Save Contact** CTA, 3D flippable card, and two-column email signature
  - Refined portrait set (**Primary → Studio → Casual v2**) and title (**Cyber Security Engineering & Audit**)
- [x] **Phase 3: OpenPGP WKD & Zero-Knowledge Generator**
  - Generated Ed25519/Cv25519 OpenPGP keypair and deployed **OpenPGP Advanced WKD** Worker template (`wkd/worker.example.js`)
  - Built `src/build.py`, `src/template.html`, and `src/deploy.py`
  - Verified zero plaintext leaks in `dist/c/index.html` and tested end-to-end locally
- [x] **Phase 4A: Live Deployment & Mobile Polish**
  - Deployed single-file `digital-card` Cloudflare Worker bound to `bio.rahmanr.com/c*` and `bio.rahmanr.com/a/*` (existing `bio.rahmanr.com/` untouched)
  - Verified live headers (`X-Robots-Tag: noindex, nofollow, noarchive, nosnippet`, `Referrer-Policy: no-referrer`)
  - Upgraded mobile hologram with iOS gyroscope permission on seal tap, instant 60fps tilt, and locked viewport scroll/bounce/pull-to-refresh (preserving pinch-zoom)
  - Generated high-res `apple-wallet-qr.png` ready for Apple Wallet / Photos
- [ ] **Phase 4B: Pending Finishing Steps**
  - [x] **Gmail signature images:** Moved signature assets to `<your-domain>/hotlink-ok/*` (official Cloudflare Hotlink Protection bypass while keeping Hotlink Protection ON globally), verified `200 OK` with Gmail Referer, and installed live in Gmail
  - [ ] **NFC Sticker:** Write live unlocked URL (`https://<your-domain>/c/#<key>`) onto NFC sticker via **NFC Tools**
  - [ ] **Apple Wallet Pass:** Optional `.pkpass` using `apple-wallet-qr.png` (Name + Title + QR only) or iOS Home Screen Web App icon
  - [ ] *(Optional polish)* Make pre-tap ambient shimmer more visible on iOS before tapping the holographic seal

---

## 6. Maintenance Quick Reference

* **Update details/photos & deploy (keeps existing QR/NFC/Wallet links valid):**
  ```powershell
  python src/build.py
  python src/deploy.py
  ```
* **Rotate encryption key (instantly revokes all previously shared links):**
  ```powershell
  python src/build.py --rotate-key
  python src/deploy.py
  ```
* **Rollback tag:** `v1.0-pre-holo` (pre-mobile-hologram live baseline).
