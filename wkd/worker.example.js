/**
 * Cloudflare Worker Template: OpenPGP Web Key Directory (WKD — Advanced Method)
 *
 * Setup:
 *   1. Export your minimal binary OpenPGP public key:
 *        gpg --export-options export-minimal --output wkd_key.bin --export you@example.com
 *   2. Get your 32-char z-base-32 WKD hash:
 *        gpg --with-wkd-hash --fingerprint you@example.com
 *   3. Base64-encode wkd_key.bin and paste it into WKD_KEYS below.
 *   4. Replace "example.com" with your domain and bind Custom Domain:
 *        openpgpkey.example.com
 */

const DOMAIN = "example.com";

const WKD_KEYS = {
  // Replace with your z-base-32 WKD hash -> base64(wkd_key.bin)
  "00000000000000000000000000000000": "BASE64_ENCODED_MINIMAL_BINARY_OPENPGP_PUBLIC_KEY",
};

const CORS_HEADERS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, HEAD, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type",
};

function base64ToBytes(b64) {
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) {
    bytes[i] = bin.charCodeAt(i);
  }
  return bytes;
}

export default {
  async fetch(request) {
    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: CORS_HEADERS });
    }

    if (request.method !== "GET" && request.method !== "HEAD") {
      return new Response("Method Not Allowed", { status: 405, headers: CORS_HEADERS });
    }

    const url = new URL(request.url);
    const path = url.pathname;

    if (path === `/.well-known/openpgpkey/${DOMAIN}/policy`) {
      return new Response("", {
        status: 200,
        headers: {
          ...CORS_HEADERS,
          "Content-Type": "text/plain; charset=utf-8",
          "Cache-Control": "public, max-age=3600",
        },
      });
    }

    const prefix = `/.well-known/openpgpkey/${DOMAIN}/hu/`;
    if (path.startsWith(prefix)) {
      const hash = path.slice(prefix.length).toLowerCase();
      const b64 = WKD_KEYS[hash];
      if (b64) {
        const body = request.method === "HEAD" ? null : base64ToBytes(b64);
        return new Response(body, {
          status: 200,
          headers: {
            ...CORS_HEADERS,
            "Content-Type": "application/octet-stream",
            "Cache-Control": "public, max-age=3600",
            "X-Robots-Tag": "noindex, nofollow",
          },
        });
      }
    }

    return new Response("Not Found", {
      status: 404,
      headers: {
        ...CORS_HEADERS,
        "Content-Type": "text/plain; charset=utf-8",
      },
    });
  },
};
