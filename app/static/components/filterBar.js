export function renderFilterBar(container, state, handlers) {
  const { weights, filters } = state;
  const costPct = Math.round(weights.cost_weight * 100);
  const reviewPct = 100 - costPct;
  const prodSplitPct = Math.round(weights.product_vs_dealer_split * 100);

  const activePreset =
    costPct === 50 ? "balanced" : costPct === 80 ? "budget" : costPct === 20 ? "trust" : "custom";

  container.innerHTML = `
    <div class="panel-header">
      <h2 class="panel-title"><span class="step-num">3</span> Ranking &amp; Filters</h2>
      <span class="pill pill-info">${costPct}% Cost / ${reviewPct}% Review</span>
    </div>

    <div class="preset-row">
      <button class="preset-btn ${activePreset === "balanced" ? "active" : ""}" data-preset="balanced" type="button">Balanced</button>
      <button class="preset-btn ${activePreset === "budget" ? "active" : ""}" data-preset="budget" type="button">Lowest Cost</button>
      <button class="preset-btn ${activePreset === "trust" ? "active" : ""}" data-preset="trust" type="button">Best Reviews</button>
    </div>

    <div>
      <div class="slider-header">
        <span>Cost Priority (${costPct}%)</span>
        <span>Review &amp; Trust (${reviewPct}%)</span>
      </div>
      <input id="weight-cost-slider" class="range-input" type="range" min="0" max="100" step="5" value="${costPct}" />
    </div>

    <div style="margin-top:10px;">
      <div class="slider-header">
        <span>Product Rating (${prodSplitPct}%)</span>
        <span>Seller Trust (${100 - prodSplitPct}%)</span>
      </div>
      <input id="weight-split-slider" class="range-input" type="range" min="20" max="90" step="5" value="${prodSplitPct}" />
    </div>

    <div class="divider"></div>

    <div class="form-grid-2">
      <div>
        <label class="field-label" for="filter-min-rating">Min Product Rating</label>
        <select id="filter-min-rating" class="select">
          <option value="0" ${filters.min_product_rating === 0 ? "selected" : ""}>Any rating</option>
          <option value="3.8" ${filters.min_product_rating === 3.8 ? "selected" : ""}>3.8★ &amp; up</option>
          <option value="4.2" ${filters.min_product_rating === 4.2 ? "selected" : ""}>4.2★ &amp; up</option>
          <option value="4.5" ${filters.min_product_rating === 4.5 ? "selected" : ""}>4.5★ &amp; up</option>
        </select>
      </div>
      <div>
        <label class="field-label" for="filter-max-eta">Max Delivery ETA</label>
        <select id="filter-max-eta" class="select">
          <option value="" ${filters.max_delivery_days == null ? "selected" : ""}>Any speed</option>
          <option value="1" ${filters.max_delivery_days === 1 ? "selected" : ""}>1 day (Express)</option>
          <option value="2" ${filters.max_delivery_days === 2 ? "selected" : ""}>Within 2 days</option>
          <option value="4" ${filters.max_delivery_days === 4 ? "selected" : ""}>Within 4 days</option>
        </select>
      </div>
    </div>

    <div class="toggle-list">
      <label class="toggle-row">
        <span>Deliverable to my location only</span>
        <input id="flt-deliverable" type="checkbox" ${filters.deliverable_only ? "checked" : ""} />
      </label>
      <label class="toggle-row">
        <span>In-stock listings only</span>
        <input id="flt-instock" type="checkbox" ${filters.in_stock_only ? "checked" : ""} />
      </label>
      <label class="toggle-row">
        <span>Platform-assured / Official stores only</span>
        <input id="flt-assured" type="checkbox" ${filters.assured_only ? "checked" : ""} />
      </label>
      <label class="toggle-row">
        <span>Apply instant bank / card offers</span>
        <input id="flt-bank" type="checkbox" ${weights.apply_bank_discount ? "checked" : ""} />
      </label>
    </div>
  `;

  container.querySelectorAll(".preset-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const p = btn.dataset.preset;
      const cw = p === "budget" ? 0.8 : p === "trust" ? 0.2 : 0.5;
      handlers.onWeightsChange({ ...weights, cost_weight: cw, review_weight: +(1 - cw).toFixed(2) });
    });
  });

  container.querySelector("#weight-cost-slider").addEventListener("input", (e) => {
    const cw = Number(e.target.value) / 100;
    handlers.onWeightsChange({ ...weights, cost_weight: cw, review_weight: +(1 - cw).toFixed(2) });
  });

  container.querySelector("#weight-split-slider").addEventListener("input", (e) => {
    const sp = Number(e.target.value) / 100;
    handlers.onWeightsChange({ ...weights, product_vs_dealer_split: sp });
  });

  container.querySelector("#flt-bank").addEventListener("change", (e) => {
    handlers.onWeightsChange({ ...weights, apply_bank_discount: e.target.checked });
  });

  container.querySelector("#filter-min-rating").addEventListener("change", (e) => {
    handlers.onFiltersChange({ ...filters, min_product_rating: Number(e.target.value) });
  });

  container.querySelector("#filter-max-eta").addEventListener("change", (e) => {
    const v = e.target.value;
    handlers.onFiltersChange({ ...filters, max_delivery_days: v ? Number(v) : null });
  });

  container.querySelector("#flt-deliverable").addEventListener("change", (e) => {
    handlers.onFiltersChange({ ...filters, deliverable_only: e.target.checked });
  });

  container.querySelector("#flt-instock").addEventListener("change", (e) => {
    handlers.onFiltersChange({ ...filters, in_stock_only: e.target.checked });
  });

  container.querySelector("#flt-assured").addEventListener("change", (e) => {
    handlers.onFiltersChange({ ...filters, assured_only: e.target.checked });
  });
}
