export function escapeHtml(value) {
  const str = value == null ? "" : String(value);
  return str
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function formatMoney(amount, currency = "INR") {
  if (amount == null || Number.isNaN(Number(amount))) return "—";
  const symbol = currency === "USD" ? "$" : currency === "EUR" ? "€" : "₹";
  return `${symbol}${Number(amount).toLocaleString("en-IN", {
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
};

export function renderSiteMonogram(siteId, siteName, sites = [], small = false) {
  const siteObj = (sites || []).find((s) => s.id === siteId);
  const bg = (siteObj && siteObj.color) || "#475569";
  let abbr = SITE_ABBR[siteId];
  if (!abbr) {
    const words = String(siteName || siteId || "?").trim().split(/\s+/);
    abbr = words.length > 1 ? (words[0][0] + words[1][0]).toUpperCase() : words[0].slice(0, 2).toUpperCase();
  }
  return `<div class="store-monogram ${small ? "sm" : ""}" style="background:${escapeHtml(
    bg
  )}" aria-hidden="true">${escapeHtml(abbr)}</div>`;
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
