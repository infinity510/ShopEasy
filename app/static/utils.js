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
