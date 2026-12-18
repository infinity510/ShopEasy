import { getSiteLogoSvg } from "./components/siteLogos.js";

export function escapeHtml(value) {
  const str = value == null ? "" : String(value);
  return str
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function safeHttpUrl(rawUrl) {
  const s = (rawUrl == null ? "" : String(rawUrl)).trim();
  if (!s) return "";
  try {
    const parsed = new URL(s, window.location.origin);
    if (parsed.protocol === "http:" || parsed.protocol === "https:") {
      return parsed.href;
    }
  } catch {
    // Reject malformed or dangerous schemes (e.g. javascript:, data:, vbscript:)
  }
  return "";
}

export function formatMoney(amount) {
  if (amount == null || Number.isNaN(Number(amount))) return "—";
  return `₹${Number(amount).toLocaleString("en-IN", {
    maximumFractionDigits: 0,
  })}`;
}

export function formatEta(days) {
  if (days == null || Number.isNaN(Number(days))) return "—";
  const d = Number(days);
  if (d === 0) return "Same-day (15–30m)";
  return `${d}d`;
}

export async function apiFetch(url, options = {}) {
  const resp = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const text = await resp.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = { raw: text };
  }
  if (!resp.ok) {
    const msg = (data && data.error) || `Request failed (${resp.status})`;
    throw new Error(msg);
  }
  return data;
}

const SITE_ABBR = {
  flipkart: "Fk",
  amazon_in: "Am",
  zepto: "Zp",
  blinkit: "Bl",
  swiggy_instamart: "SI",
  bigbasket: "BB",
  croma: "Cr",
  reliance_digital: "RD",
  vijay_sales: "VS",
  tata_cliq: "TC",
  jiomart: "JM",
  meesho: "Me",
  snapdeal: "Sn",
  myntra: "My",
  ajio: "Aj",
  nykaa: "Ny",
  milkbasket: "MB",
  dmart_ready: "DM",
  country_delight: "CD",
  purplle: "Pu",
  firstcry: "FC",
};

export function renderSiteMonogram(siteId, siteName, sites = [], small = false) {
  const logoSvg = getSiteLogoSvg(siteId);
  const label = siteName || siteId || "Store";
  if (logoSvg) {
    return `<div class="store-monogram store-logo ${small ? "sm" : ""}" title="${escapeHtml(
      label
    )}" aria-hidden="true">${logoSvg}</div>`;
  }
  const siteObj = (sites || []).find((s) => s.id === siteId);
  const bg = (siteObj && siteObj.color) || "#475569";
  let abbr = SITE_ABBR[siteId];
  if (!abbr) {
    const words = String(label).trim().split(/\s+/);
    abbr = words.length > 1 ? (words[0][0] + words[1][0]).toUpperCase() : words[0].slice(0, 2).toUpperCase();
  }
  const rawDomain = (siteObj && siteObj.domain ? String(siteObj.domain) : "").replace(/^https?:\/\//i, "").split("/")[0];
  const faviconImg = rawDomain
    ? `<img class="store-logo-img" src="https://www.google.com/s2/favicons?domain=${encodeURIComponent(
        rawDomain
      )}&sz=64" alt="" loading="lazy" onerror="this.remove()" />`
    : "";
  return `<div class="store-monogram ${small ? "sm" : ""}" style="background:${escapeHtml(
    bg
  )}" title="${escapeHtml(label)}" aria-hidden="true"><span>${escapeHtml(abbr)}</span>${faviconImg}</div>`;
}

export function showToast(message, variant = "info") {
  let stack = document.getElementById("toast-stack");
  if (!stack) {
    stack = document.createElement("div");
    stack.id = "toast-stack";
    stack.style.cssText =
      "position:fixed;top:72px;right:20px;z-index:80;display:flex;flex-direction:column;gap:8px;max-width:340px;";
    document.body.appendChild(stack);
  }
  const el = document.createElement("div");
  el.className = `alert alert-${variant}`;
  el.style.boxShadow = "var(--shadow-md)";
  el.textContent = message;
  stack.appendChild(el);
  setTimeout(() => {
    el.remove();
  }, 3600);
}

export function renderSearchLoadingBanner(
  title = "Checking prices across stores...",
  subtitle = "Finding the latest prices, discounts, delivery fees & product details"
) {
  return `
    <div class="ai-loading-banner" role="status" aria-live="polite">
      <div class="ai-loop-orb" aria-hidden="true">
        <span class="ai-loop-ring"></span>
        <span class="ai-loop-ring inner"></span>
        <span class="ai-loop-core"></span>
      </div>
      <div style="min-width:0;flex:1;">
        <div style="font-weight:700;font-size:13.5px;color:var(--text);">
          ${escapeHtml(title)}
          <span class="ai-loop-dots" aria-hidden="true"><span></span><span></span><span></span></span>
        </div>
        <div class="small muted" style="margin-top:2px;">${escapeHtml(subtitle)}</div>
      </div>
    </div>
  `;
}

export function formatShippingShort(offer) {
  if (!offer) return "";
  const fee = Number(offer.shipping_fee || 0);
  if (fee > 0) {
    return offer.shipping_fee_verified === false
      ? `+${formatMoney(fee)} ship (Est.)`
      : `+${formatMoney(fee)} ship`;
  }
  return offer.shipping_fee_verified === false ? "Check Fee" : "Free Delivery";
}

export function renderSpecsGrid(specs = []) {
  if (!Array.isArray(specs) || !specs.length) return "";
  return `
    <div class="specs-grid">
      ${specs
        .map((line) => {
          const text = String(line || "");
          const sep = text.indexOf(":");
          if (sep > 0 && sep < 38) {
            const k = text.slice(0, sep).trim();
            const v = text.slice(sep + 1).trim();
            return `<div class="spec-item"><span class="spec-item-key">${escapeHtml(
              k
            )}:</span><span class="spec-item-val">${escapeHtml(v)}</span></div>`;
          }
          return `<div class="spec-item"><span class="spec-item-val">✓ ${escapeHtml(text)}</span></div>`;
        })
        .join("")}
    </div>
  `;
}

export function renderOfferThumb(offer, large = false) {
  const src = offer && offer.image_url ? String(offer.image_url).trim() : "";
  if (!src) return "";
  return `<img class="offer-thumb ${large ? "lg" : ""}" src="${escapeHtml(
    src
  )}" alt="" loading="lazy" onerror="this.remove()" />`;
}

export function renderPriceSourceBadge(offer, verifiedFallbackLabel = "") {
  if (!offer) return "";
  if (offer.source_mode === "live_api") {
    if (offer.price_source_label === "Live Store Page") {
      return `<span class="pill pill-success" title="Live price checked directly from the store today">Live Page</span>`;
    }
    return `<span class="pill pill-success" title="Current store price">Live</span>`;
  }
  if (offer.source_mode === "manual" || offer.source_mode === "url_metadata") {
    return verifiedFallbackLabel
      ? `<span class="pill pill-info">${escapeHtml(verifiedFallbackLabel)}</span>`
      : "";
  }
  return `<span class="pill pill-warning" title="Estimated price — open store to confirm for your PIN">~Est.</span>`;
}
