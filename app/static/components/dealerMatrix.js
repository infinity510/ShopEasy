import { escapeHtml, formatEta, formatMoney } from "../utils.js";

function _sourceBadge(mode) {
  if (mode === "live_api") return `<span class="pill pill-info">Live</span>`;
  if (mode === "manual" || mode === "url_metadata") return `<span class="pill pill-accent">Custom</span>`;
  return "";
}

export function renderDealerMatrix(container, productComp, state, handlers) {
  const {
    currency,
    tableSiteFilter,
    tableSort,
    showFilteredOffers,
    pinnedOfferIds,
    matrixViewTab = "dealers",
  } = state;
  const pinnedSet = new Set(pinnedOfferIds);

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

  const filteredCount = productComp.offers.filter((o) => o.filtered_out).length;
  const sitesWithOffers = productComp.site_summaries.filter((s) => s.offer_count > 0);

  const siteFilterChips = [
    `<button class="chip-btn" style="${
      tableSiteFilter === "all" ? "border-color:var(--primary);color:var(--primary);" : ""
    }" data-chip-site="all" type="button">All Sites (${productComp.eligible_offers})</button>`,
    ...sitesWithOffers.map(
      (s) => `
      <button class="chip-btn" style="${
        tableSiteFilter === s.site_id ? "border-color:var(--primary);color:var(--primary);" : ""
      }" data-chip-site="${escapeHtml(s.site_id)}" type="button">
        ${escapeHtml(s.site_name)} (${s.offer_count})
      </button>
    `
    ),
  ].join("");

  const dealersTableHtml = `
    <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:10px;">
      <div class="sample-baskets">${siteFilterChips}</div>
      <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
        ${
          filteredCount > 0
            ? `
          <label class="toggle-row" style="gap:6px;">
            <input id="chk-show-filtered" type="checkbox" ${showFilteredOffers ? "checked" : ""} />
            <span>Show excluded (${filteredCount})</span>
          </label>
        `
            : ""
        }
        <select id="dealer-sort-select" class="select" style="width:auto;padding:6px 10px;font-size:12px;">
          <option value="rank" ${tableSort === "rank" ? "selected" : ""}>Sort: Best Overall</option>
          <option value="cost_asc" ${tableSort === "cost_asc" ? "selected" : ""}>Sort: Lowest Cost</option>
          <option value="product_rating" ${tableSort === "product_rating" ? "selected" : ""}>Sort: Product Rating</option>
          <option value="dealer_rating" ${tableSort === "dealer_rating" ? "selected" : ""}>Sort: Seller Rating</option>
          <option value="delivery" ${tableSort === "delivery" ? "selected" : ""}>Sort: Fastest Delivery</option>
        </select>
      </div>
    </div>

    <div class="table-scroll">
      <table class="dealer-table">
        <thead>
          <tr>
            <th>Site &amp; Dealer</th>
            <th>Landed Cost</th>
            <th>Reviews &amp; Trust</th>
            <th>Delivery</th>
            <th>Score &amp; Actions</th>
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

                    return `
                <tr class="${isWinner ? "is-winner" : ""} ${item.filtered_out ? "is-filtered" : ""}">
                  <td>
                    <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                      <span class="mono" style="font-weight:800;">${
                        item.filtered_out ? "—" : `#${item.rank}`
                      }</span>
                      <strong>${escapeHtml(o.site_name)}</strong>
                      <span class="muted">·</span>
                      <strong>${escapeHtml(o.dealer_name)}</strong>
                      ${isWinner ? `<span class="pill pill-success">🏆 Best</span>` : ""}
                      ${_sourceBadge(o.source_mode)}
                    </div>
                    <div style="margin-top:4px;display:flex;gap:5px;flex-wrap:wrap;align-items:center;">
                      <span class="pill pill-neutral">${escapeHtml(o.fulfillment_badge)}</span>
                      ${o.brand ? `<span class="pill pill-info">${escapeHtml(o.brand)}</span>` : ""}
                      ${
                        item.filtered_out
                          ? `<span class="pill pill-danger">${escapeHtml(item.filter_reason)}</span>`
                          : ""
                      }
                    </div>
                    <div class="small muted" style="margin-top:3px;">${escapeHtml(o.product_title)}</div>
                  </td>

                  <td>
                    <div class="mono" style="font-size:16px;font-weight:800;">
                      ${formatMoney(item.effective_unit_cost, currency)}
                    </div>
                    <div class="small muted">
                      MRP ${formatMoney(o.mrp, currency)} (${item.savings_pct_vs_mrp}% off)
                    </div>
                    ${
                      o.bank_discount > 0
                        ? `<div class="small" style="color:var(--success);">−${formatMoney(
                            o.bank_discount,
                            currency
                          )} bank offer</div>`
                        : ""
                    }
                  </td>

                  <td>
                    <div>
                      <strong>${o.product_rating.toFixed(1)}★</strong>
                      <span class="small muted">(${o.product_review_count.toLocaleString()})</span>
                    </div>
                    <div class="small muted">Seller: ${o.dealer_rating.toFixed(1)}★</div>
                  </td>

                  <td>
                    ${
                      item.is_deliverable
                        ? `<span class="pill pill-success">✓ ${escapeHtml(formatEta(eta))}</span>`
                        : `<span class="pill pill-danger">✕ Unavailable</span>`
                    }
                    <div class="small muted" style="margin-top:4px;">
                      ${o.return_days}d return · ${item.cod_available_at_location ? "COD" : "No COD"}
                    </div>
                  </td>

                  <td>
                    <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                      <span class="pill pill-neutral mono">${item.total_score.toFixed(1)}/100</span>
                      <button class="btn btn-sm ${
                        isPinned ? "btn-primary" : "btn-secondary"
                      } btn-pin-offer" type="button" data-offer-id="${escapeHtml(o.id)}">
                        ${isPinned ? "Pinned" : "Pin"}
                      </button>
                      ${
                        o.product_url
                          ? `<a class="btn btn-sm btn-ghost" href="${escapeHtml(
                              o.product_url
                            )}" target="_blank" rel="noopener noreferrer">Visit ↗</a>`
                          : ""
                      }
                      ${
                        o.source_mode === "manual"
                          ? `<button class="btn btn-danger-ghost btn-del-manual" type="button" data-offer-id="${escapeHtml(
                              o.id
                            )}">✕</button>`
                          : ""
                      }
                    </div>
                  </td>
                </tr>
              `;
                  })
                  .join("")
              : `<tr><td colspan="5" class="muted" style="text-align:center;padding:24px;">No dealers match this filter. Try toggling "Show excluded" or resetting filters.</td></tr>`
          }
        </tbody>
      </table>
    </div>
  `;

  const sitesGridHtml = `
    <div class="site-summary-grid">
      ${productComp.site_summaries
        .map((site) => {
          const hasEligible = site.min_effective_cost != null;
          return `
          <div class="site-summary-card ${site.is_best_site ? "best-site" : ""}" data-site-filter="${escapeHtml(
            site.site_id
          )}">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
              <strong>${escapeHtml(site.site_name)}</strong>
              ${
                site.is_best_site
                  ? `<span class="pill pill-success">Top Site</span>`
                  : `<span class="pill pill-neutral">${site.offer_count}</span>`
              }
            </div>
            ${
              hasEligible
                ? `
              <div class="mono" style="font-size:16px;font-weight:800;margin-top:6px;">
                ${formatMoney(site.min_effective_cost, currency)}
              </div>
              <div class="small muted" style="margin-top:3px;">
                ${escapeHtml(site.best_dealer_name)} · ${escapeHtml(
                    formatEta(site.fastest_delivery_days)
                  )}
              </div>
            `
                : `<div class="small muted" style="margin-top:6px;">No deliverable listings</div>`
            }
          </div>
        `;
        })
        .join("")}
    </div>
  `;

  container.innerHTML = `
    <div class="panel">
      <div class="panel-header">
        <div class="view-tabs" role="tablist">
          <button class="view-tab-btn ${matrixViewTab === "dealers" ? "active" : ""}" data-matrix-tab="dealers" type="button">
            All Dealers (${productComp.offers.length})
          </button>
          <button class="view-tab-btn ${matrixViewTab === "sites" ? "active" : ""}" data-matrix-tab="sites" type="button">
            Compare Websites (${productComp.site_summaries.length})
          </button>
        </div>
        <span class="small muted">${
          matrixViewTab === "sites" ? "Click any website to view its dealers" : "Pin 2–4 dealers to compare side-by-side"
        }</span>
      </div>

      ${matrixViewTab === "sites" ? sitesGridHtml : dealersTableHtml}
    </div>
  `;

  container.querySelectorAll("[data-matrix-tab]").forEach((btn) => {
    btn.addEventListener("click", () => handlers.onMatrixTabChange(btn.dataset.matrixTab));
  });

  container.querySelectorAll("[data-site-filter]").forEach((card) => {
    card.addEventListener("click", () => {
      handlers.onSiteFilterChange(card.dataset.siteFilter, true);
    });
  });

  container.querySelectorAll("[data-chip-site]").forEach((chip) => {
    chip.addEventListener("click", () => handlers.onSiteFilterChange(chip.dataset.chipSite, false));
  });

  const sortSel = container.querySelector("#dealer-sort-select");
  if (sortSel) {
    sortSel.addEventListener("change", (e) => handlers.onSortChange(e.target.value));
  }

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
