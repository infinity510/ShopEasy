import { escapeHtml, formatEta, formatMoney, renderSiteMonogram } from "../utils.js";

export function renderDealerMatrix(container, productComp, state, handlers) {
  const {
    sites,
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
    }" data-chip-site="all" type="button">All Stores (${productComp.eligible_offers})</button>`,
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

  const dealStripsHtml = `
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

    <div class="deal-strip-list">
      ${
        rows.length
          ? rows
              .map((item) => {
                const o = item.offer;
                const isWinner = item.rank === 1 && !item.filtered_out;
                const isPinned = pinnedSet.has(o.id);
                const eta = item.location_adjusted_delivery_days ?? o.delivery_days;

                return `
              <div class="deal-strip ${isWinner ? "is-winner" : ""} ${
                  item.filtered_out ? "is-filtered" : ""
                }" data-open-offer="${escapeHtml(o.id)}" role="button" tabindex="0">
                <div class="deal-strip-main">
                  <span class="mono small muted" style="font-weight:800;width:24px;text-align:center;">
                    ${item.filtered_out ? "—" : `#${item.rank}`}
                  </span>
                  ${renderSiteMonogram(o.site_id, o.site_name, sites, true)}
                  <div style="min-width:0;flex:1;">
                    <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                      <strong style="font-size:13px;">${escapeHtml(o.site_name)}</strong>
                      <span class="small muted">· ${escapeHtml(o.dealer_name)}</span>
                      <span class="pill pill-neutral">${escapeHtml(o.fulfillment_badge)}</span>
                      ${
                        item.filtered_out
                          ? `<span class="pill pill-danger">${escapeHtml(item.filter_reason)}</span>`
                          : ""
                      }
                    </div>
                    <div class="small muted" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:2px;">
                      ${escapeHtml(o.product_title)}
                    </div>
                  </div>
                </div>

                <div class="deal-strip-meta">
                  <div style="text-align:right;min-width:86px;">
                    <div class="small">
                      <strong>${o.product_rating.toFixed(1)}★</strong>
                      <span class="muted">(${o.product_review_count.toLocaleString()})</span>
                    </div>
                    <div class="small" style="color:${item.is_deliverable ? "var(--success)" : "var(--danger)"};font-weight:600;">
                      ${item.is_deliverable ? `✓ ${escapeHtml(formatEta(eta))}` : "✕ Unavailable"}
                    </div>
                  </div>

                  <div style="text-align:right;min-width:96px;">
                    <div class="mono" style="font-size:16px;font-weight:800;line-height:1.1;">
                      ${formatMoney(item.effective_unit_cost, currency)}
                    </div>
                    <div class="small" style="color:${o.bank_discount > 0 ? "var(--success)" : "var(--text-subtle)"};">
                      ${
                        o.bank_discount > 0
                          ? `−${formatMoney(o.bank_discount, currency)} bank`
                          : `${item.savings_pct_vs_mrp}% off MRP`
                      }
                    </div>
                  </div>

                  <div class="deal-strip-right">
                    <button class="btn btn-sm ${
                      isPinned ? "btn-primary" : "btn-secondary"
                    } btn-pin-offer" type="button" data-offer-id="${escapeHtml(o.id)}">
                      ${isPinned ? "Pinned" : "Pin"}
                    </button>
                    ${
                      o.source_mode === "manual"
                        ? `<button class="btn btn-danger-ghost btn-del-manual" type="button" data-offer-id="${escapeHtml(
                            o.id
                          )}" title="Remove quote">✕</button>`
                        : ""
                    }
                    <span class="small" style="color:var(--primary);font-weight:700;">Details →</span>
                  </div>
                </div>
              </div>
            `;
              })
              .join("")
          : `<div class="muted" style="text-align:center;padding:24px;">No sellers match this filter. Try enabling "Show excluded" or resetting filters.</div>`
      }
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
            All Sellers (${productComp.offers.length})
          </button>
          <button class="view-tab-btn ${matrixViewTab === "sites" ? "active" : ""}" data-matrix-tab="sites" type="button">
            Compare Websites (${productComp.site_summaries.length})
          </button>
        </div>
        <span class="small muted">${
          matrixViewTab === "sites"
            ? "Click any store card to filter its sellers"
            : "Click any row for full discounts &amp; details · Pin 2–4 to compare"
        }</span>
      </div>

      ${matrixViewTab === "sites" ? sitesGridHtml : dealStripsHtml}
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
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      handlers.onTogglePin(btn.dataset.offerId);
    });
  });

  container.querySelectorAll(".btn-del-manual").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      handlers.onDeleteManualOffer(btn.dataset.offerId);
    });
  });

  container.querySelectorAll("[data-open-offer]").forEach((strip) => {
    const open = () => handlers.onOpenOffer(strip.dataset.openOffer);
    strip.addEventListener("click", open);
    strip.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        open();
      }
    });
  });
}
