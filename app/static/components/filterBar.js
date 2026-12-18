import { escapeHtml, formatMoney } from "../utils.js";

const TIER_OPTIONS = [
  { id: "brand_official", label: "Brand Official" },
  { id: "platform_assured", label: "Prime / F-Assured" },
  { id: "verified_seller", label: "Verified Seller" },
  { id: "third_party", label: "Marketplace Seller" },
];

const REVIEW_PRESETS = [
  { label: "Any", value: 0 },
  { label: "50+", value: 50 },
  { label: "250+", value: 250 },
  { label: "1,000+", value: 1000 },
  { label: "5,000+", value: 5000 },
  { label: "10,000+", value: 10000 },
];

const RATING_RANGE_PRESETS = [
  { id: "any", label: "Any Rating", min: 0, max: 5 },
  { id: "4.5_5", label: "4.5★ – 5.0★", min: 4.5, max: 5 },
  { id: "4.0_4.5", label: "4.0★ – 4.5★", min: 4.0, max: 4.5 },
  { id: "4.0_up", label: "4.0★ & Up", min: 4.0, max: 5 },
  { id: "3.5_up", label: "3.5★ & Up", min: 3.5, max: 5 },
];

const SELLER_RATING_PRESETS = [
  { label: "Any", value: 0 },
  { label: "4.0★+", value: 4.0 },
  { label: "4.5★+", value: 4.5 },
  { label: "4.7★+", value: 4.7 },
];

function _buildPriceBrackets(minBound, maxBound, currency) {
  if (minBound == null || maxBound == null || maxBound <= minBound) {
    return [
      { id: "any", label: "Any Price", min: null, max: null },
      { id: "u15k", label: `Under ${formatMoney(15000, currency)}`, min: null, max: 15000 },
      { id: "15_50k", label: `${formatMoney(15000, currency)} – ${formatMoney(50000, currency)}`, min: 15000, max: 50000 },
      { id: "50k_up", label: `${formatMoney(50000, currency)}+`, min: 50000, max: null },
    ];
  }
  const span = maxBound - minBound;
  if (span < 1000) {
    return [{ id: "any", label: "Any Price", min: null, max: null }];
  }
  const step = span > 20000 ? 1000 : 500;
  const t1 = Math.round((minBound + span * 0.33) / step) * step;
  const t2 = Math.round((minBound + span * 0.67) / step) * step;
  if (t1 <= minBound || t2 <= t1) {
    return [{ id: "any", label: "Any Price", min: null, max: null }];
  }
  return [
    { id: "any", label: "Any Price", min: null, max: null },
    { id: "low", label: `Up to ${formatMoney(t1, currency)}`, min: null, max: t1 },
    { id: "mid", label: `${formatMoney(t1, currency)} – ${formatMoney(t2, currency)}`, min: t1, max: t2 },
    { id: "high", label: `${formatMoney(t2, currency)}+`, min: t2, max: null },
  ];
}

function _countActiveFilters(f) {
  let count = 0;
  if (f.min_price != null || f.max_price != null) count++;
  if (f.min_product_rating > 0 || f.max_product_rating < 5) count++;
  if (f.min_dealer_rating > 0) count++;
  if (f.min_product_reviews > 0) count++;
  if (f.selected_brands && f.selected_brands.length) count++;
  if (f.fulfillment_tiers && f.fulfillment_tiers.length) count++;
  if (f.assured_only) count++;
  if (f.cod_only) count++;
  if (!f.include_demo) count++;
  if (f.use_browser_engine === false) count++;
  if (!f.deliverable_only) count++;
  if (!f.in_stock_only) count++;
  if (f.max_delivery_days != null) count++;
  return count;
}

