import { escapeHtml, formatEta, formatMoney } from "../utils.js";

function _miniCard(label, badgeClass, scored, currency) {
  if (!scored) return "";
  const o = scored.offer;
  return `
    <div class="alt-mini-card">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
        <span class="pill ${badgeClass}">${escapeHtml(label)}</span>
        <strong class="mono" style="font-size:15px;">${formatMoney(scored.effective_unit_cost, currency)}</strong>
      </div>
      <div class="small">
        <strong>${escapeHtml(o.site_name)}</strong> · ${escapeHtml(o.dealer_name)}
      </div>
      <div class="small muted">
        ${o.product_rating.toFixed(1)}★ (${o.product_review_count.toLocaleString()}) · Seller ${o.dealer_rating.toFixed(1)}★
      </div>
    </div>
  `;
}

export function renderWinnerSummary(productComp, currency) {
  const qty = productComp.query.quantity || 1;
  const best = productComp.best_overall;
  const cheap = productComp.lowest_cost;
  const trust = productComp.highest_trusted;

  const warningsHtml =
    productComp.warnings && productComp.warnings.length
      ? productComp.warnings.map((w) => `<div class="alert alert-warning">${escapeHtml(w)}</div>`).join("")
      : "";

  if (!best) {
    return `
      <div>
        <h3 style="margin:0 0 8px;font-size:18px;">${escapeHtml(productComp.matched_catalog_name)}</h3>
        ${warningsHtml}
        <div class="winner-card overall">
          <span class="pill pill-warning">No Match Under Current Filters</span>
          <p class="small muted" style="margin:4px 0 0;">
            Try clearing filters, enabling "Show excluded", or adding a custom quote.
          </p>
        </div>
      </div>
    `;
  }

  const o = best.offer;
  const eta = best.location_adjusted_delivery_days ?? o.delivery_days;
  const hasDifferentCheap = cheap && cheap.offer.id !== o.id;
  const hasDifferentTrust = trust && trust.offer.id !== o.id && (!cheap || trust.offer.id !== cheap.offer.id);

  const heroCard = `
    <div class="winner-card overall">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
        <div style="display:flex;gap:6px;flex-wrap:wrap;">
          <span class="pill pill-success">🏆 Best Choice</span>
          ${!hasDifferentCheap ? `<span class="pill pill-info">💰 Lowest Cost</span>` : ""}
          ${!hasDifferentTrust && (!trust || trust.offer.id === o.id) ? `<span class="pill pill-accent">⭐ Top Rated</span>` : ""}
        </div>
        <span class="pill pill-neutral mono">Score ${best.total_score}/100</span>
      </div>

      <div style="display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:12px;">
        <div>
          <div style="font-size:17px;font-weight:800;">
            ${escapeHtml(o.site_name)} · ${escapeHtml(o.dealer_name)}
          </div>
          <div class="small muted">
            ${escapeHtml(o.fulfillment_badge)} ·
            ${
              best.is_deliverable
                ? `<span style="color:var(--success);font-weight:600;">✓ Deliverable (${escapeHtml(
                    formatEta(eta)
                  )})</span>`
                : `<span style="color:var(--danger);font-weight:600;">✕ Not Deliverable</span>`
            }
          </div>
        </div>
        <div style="text-align:right;">
          <div class="winner-price mono">${formatMoney(best.effective_unit_cost, currency)}</div>
          <div class="small muted">
            ${qty > 1 ? `Total (×${qty}): ${formatMoney(best.effective_total_cost, currency)} · ` : ""}
            Saves ${best.savings_pct_vs_mrp}% vs MRP
          </div>
        </div>
      </div>

      <div class="small">
        Product <strong>${o.product_rating.toFixed(1)}★</strong> (${o.product_review_count.toLocaleString()} reviews) ·
        Seller <strong>${o.dealer_rating.toFixed(1)}★</strong> ·
        ${o.return_days}d return · ${o.warranty_months}m warranty
      </div>
    </div>
  `;

  const sideAlts =
    hasDifferentCheap || hasDifferentTrust
      ? `
      <div class="winner-alt-stack">
        ${hasDifferentCheap ? _miniCard("💰 Cheapest Alternative", "pill-info", cheap, currency) : ""}
        ${hasDifferentTrust ? _miniCard("⭐ Highest Rated Dealer", "pill-accent", trust, currency) : ""}
      </div>
    `
      : "";

  return `
    <div>
      <div style="display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:8px;margin-bottom:8px;">
        <h3 style="margin:0;font-size:18px;">${escapeHtml(productComp.matched_catalog_name)}</h3>
        <span class="small muted">${productComp.eligible_offers} eligible of ${productComp.total_offers} dealers</span>
      </div>
      ${warningsHtml}
      <div class="${sideAlts ? "hero-winner-layout" : ""}">
        ${heroCard}
        ${sideAlts}
      </div>
    </div>
  `;
}
