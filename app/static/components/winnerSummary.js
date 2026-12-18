import {
  escapeHtml,
  formatEta,
  formatMoney,
  formatShippingShort,
  renderOfferThumb,
  renderPriceSourceBadge,
  renderSiteMonogram,
} from "../utils.js";

function _isRedundantDealer(siteName, dealerName) {
  const s = (siteName || "").trim().toLowerCase().replace(/[^a-z0-9]/g, "");
  const d = (dealerName || "").trim().toLowerCase().replace(/[^a-z0-9]/g, "");
  return !d || d === s || d.includes(s) || s.includes(d) || /\.(in|com)$/.test((dealerName || "").trim().toLowerCase());
}

function _podiumCard(slotLabel, cardClass, pillClass, scored, currency, sites, qty) {
  if (!scored) return "";
  const o = scored.offer;
  const eta = scored.location_adjusted_delivery_days ?? o.delivery_days;
  const showDealer = !_isRedundantDealer(o.site_name, o.dealer_name);
  return `
    <div class="podium-card ${cardClass}" data-open-offer="${escapeHtml(
    o.id
  )}" role="button" tabindex="0" title="Click to view all discounts &amp; product details">
      <div>
        <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
          <span class="pill ${pillClass}">${escapeHtml(slotLabel)}</span>
          ${renderPriceSourceBadge(o)}
        </div>

        <div style="display:flex;align-items:center;gap:10px;margin-top:10px;">
          ${renderOfferThumb(o)}
          ${renderSiteMonogram(o.site_id, o.site_name, sites, true)}
          <div style="min-width:0;">
            <div style="font-weight:800;font-size:14.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">
              ${escapeHtml(o.site_name)}
            </div>
            ${
              showDealer
                ? `<div class="small muted" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">
                    ${escapeHtml(o.dealer_name)}
                  </div>`
                : ""
            }
          </div>
        </div>

        <div class="small" style="margin-top:8px;font-weight:600;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;">
          ${escapeHtml(o.product_title)}
        </div>
        ${
          scored.stock_alert
            ? `<div style="margin-top:5px;">
                <span class="pill ${
                  scored.stock_alert === "Out of stock" ? "pill-danger" : "pill-warning"
                }">${escapeHtml(scored.stock_alert)}</span>
              </div>`
            : ""
        }
      </div>

      <div style="display:flex;justify-content:space-between;align-items:flex-end;gap:10px;padding-top:10px;border-top:1px solid var(--border);">
        <div>
          <div class="mono" style="font-size:22px;font-weight:800;line-height:1;">
            ${o.source_mode === "demo" ? "~" : ""}${formatMoney(scored.effective_unit_cost, currency)}
          </div>
          ${
            scored.unit_price_label
              ? `<div class="small muted" style="margin-top:2px;">${escapeHtml(scored.unit_price_label)}</div>`
              : ""
          }
          <div class="small" style="margin-top:4px;color:${
            scored.is_deliverable ? "var(--success)" : "var(--danger)"
          };font-weight:600;">
            ${
              scored.is_deliverable
                ? `✓ ${escapeHtml(formatEta(eta))} · ${escapeHtml(formatShippingShort(o))}`
                : "✕ Unavailable"
            }
          </div>
        </div>
        <div style="text-align:right;">
          ${
            o.product_rating > 0
              ? `<div class="small"><strong>${o.product_rating.toFixed(1)}★</strong></div>`
              : ""
          }
          <div class="small" style="color:var(--primary);font-weight:700;margin-top:3px;">
            ${
              o.bank_discount > 0
                ? `−${formatMoney(o.bank_discount, currency)} offer · View →`
                : qty > 1
                ? `${formatMoney(scored.effective_total_cost, currency)} total · View →`
                : "View Details →"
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

  const visibleWarnings = (productComp.warnings || []).filter((w) => {
    const low = String(w || "").toLowerCase();
    return !low.includes("blocked automated lookup") && !low.includes("automated lookup");
  });

  const warningsHtml =
    visibleWarnings.length
      ? visibleWarnings
          .map((w) => {
            const low = w.toLowerCase();
            const isInfo =
              low.includes("showing available pack weights") ||
              low.includes("showing all available pack weights") ||
              low.includes("ambiguous") ||
              low.includes("switch to") ||
              low.includes("direct store links") ||
              low.includes("showing closest match") ||
              low.includes("ai closest match");
            return `<div class="alert ${isInfo ? "alert-info" : "alert-warning"}">${escapeHtml(w)}</div>`;
          })
          .join("")
      : "";

  const hasWeightFilteredOffers = (productComp.offers || []).some(
    (o) => o.filtered_out && (o.filter_reason || "").startsWith("Pack weight ")
  );
  const showAllWeightsBtnHtml = hasWeightFilteredOffers
    ? `<button id="btn-show-all-weights" class="btn btn-secondary btn-sm" type="button">Show All Weights</button>`
    : "";
  const hasDemoHiddenOffers = (productComp.offers || []).some(
    (o) => o.filtered_out && (o.filter_reason || "").includes("Demo catalog hidden")
  );
  const showEstimatesBtnHtml = hasDemoHiddenOffers
    ? `<button id="btn-show-estimates" class="btn btn-secondary btn-sm" type="button">Include Reference Estimates</button>`
    : "";

  const intentChoices = Array.isArray(productComp.intent_choices) ? productComp.intent_choices : [];
  const intentSwitchHtml =
    intentChoices.length >= 2
      ? `
      <div class="alert alert-info" style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:10px;">
        <span>Switch interpretation for <strong>${escapeHtml(productComp.query.name)}</strong>:</span>
        <div style="display:flex;gap:6px;flex-wrap:wrap;">
          ${intentChoices
            .map(
              (opt) => `
            <button
              class="btn btn-secondary btn-sm btn-switch-intent"
              type="button"
              data-intent-query="${escapeHtml(opt.query)}"
              data-intent-group="${escapeHtml(opt.category_group)}"
              data-intent-label="${escapeHtml(opt.label)}"
            >
              ${escapeHtml(opt.label)}
            </button>
          `
            )
            .join("")}
        </div>
      </div>
    `
      : "";

  if (!best) {
    const directLinks = productComp.direct_store_links || [];
    if (productComp.total_offers === 0 && directLinks.length > 0) {
      return `
        <div>
          <h3 style="margin:0 0 8px;font-size:18px;">${escapeHtml(productComp.matched_catalog_name)}</h3>
          ${warningsHtml}
          ${intentSwitchHtml}
          <div class="winner-card overall" style="gap:10px;">
            <span class="pill pill-info">Direct Store Search Links Ready</span>
            <p class="small muted" style="margin:0;">
              Live prices for <strong>${escapeHtml(
                productComp.query.name
              )}</strong> vary by store PIN. Open any compatible store delivering to your PIN to view live stock &amp; checkout price:
            </p>
            <div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:4px;">
              ${directLinks
                .map(
                  (lnk) => `
                <a class="btn btn-secondary btn-sm" href="${escapeHtml(
                  lnk.url
                )}" target="_blank" rel="noopener" style="gap:6px;">
                  ${renderSiteMonogram(lnk.site_id, lnk.site_name, sites, true)}
                  <span>Search on ${escapeHtml(lnk.site_name)} ↗</span>
                </a>
              `
                )
                .join("")}
            </div>
          </div>
        </div>
      `;
    }
    return `
      <div>
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:8px;">
          <h3 style="margin:0;font-size:18px;">${escapeHtml(productComp.matched_catalog_name)}</h3>
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
            ${showAllWeightsBtnHtml}
            ${showEstimatesBtnHtml}
          </div>
        </div>
        ${warningsHtml}
        <div class="winner-card overall">
          <span class="pill pill-warning">No Match Under Current Filters</span>
          <p class="small muted" style="margin:4px 0 0;">
            ${
              hasDemoHiddenOffers
                ? "No live-only quotes matched for this item yet. Click 'Include Reference Estimates' above or open Direct Store Links."
                : 'Try resetting filters or enabling "Show excluded".'
            }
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

  const hasAnyEstimates = eligible.some((o) => o.offer.source_mode === "demo");

  return `
    <div>
      <div style="display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:8px;margin-bottom:8px;">
        <div>
          <h3 style="margin:0;font-size:18px;">${escapeHtml(productComp.matched_catalog_name)}</h3>
        <span class="small muted">
          Click any option for discounts, offers &amp; full details${
            hasAnyEstimates ? " · ~Est. = approximate price" : ""
          }
        </span>
        </div>
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
          ${showAllWeightsBtnHtml}
          <span class="small muted">${productComp.eligible_offers} options</span>
        </div>
      </div>
      ${warningsHtml}
      ${intentSwitchHtml}
      <div class="podium-grid">
        ${cards
          .map((c) => _podiumCard(c.label, c.cls, c.pill, c.scored, currency, sites, qty))
          .join("")}
      </div>
    </div>
  `;
}