export function renderFilterBar(container, state, handlers) {
  const { weights, filters, comparison, currency, showFiltersDrawer, showCustomPrice, isComparing } = state;
  const costPct = Math.round(weights.cost_weight * 100);
  const reviewPct = 100 - costPct;
  const activePreset =
    costPct === 50 ? "balanced" : costPct === 80 ? "budget" : costPct === 20 ? "trust" : "custom";
  const activeFilterCount = _countActiveFilters(filters);

  const brandSet = new Set();
  let minBound = null;
  let maxBound = null;
  if (comparison && comparison.products) {
    for (const p of comparison.products) {
      for (const b of p.available_brands || []) brandSet.add(b);
      if (p.price_range && p.price_range.min != null) {
        minBound = minBound == null ? p.price_range.min : Math.min(minBound, p.price_range.min);
        maxBound = maxBound == null ? p.price_range.max : Math.max(maxBound, p.price_range.max);
      }
    }
  }
  for (const b of filters.selected_brands || []) brandSet.add(b);
  const brands = Array.from(brandSet).sort();
  const selectedBrandSet = new Set((filters.selected_brands || []).map((b) => b.toLowerCase()));
  const selectedTierSet = new Set(filters.fulfillment_tiers || []);
  const priceBrackets = _buildPriceBrackets(minBound, maxBound, currency);

  const matchesPrice = (b) =>
    (filters.min_price ?? null) === b.min && (filters.max_price ?? null) === b.max;
  const matchesRating = (r) =>
    filters.min_product_rating === r.min && filters.max_product_rating === r.max;

  container.innerHTML = `
    <div class="toolbar-card">
      <div class="priority-bar">
        <div class="priority-pills">
          <span class="small" style="font-weight:700;margin-right:4px;">Prioritize:</span>
          <button class="preset-btn ${activePreset === "balanced" ? "active" : ""}" data-preset="balanced" type="button">Balanced</button>
          <button class="preset-btn ${activePreset === "budget" ? "active" : ""}" data-preset="budget" type="button">Lowest Cost</button>
          <button class="preset-btn ${activePreset === "trust" ? "active" : ""}" data-preset="trust" type="button">Best Reviews</button>
        </div>

        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
          <button
            id="btn-refresh-live-prices"
            class="btn btn-secondary btn-sm"
            type="button"
            ${isComparing ? "disabled" : ""}
            title="Reload prices dynamically from live store webpages &amp; search"
          >
            ${
              isComparing
                ? `<span class="btn-spinner" aria-hidden="true"></span>Refreshing Live...`
                : "↻ Refresh Live Prices"
            }
          </button>
          <button
            id="btn-toggle-live-only"
            class="btn ${!filters.include_demo ? "btn-primary" : "btn-secondary"} btn-sm"
            type="button"
            title="Show only real-time & store-indexed prices (hide static catalog estimates)"
          >
            ${!filters.include_demo ? "✓ Live Prices Only" : "Live Prices Only"}
          </button>
          <button id="btn-toggle-filters" class="btn ${showFiltersDrawer ? "btn-primary" : "btn-secondary"} btn-sm" type="button">
            Filters${activeFilterCount ? ` (${activeFilterCount})` : ""} ${showFiltersDrawer ? "▴" : "▾"}
          </button>
          ${
            activeFilterCount > 0
              ? `<button id="btn-clear-filters-quick" class="btn btn-ghost btn-sm" type="button">Reset</button>`
              : ""
          }
        </div>
      </div>

      ${
        showFiltersDrawer
          ? `
        <div class="grouped-filter-menu">
          <!-- Group 1: Price Range -->
          <div class="filter-group-box">
            <div class="filter-group-title">
              <span>1. Price Range</span>
              ${minBound != null ? `<span class="mono">${formatMoney(minBound, currency)}–${formatMoney(maxBound, currency)}</span>` : ""}
            </div>
            <div class="selectable-chips">
              ${priceBrackets
                .map(
                  (b) => `
                <button class="select-pill price-bracket-pill ${matchesPrice(b) && !showCustomPrice ? "active" : ""}"
                  type="button" data-min="${b.min ?? ""}" data-max="${b.max ?? ""}">
                  ${escapeHtml(b.label)}
                </button>
              `
                )
                .join("")}
              <button id="btn-toggle-custom-price" class="select-pill ${showCustomPrice ? "active" : ""}" type="button">
                Custom...
              </button>
            </div>
            ${
              showCustomPrice
                ? `
              <div class="form-grid-2" style="margin-top:4px;">
                <input id="filter-min-price" class="input" type="number" min="0" placeholder="Min price" value="${
                  filters.min_price != null ? escapeHtml(filters.min_price) : ""
                }" />
                <input id="filter-max-price" class="input" type="number" min="0" placeholder="Max price" value="${
                  filters.max_price != null ? escapeHtml(filters.max_price) : ""
                }" />
              </div>
            `
                : ""
            }
          </div>

          <!-- Group 2: Rating Range -->
          <div class="filter-group-box">
            <div class="filter-group-title"><span>2. Product &amp; Seller Rating</span></div>
            <div class="selectable-chips">
              ${RATING_RANGE_PRESETS.map(
                (r) => `
                <button class="select-pill rating-pill ${matchesRating(r) ? "active" : ""}"
                  type="button" data-rmin="${r.min}" data-rmax="${r.max}">
                  ${escapeHtml(r.label)}
                </button>
              `
              ).join("")}
            </div>
            <div class="small muted" style="margin-top:2px;">Seller Rating:</div>
            <div class="selectable-chips">
              ${SELLER_RATING_PRESETS.map(
                (sr) => `
                <button class="select-pill seller-rating-pill ${
                  filters.min_dealer_rating === sr.value ? "active" : ""
                }" type="button" data-smin="${sr.value}">
                  ${escapeHtml(sr.label)}
                </button>
              `
              ).join("")}
            </div>
          </div>

          <!-- Group 3: Number of Reviews -->
          <div class="filter-group-box">
            <div class="filter-group-title"><span>3. Number of Reviews</span></div>
            <div class="selectable-chips">
              ${REVIEW_PRESETS.map(
                (rv) => `
                <button class="select-pill review-count-pill ${
                  filters.min_product_reviews === rv.value ? "active" : ""
                }" type="button" data-reviews="${rv.value}">
                  ${escapeHtml(rv.label)}
                </button>
              `
              ).join("")}
            </div>
          </div>

          <!-- Group 4: Brand -->
          <div class="filter-group-box">
            <div class="filter-group-title"><span>4. Brand</span></div>
            <div class="selectable-chips">
              <button id="btn-brand-all" class="select-pill ${
                selectedBrandSet.size === 0 ? "active" : ""
              }" type="button">All Brands</button>
              ${brands
                .map((brand) => {
                  const active = selectedBrandSet.has(brand.toLowerCase());
                  return `<button class="select-pill brand-chip ${
                    active ? "active" : ""
                  }" data-brand="${escapeHtml(brand)}" type="button">${escapeHtml(brand)}</button>`;
                })
                .join("")}
            </div>
          </div>

          <!-- Group 5: Prime / F-Assured & Seller Badges -->
          <div class="filter-group-box">
            <div class="filter-group-title"><span>5. Prime / F-Assured &amp; Seller Type</span></div>
            <div class="selectable-chips">
              <button id="btn-tier-all" class="select-pill ${
                selectedTierSet.size === 0 ? "active" : ""
              }" type="button">All Sellers</button>
              ${TIER_OPTIONS.map((t) => {
                const active = selectedTierSet.has(t.id);
                return `<button class="select-pill tier-chip ${
                  active ? "active" : ""
                }" data-tier-id="${t.id}" type="button">${escapeHtml(t.label)}</button>`;
              }).join("")}
            </div>
          </div>

          <!-- Group 6: Delivery & Checkout Options -->
          <div class="filter-group-box">
            <div class="filter-group-title">
              <span>6. Delivery &amp; Options</span>
              <span class="mono">${costPct}% Cost / ${reviewPct}% Review</span>
            </div>
            <div class="selectable-chips">
              <button id="chip-deliverable" class="select-pill ${
                filters.deliverable_only ? "active" : ""
              }" type="button">Deliverable Only</button>
              <button id="chip-instock" class="select-pill ${
                filters.in_stock_only ? "active" : ""
              }" type="button">In Stock</button>
              <button id="chip-cod" class="select-pill ${
                filters.cod_only ? "active" : ""
              }" type="button">COD Available</button>
              <button id="chip-fast" class="select-pill ${
                filters.max_delivery_days === 2 ? "active" : ""
              }" type="button">Fast (≤ 2d)</button>
              <button id="chip-bank" class="select-pill ${
                weights.apply_bank_discount ? "active" : ""
              }" type="button">Bank Offers</button>
              <button id="chip-waive-fee" class="select-pill ${
                weights.waive_small_order_fee ? "active" : ""
              }" type="button" title="Ignore ₹15–₹49 small-order fee (when cart reaches free-delivery threshold)">Free Delivery Cart (Waive ≤₹49 fee)</button>
              <button id="chip-live-only" class="select-pill ${
                !filters.include_demo ? "active" : ""
              }" type="button">Live Prices Only</button>
              <button id="chip-browser-engine" class="select-pill ${
                filters.use_browser_engine !== false ? "active" : ""
              }" type="button" title="Load accessible store webpages dynamically inside ShopEasy's Chromium engine">Dynamic Website Engine</button>
            </div>
            <div style="margin-top:4px;">
              <input id="weight-cost-slider" class="range-input" type="range" min="0" max="100" step="5" value="${costPct}" title="Adjust Cost vs Review priority" />
            </div>
          </div>
        </div>
      `
          : ""
      }
    </div>
  `;

  container.querySelectorAll(".preset-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const p = btn.dataset.preset;
      const cw = p === "budget" ? 0.8 : p === "trust" ? 0.2 : 0.5;
      handlers.onWeightsChange({ ...weights, cost_weight: cw, review_weight: +(1 - cw).toFixed(2) });
    });
  });

  container.querySelector("#btn-refresh-live-prices").addEventListener("click", () => {
    if (handlers.onRefreshLivePrices) handlers.onRefreshLivePrices();
  });
  container.querySelector("#btn-toggle-live-only").addEventListener("click", () => {
    handlers.onFiltersChange({ ...filters, include_demo: !filters.include_demo });
  });
  container.querySelector("#btn-toggle-filters").addEventListener("click", handlers.onToggleFiltersDrawer);
  const clearQuick = container.querySelector("#btn-clear-filters-quick");
  if (clearQuick) clearQuick.addEventListener("click", handlers.onResetFilters);

  if (!showFiltersDrawer) return;

  // Group 1: Price brackets & custom
  container.querySelectorAll(".price-bracket-pill").forEach((btn) => {
    btn.addEventListener("click", () => {
      const minP = btn.dataset.min ? Number(btn.dataset.min) : null;
      const maxP = btn.dataset.max ? Number(btn.dataset.max) : null;
      handlers.onSetCustomPriceOpen(false);
      handlers.onFiltersChange({ ...filters, min_price: minP, max_price: maxP });
    });
  });

  container.querySelector("#btn-toggle-custom-price").addEventListener("click", () => {
    handlers.onSetCustomPriceOpen(!showCustomPrice);
  });

  if (showCustomPrice) {
    const minEl = container.querySelector("#filter-min-price");
    const maxEl = container.querySelector("#filter-max-price");
    let pTimer = null;
    const onInput = () => {
      clearTimeout(pTimer);
      pTimer = setTimeout(() => {
        const minP = minEl.value.trim() ? Number(minEl.value) : null;
        const maxP = maxEl.value.trim() ? Number(maxEl.value) : null;
        handlers.onFiltersChange({ ...filters, min_price: minP, max_price: maxP }, true);
      }, 280);
    };
    minEl.addEventListener("input", onInput);
    maxEl.addEventListener("input", onInput);
  }

  // Group 2: Rating range & seller rating
  container.querySelectorAll(".rating-pill").forEach((btn) => {
    btn.addEventListener("click", () => {
      handlers.onFiltersChange({
        ...filters,
        min_product_rating: Number(btn.dataset.rmin),
        max_product_rating: Number(btn.dataset.rmax),
      });
    });
  });

  container.querySelectorAll(".seller-rating-pill").forEach((btn) => {
    btn.addEventListener("click", () => {
      handlers.onFiltersChange({ ...filters, min_dealer_rating: Number(btn.dataset.smin) });
    });
  });

  // Group 3: Number of reviews
  container.querySelectorAll(".review-count-pill").forEach((btn) => {
    btn.addEventListener("click", () => {
      handlers.onFiltersChange({ ...filters, min_product_reviews: Number(btn.dataset.reviews) });
    });
  });

  // Group 4: Brands
  container.querySelector("#btn-brand-all").addEventListener("click", () => {
    handlers.onFiltersChange({ ...filters, selected_brands: [] });
  });
  container.querySelectorAll(".brand-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      const b = chip.dataset.brand;
      const current = [...(filters.selected_brands || [])];
      const idx = current.findIndex((x) => x.toLowerCase() === b.toLowerCase());
      if (idx >= 0) current.splice(idx, 1);
      else current.push(b);
      handlers.onFiltersChange({ ...filters, selected_brands: current });
    });
  });

  // Group 5: Seller tiers
  container.querySelector("#btn-tier-all").addEventListener("click", () => {
    handlers.onFiltersChange({ ...filters, fulfillment_tiers: [] });
  });
  container.querySelectorAll(".tier-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      const tid = chip.dataset.tierId;
      const current = [...(filters.fulfillment_tiers || [])];
      const idx = current.indexOf(tid);
      if (idx >= 0) current.splice(idx, 1);
      else current.push(tid);
      handlers.onFiltersChange({ ...filters, fulfillment_tiers: current });
    });
  });

  // Group 6: Delivery & checkout selectables
  container.querySelector("#chip-deliverable").addEventListener("click", () => {
    handlers.onFiltersChange({ ...filters, deliverable_only: !filters.deliverable_only });
  });
  container.querySelector("#chip-instock").addEventListener("click", () => {
    handlers.onFiltersChange({ ...filters, in_stock_only: !filters.in_stock_only });
  });
  container.querySelector("#chip-cod").addEventListener("click", () => {
    handlers.onFiltersChange({ ...filters, cod_only: !filters.cod_only });
  });
  container.querySelector("#chip-fast").addEventListener("click", () => {
    handlers.onFiltersChange({
      ...filters,
      max_delivery_days: filters.max_delivery_days === 2 ? null : 2,
    });
  });
  container.querySelector("#chip-bank").addEventListener("click", () => {
    handlers.onWeightsChange({ ...weights, apply_bank_discount: !weights.apply_bank_discount });
  });
  container.querySelector("#chip-waive-fee").addEventListener("click", () => {
    handlers.onWeightsChange({ ...weights, waive_small_order_fee: !weights.waive_small_order_fee });
  });
  container.querySelector("#chip-live-only").addEventListener("click", () => {
    handlers.onFiltersChange({ ...filters, include_demo: !filters.include_demo });
  });
  container.querySelector("#chip-browser-engine").addEventListener("click", () => {
    handlers.onFiltersChange({ ...filters, use_browser_engine: !(filters.use_browser_engine !== false) });
  });
  container.querySelector("#weight-cost-slider").addEventListener("input", (e) => {
    const cw = Number(e.target.value) / 100;
    handlers.onWeightsChange({ ...weights, cost_weight: cw, review_weight: +(1 - cw).toFixed(2) });
  });
}
