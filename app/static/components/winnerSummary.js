import { escapeHtml, formatEta, formatMoney } from "../utils.js";

function _winnerCardHtml(title, badgeClass, cardClass, scored, currency, qty) {
  if (!scored) {
    return `
      <div class="winner-card ${cardClass}">
        <span class="pill ${badgeClass}">${escapeHtml(title)}</span>
        <p class="small muted">No deliverable / eligible offer matched your active filters.</p>
      </div>
    `;
  }
  const o = scored.offer;
  const eta = scored.location_adjusted_delivery_days ?? o.delivery_days;
  return `
    <div class="winner-card ${cardClass}">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
        <span class="pill ${badgeClass}">${escapeHtml(title)}</span>
        <span class="pill pill-neutral mono">Score ${scored.total_score}/100</span>
      </div>

      <div>
        <div style="font-size:15px;font-weight:700;">
          ${escapeHtml(o.site_name)} · ${escapeHtml(o.dealer_name)}
        </div>
        <div class="small muted">
          ${escapeHtml(o.fulfillment_badge)} · ${
    scored.is_deliverable
      ? `<span style="color:var(--success);font-weight:600;">✓ Deliverable · ${escapeHtml(
          formatEta(eta)
        )}</span>`
      : `<span style="color:var(--danger);font-weight:600;">✕ Not Deliverable</span>`
  }
        </div>
      </div>

      <div>
        <div class="winner-price mono">${formatMoney(scored.effective_unit_cost, currency)}</div>
        <div class="small muted">
          ${qty > 1 ? `Total (×${qty}): <strong>${formatMoney(scored.effective_total_cost, currency)}</strong> · ` : ""}
          MRP ${formatMoney(o.mrp, currency)} (${scored.savings_pct_vs_mrp}% off)
          ${o.bank_discount > 0 ? ` · ${escapeHtml(o.bank_offer_text || `-${formatMoney(o.bank_discount, currency)} bank off`)}` : ""}
        </div>
      </div>

      <div class="small">
        Product: <strong>${o.product_rating.toFixed(1)}★</strong> (${o.product_review_count.toLocaleString()} reviews) ·
        Seller: <strong>${o.dealer_rating.toFixed(1)}★</strong> (${o.dealer_review_count.toLocaleString()})
      </div>

      <ul class="why-list">
        ${scored.why_reasons.map((r) => `<li>${escapeHtml(r)}</li>`).join("")}
      </ul>
    </div>
  `;
}

export function renderWinnerSummary(productComp, currency) {
  const qty = productComp.query.quantity || 1;
  return `
    <div>
      <div style="display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:8px;margin-bottom:10px;">
        <div>
          <h3 style="margin:0;font-size:18px;">${escapeHtml(productComp.matched_catalog_name)}</h3>
          <p class="small muted" style="margin:2px 0 0;">
            Query: "${escapeHtml(productComp.query.name)}"${
    productComp.query.variant ? ` (${escapeHtml(productComp.query.variant)})` : ""
  } · Qty ${qty} · ${productComp.eligible_offers} eligible of ${productComp.total_offers} dealer listing(s)
          </p>
        </div>
      </div>

      ${
        productComp.warnings && productComp.warnings.length
          ? productComp.warnings
              .map((w) => `<div class="alert alert-warning">${escapeHtml(w)}</div>`)
              .join("")
          : ""
      }

      <div class="winners-grid">
        ${_winnerCardHtml(
          "🏆 Best Overall (Review + Cost)",
          "pill-success",
          "overall",
          productComp.best_overall,
          currency,
          qty
        )}
        ${_winnerCardHtml(
          "💰 Lowest Landed Cost",
          "pill-info",
          "cheapest",
          productComp.lowest_cost,
          currency,
          qty
        )}
        ${_winnerCardHtml(
          "⭐ Highest Rated & Trusted",
          "pill-accent",
          "trusted",
          productComp.highest_trusted,
          currency,
          qty
        )}
      </div>
    </div>
  `;
}
