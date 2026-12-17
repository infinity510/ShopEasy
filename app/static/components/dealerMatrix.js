import { escapeHtml, formatEta, formatMoney } from "../utils.js";

function _sourceBadge(mode) {
  if (mode === "live_api") return `<span class="pill pill-info">Live API</span>`;
  if (mode === "manual") return `<span class="pill pill-accent">Manual</span>`;
  if (mode === "url_metadata") return `<span class="pill pill-accent">URL</span>`;
  return `<span class="pill pill-neutral">Demo</span>`;
}

function _offerBadge(badge) {
  if (badge === "Best Overall") return `<span class="pill pill-success">🏆 Best Overall</span>`;
  if (badge === "Lowest Cost") return `<span class="pill pill-info">💰 Lowest Cost</span>`;
  if (badge === "Top Rated & Trusted") return `<span class="pill pill-accent">⭐ Top Trust</span>`;
  if (badge === "Fastest Delivery") return `<span class="pill pill-warning">⚡ Fastest</span>`;
  return `<span class="pill pill-neutral">${escapeHtml(badge)}</span>`;
}

export function renderDealerMatrix(container, productComp, state, handlers) {
  const { currency, tableSiteFilter, tableSort, showFilteredOffers, pinnedOfferIds } = state;
  const pinnedSet = new Set(pinnedOfferIds);

  const siteCardsHtml = `
    <div class="panel">
      <div class="panel-header">
        <h3 class="panel-title">Website-by-Website Comparison</h3>
        <span class="small muted">Click a site to filter dealers below</span>
      </div>
      <div class="site-summary-grid">
        ${productComp.site_summaries
          .map((site) => {
            const isSelected = tableSiteFilter === site.site_id;
            const hasEligible = site.min_effective_cost != null;
            return `
            <div class="site-summary-card ${isSelected ? "selected" : ""} ${
              site.is_best_site ? "best-site" : ""
            }" data-site-filter="${escapeHtml(site.site_id)}">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
                <strong style="font-size:13px;">${escapeHtml(site.site_name)}</strong>
                ${
                  site.is_best_site
                    ? `<span class="pill pill-success">Top Site</span>`
                    : `<span class="pill pill-neutral">${site.offer_count} dealer${
                        site.offer_count === 1 ? "" : "s"
                      }</span>`
                }
              </div>
              ${
                hasEligible
                  ? `
                <div class="mono" style="font-size:16px;font-weight:700;margin-top:6px;">
                  ${formatMoney(site.min_effective_cost, currency)}${
                      site.max_effective_cost > site.min_effective_cost
                        ? ` – ${formatMoney(site.max_effective_cost, currency)}`
                        : ""
                    }
                </div>
                <div class="small muted" style="margin-top:3px;">
                  Best: <strong>${escapeHtml(site.best_dealer_name)}</strong> (${site.best_total_score}/100)
                </div>
                <div class="small muted">
                  ${site.deliverable_count} deliverable · Fastest ${escapeHtml(
                  formatEta(site.fastest_delivery_days)
                )} · ${site.avg_dealer_rating}★ sellers
                </div>
              `
                  : `
                <div class="small muted" style="margin-top:8px;">
                  ${
                    site.offer_count === 0
                      ? "No listings found on this site."
                      : `${site.deliverable_count} deliverable / 0 eligible under current filters.`
                  }
                </div>
              `
              }
            </div>
          `;
          })
          .join("")}
      </div>
    </div>
  `;

  // Filter & sort dealer rows
  let rows = [...productComp.offers];
  if (tableSiteFilter !== "all") {
    rows = rows.filter((r) => r.offer.site_id === tableSiteFilter);
  }
  if (!showFilteredOffers) {
    rows = rows.filter((r) => !r.filtered_out);
  }

  rows.sort((a, b) => {
    if (a.filtered_out !== b.filtered_out) return a.filtered_out ? 1 : -1;
    if (tableSort === "cost_asc") return a.effective_unit_cost - b.effective_unit_cost;
    if (tableSort === "product_rating") return b.bayesian_product_rating - a.bayesian_product_rating;
    if (tableSort === "dealer_rating") return b.dealer_trust_score - a.dealer_trust_score;
    if (tableSort === "delivery")
      return a.location_adjusted_delivery_days - b.location_adjusted_delivery_days;
    return (a.rank || 9999) - (b.rank || 9999);
  });

  const siteFilterChips = [
    `<button class="chip-btn ${tableSiteFilter === "all" ? "active" : ""}" style="${
      tableSiteFilter === "all" ? "border-color:var(--primary);color:var(--primary);" : ""
    }" data-chip-site="all" type="button">All Sites (${productComp.offers.length})</button>`,
    ...productComp.site_summaries
      .filter((s) => s.offer_count > 0)
      .map(
        (s) => `
      <button class="chip-btn" style="${
        tableSiteFilter === s.site_id ? "border-color:var(--primary);color:var(--primary);" : ""
      }" data-chip-site="${escapeHtml(s.site_id)}" type="button">
        ${escapeHtml(s.site_name)} (${s.offer_count})
      </button>
    `
      ),
  ].join("");

  const filteredCount = productComp.offers.filter((o) => o.filtered_out).length;

  const tableHtml = `
    <div class="panel">
      <div class="table-toolbar">
        <div>
          <h3 class="panel-title">All Dealers &amp; Sellers Comparison</h3>
          <div class="sample-baskets" style="margin-top:6px;">${siteFilterChips}</div>
        </div>
        <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
          ${
            filteredCount > 0
              ? `
            <label class="toggle-row" style="gap:6px;">
              <input id="chk-show-filtered" type="checkbox" ${showFilteredOffers ? "checked" : ""} />
              <span>Show excluded / non-deliverable (${filteredCount})</span>
            </label>
          `
              : ""
          }
          <select id="dealer-sort-select" class="select" style="width:auto;">
            <option value="rank" ${tableSort === "rank" ? "selected" : ""}>Sort: Best Overall Score</option>
            <option value="cost_asc" ${tableSort === "cost_asc" ? "selected" : ""}>Sort: Lowest Landed Cost</option>
            <option value="product_rating" ${tableSort === "product_rating" ? "selected" : ""}>Sort: Product Rating (Bayesian)</option>
            <option value="dealer_rating" ${tableSort === "dealer_rating" ? "selected" : ""}>Sort: Dealer Trust Score</option>
            <option value="delivery" ${tableSort === "delivery" ? "selected" : ""}>Sort: Fastest Delivery</option>
          </select>
        </div>
      </div>

      <div class="table-scroll">
        <table class="dealer-table">
          <thead>
            <tr>
              <th>Rank &amp; Highlights</th>
              <th>Site &amp; Dealer</th>
              <th>Cost Breakdown</th>
              <th>Reviews &amp; Seller Trust</th>
              <th>Deliverability &amp; Policy</th>
              <th>Score (Cost / Review / Total)</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            ${
              rows.length
                ? rows
                    .map((item) => {
                      const o = item.offer;
                      const isWinner = item.rank === 1 && !item.filtered_out;
                      const isPinned = pinnedSet.has(o.id);
                      const eta = item.location_adjusted_delivery_days ?? o.delivery_days;
                      const shippingTotal = o.shipping_fee + (item.location_shipping_surcharge || 0);

                      return `
                  <tr class="${isWinner ? "is-winner" : ""} ${item.filtered_out ? "is-filtered" : ""}">
                    <td>
                      <div class="mono" style="font-weight:800;font-size:14px;">
                        ${item.filtered_out ? "Excluded" : `#${item.rank}`}
                      </div>
                      <div style="display:flex;flex-direction:column;gap:4px;margin-top:4px;align-items:flex-start;">
                        ${item.badges.map(_offerBadge).join("")}
                        ${_sourceBadge(o.source_mode)}
                        ${
                          item.filtered_out
                            ? `<span class="pill pill-danger">${escapeHtml(item.filter_reason)}</span>`
                            : ""
                        }
                      </div>
                    </td>

                    <td>
                      <div style="font-weight:700;">${escapeHtml(o.site_name)}</div>
                      <div style="font-weight:600;margin-top:2px;">${escapeHtml(o.dealer_name)}</div>
                      <div style="margin-top:4px;display:flex;gap:4px;flex-wrap:wrap;">
                        <span class="pill pill-neutral">${escapeHtml(o.fulfillment_badge)}</span>
                        ${o.brand ? `<span class="pill pill-info">${escapeHtml(o.brand)}</span>` : ""}
                      </div>
                      <div class="small muted" style="margin-top:4px;">${escapeHtml(o.product_title)}</div>
                      ${o.notes ? `<div class="small muted" style="margin-top:2px;">${escapeHtml(o.notes)}</div>` : ""}
                    </td>

                    <td>
                      <div class="mono" style="font-size:16px;font-weight:800;">
                        ${formatMoney(item.effective_unit_cost, currency)}
                      </div>
                      <div class="small muted">
                        Listed ${formatMoney(o.listed_price, currency)}
                        ${shippingTotal > 0 ? ` + ${formatMoney(shippingTotal, currency)} ship` : " · Free ship"}
                        ${o.bank_discount > 0 ? ` − ${formatMoney(o.bank_discount, currency)} bank` : ""}
                      </div>
                      <div class="small" style="color:var(--success);font-weight:600;">
                        Saves ${formatMoney(item.savings_vs_mrp, currency)} (${item.savings_pct_vs_mrp}% off MRP)
                      </div>
                      ${
                        o.bank_offer_text
                          ? `<div class="small muted">${escapeHtml(o.bank_offer_text)}</div>`
                          : ""
                      }
                    </td>

                    <td>
                      <div>
                        <strong>${o.product_rating.toFixed(1)}★</strong>
                        <span class="small muted">(${o.product_review_count.toLocaleString()} reviews)</span>
                      </div>
                      <div class="small muted">Bayesian Prod: ${item.bayesian_product_rating.toFixed(2)}★</div>
                      <div style="margin-top:4px;">
                        Seller: <strong>${o.dealer_rating.toFixed(1)}★</strong>
                        <span class="small muted">(${o.dealer_review_count.toLocaleString()})</span>
                      </div>
                    </td>

                    <td>
                      <div>
                        ${
                          item.is_deliverable
                            ? `<span class="pill pill-success">✓ Deliverable · ${escapeHtml(
                                formatEta(eta)
                              )}</span>`
                            : `<span class="pill pill-danger">✕ Not Deliverable</span>`
                        }
                      </div>
                      <div class="small muted" style="margin-top:4px;">
                        ${escapeHtml(item.delivery_status_label)}
                      </div>
                      <div class="small muted" style="margin-top:3px;">
                        ${o.return_days > 0 ? `${o.return_days}d return` : "No return"} · ${
                        o.warranty_months
                      }m warranty · ${item.cod_available_at_location ? "COD OK" : "No COD"}
                      </div>
                    </td>

                    <td>
                      <div class="score-bar-group">
                        <div class="score-bar-row">
                          <span style="width:42px;">Cost</span>
                          <div class="score-track"><div class="score-fill" style="width:${item.cost_score}%"></div></div>
                          <span class="mono" style="width:32px;text-align:right;">${Math.round(item.cost_score)}</span>
                        </div>
                        <div class="score-bar-row">
                          <span style="width:42px;">Review</span>
                          <div class="score-track"><div class="score-fill review" style="width:${item.review_trust_score}%"></div></div>
                          <span class="mono" style="width:32px;text-align:right;">${Math.round(item.review_trust_score)}</span>
                        </div>
                        <div class="score-bar-row" style="font-weight:700;">
                          <span style="width:42px;">Total</span>
                          <div class="score-track"><div class="score-fill total" style="width:${item.total_score}%"></div></div>
                          <span class="mono" style="width:32px;text-align:right;">${item.total_score.toFixed(1)}</span>
                        </div>
                      </div>
                    </td>

                    <td>
                      <div style="display:flex;flex-direction:column;gap:6px;">
                        <button class="btn btn-sm ${isPinned ? "btn-primary" : "btn-secondary"} btn-pin-offer" type="button" data-offer-id="${escapeHtml(
                          o.id
                        )}">
                          ${isPinned ? "Pinned ✓" : "Pin Compare"}
                        </button>
                        ${
                          o.product_url
                            ? `<a class="btn btn-sm btn-ghost" href="${escapeHtml(
                                o.product_url
                              )}" target="_blank" rel="noopener noreferrer">Open Site ↗</a>`
                            : ""
                        }
                        ${
                          o.source_mode === "manual"
                            ? `<button class="btn btn-danger-ghost btn-del-manual" type="button" data-offer-id="${escapeHtml(
                                o.id
                              )}">Delete Quote</button>`
                            : ""
                        }
                      </div>
                    </td>
                  </tr>
                `;
                    })
                    .join("")
                : `<tr><td colspan="7" class="muted" style="text-align:center;padding:24px;">No dealers match this site or filter criteria. Try enabling "Show excluded" or selecting more websites.</td></tr>`
            }
          </tbody>
        </table>
      </div>
    </div>
  `;

  container.innerHTML = siteCardsHtml + tableHtml;

  container.querySelectorAll("[data-site-filter]").forEach((card) => {
    card.addEventListener("click", () => {
      const sid = card.dataset.siteFilter;
      handlers.onSiteFilterChange(tableSiteFilter === sid ? "all" : sid);
    });
  });

  container.querySelectorAll("[data-chip-site]").forEach((chip) => {
    chip.addEventListener("click", () => handlers.onSiteFilterChange(chip.dataset.chipSite));
  });

  container.querySelector("#dealer-sort-select").addEventListener("change", (e) => {
    handlers.onSortChange(e.target.value);
  });

  const chkFiltered = container.querySelector("#chk-show-filtered");
  if (chkFiltered) {
    chkFiltered.addEventListener("change", (e) => handlers.onToggleShowFiltered(e.target.checked));
  }

  container.querySelectorAll(".btn-pin-offer").forEach((btn) => {
    btn.addEventListener("click", () => handlers.onTogglePin(btn.dataset.offerId));
  });

  container.querySelectorAll(".btn-del-manual").forEach((btn) => {
    btn.addEventListener("click", () => handlers.onDeleteManualOffer(btn.dataset.offerId));
  });
}
