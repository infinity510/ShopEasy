import { escapeHtml, formatMoney } from "../utils.js";

export function renderBasketOptimizer(strategies, currency, locationLabel, isExpanded = false) {
  if (!strategies || !strategies.length) return "";
  const rec = strategies[0];
  const sitesText = Object.entries(rec.site_breakdown || {})
    .map(([site, count]) => `${site} ×${count}`)
    .join(", ");

  return `
    <div>
      <div class="basket-strip">
        <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
          <span class="pill pill-success">Best Multi-Item Plan</span>
          <strong class="mono" style="font-size:17px;">${formatMoney(rec.total_cost, currency)}</strong>
          <span class="small">
            via <strong>${escapeHtml(sitesText || "Selected Sites")}</strong> · Saves <strong style="color:var(--success)">${formatMoney(
    rec.total_savings_vs_mrp,
    currency
  )}</strong> vs MRP
          </span>
        </div>
        <button id="btn-toggle-basket-details" class="btn btn-secondary btn-sm" type="button">
          ${isExpanded ? "Hide Cart Plans ▴" : "Compare Cart Plans ▾"}
        </button>
      </div>

      ${
        isExpanded
          ? `
        <div class="panel" style="margin-top:10px;">
          <div class="panel-header">
            <div>
              <h3 class="panel-title">Split-Cart vs Single-Site Plans</h3>
              <p class="small muted" style="margin:2px 0 0;">For ${escapeHtml(locationLabel || "All India")}</p>
            </div>
          </div>
          <div class="strategies-grid">
            ${strategies
              .map((s) => {
                const isRec = s.strategy_type === "split_optimal";
                const siteChips = Object.entries(s.site_breakdown || {})
                  .map(([site, count]) => `<span class="pill pill-neutral">${escapeHtml(site)} ×${count}</span>`)
                  .join("");
                return `
                <div class="strategy-card ${isRec ? "recommended" : ""}">
                  <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
                    <strong>${escapeHtml(s.strategy_name)}</strong>
                  </div>
                  <div class="strategy-cost mono">${formatMoney(s.total_cost, currency)}</div>
                  <div class="small muted">
                    Saves ${formatMoney(s.total_savings_vs_mrp, currency)} · Score ${s.avg_score}/100 · ${s.avg_product_rating}★
                  </div>
                  <div style="display:flex;flex-wrap:wrap;gap:4px;">${siteChips}</div>
                  <p class="small muted" style="margin:2px 0 0;">${escapeHtml(s.summary_note)}</p>
                </div>
              `;
              })
              .join("")}
          </div>
        </div>
      `
          : ""
      }
    </div>
  `;
}
