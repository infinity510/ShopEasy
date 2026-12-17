import { escapeHtml, formatEta, formatMoney, renderSiteMonogram } from "../utils.js";

function _podiumCard(slotLabel, cardClass, pillClass, scored, currency, sites, qty) {
  if (!scored) return "";
  const o = scored.offer;
  const eta = scored.location_adjusted_delivery_days ?? o.delivery_days;
  return `
    <div class="podium-card ${cardClass}" data-open-offer="${escapeHtml(
    o.id
  )}" role="button" tabindex="0" title="Click to view all discounts &amp; product details">
      <div>
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
          <span class="pill ${pillClass}">${escapeHtml(slotLabel)}</span>
          <span class="pill pill-neutral mono">${scored.total_score.toFixed(1)}/100</span>
        </div>

        <div style="display:flex;align-items:center;gap:10px;margin-top:10px;">
          ${renderSiteMonogram(o.site_id, o.site_name, sites, true)}
          <div style="min-width:0;">
            <div style="font-weight:800;font-size:14px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">
              ${escapeHtml(o.site_name)}
            </div>
            <div class="small muted" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">
              ${escapeHtml(o.dealer_name)}
            </div>
          </div>
        </div>

        <div class="small muted" style="margin-top:7px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">
          ${escapeHtml(o.product_title)}
        </div>
      </div>

      <div style="display:flex;justify-content:space-between;align-items:flex-end;gap:10px;padding-top:10px;border-top:1px solid var(--border);">
        <div>
          <div class="mono" style="font-size:21px;font-weight:800;line-height:1;">
            ${formatMoney(scored.effective_unit_cost, currency)}
          </div>
          <div class="small" style="margin-top:4px;color:${
            scored.is_deliverable ? "var(--success)" : "var(--danger)"
          };font-weight:600;">
            ${scored.is_deliverable ? `✓ ${escapeHtml(formatEta(eta))}` : "✕ Unavailable"}
          </div>
        </div>
        <div style="text-align:right;">
          <div class="small">
            <strong>${o.product_rating.toFixed(1)}★</strong>
            <span class="muted">(${o.product_review_count.toLocaleString()})</span>
          </div>
          <div class="small" style="color:var(--primary);font-weight:700;margin-top:3px;">
            ${
              o.bank_discount > 0
                ? `−${formatMoney(o.bank_discount, currency)} offer · Details →`
                : qty > 1
                ? `${formatMoney(scored.effective_total_cost, currency)} total · Details →`
                : "Discounts & Details →"
            }
          </div>
        </div>
      </div>
    </div>
  `;
}

export function renderWinnerSummary(productComp, currency, sites = []) {
  const qty = productComp.query.quantity || 1;
  const eligible = (productComp.offers || []).filter((o) => !o.filtered_out);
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
            Try resetting filters, enabling "Show excluded", or adding a custom seller quote.
          </p>
        </div>
      </div>
    `;
  }

  // Pick up to 3 distinct podium winners cleanly (Option 2: Top-3 Trade-off Highlights)
  const usedIds = new Set([best.offer.id]);
  const cards = [
    {
      label: "🏆 Best Overall",
      cls: "overall",
      pill: "pill-success",
      scored: best,
    },
  ];

  let second = cheap && !usedIds.has(cheap.offer.id) ? cheap : null;
  let secondLabel = "💰 Lowest Cost";
  if (!second) {
    second = eligible
      .filter((o) => !usedIds.has(o.offer.id))
      .sort((a, b) => a.effective_unit_cost - b.effective_unit_cost)[0];
    if (second) {
      secondLabel =
        second.location_adjusted_delivery_days === 0 ? "⚡ 2nd Cheapest · Fast" : "💰 2nd Best Price";
    }
  }
  if (second) {
    usedIds.add(second.offer.id);
    cards.push({ label: secondLabel, cls: "cheapest", pill: "pill-info", scored: second });
  }

  let third = trust && !usedIds.has(trust.offer.id) ? trust : null;
  let thirdLabel = "⭐ Top Rated";
  if (!third) {
    third = eligible
      .filter((o) => !usedIds.has(o.offer.id))
      .sort((a, b) => b.bayesian_product_rating - a.bayesian_product_rating)[0];
    if (third && third.location_adjusted_delivery_days === 0) {
      thirdLabel = "⚡ Fast Quick Delivery";
    }
  }
  if (third) {
    usedIds.add(third.offer.id);
    cards.push({ label: thirdLabel, cls: "trusted", pill: "pill-accent", scored: third });
  }

  return `
    <div>
      <div style="display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:8px;margin-bottom:8px;">
        <div>
          <h3 style="margin:0;font-size:18px;">${escapeHtml(productComp.matched_catalog_name)}</h3>
          <span class="small muted">Click any product card or seller strip below to view all discounts &amp; full details</span>
        </div>
        <span class="small muted">${productComp.eligible_offers} eligible of ${productComp.total_offers} sellers</span>
      </div>
      ${warningsHtml}
      <div class="podium-grid">
        ${cards
          .map((c) => _podiumCard(c.label, c.cls, c.pill, c.scored, currency, sites, qty))
          .join("")}
      </div>
    </div>
  `;
}
