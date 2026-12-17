import { escapeHtml, formatMoney } from "../utils.js";

export function renderBasketOptimizer(strategies, currency, locationLabel) {
  if (!strategies || !strategies.length) return "";

  return `
    <section class="panel">
      <div class="panel-header">
        <div>
          <h2 class="panel-title">Purchase Strategy Summary</h2>
          <p class="small muted" style="margin:2px 0 0;">
            Optimized across deliverable offers for: <strong>${escapeHtml(locationLabel || "All India")}</strong>
          </p>
        </div>
        <span class="pill pill-info">${strategies.length} Strategies Evaluated</span>
      </div>

      <div class="strategies-grid">
        ${strategies
          .map((s) => {
            const isRec = s.strategy_type === "split_optimal";
            const siteChips = Object.entries(s.site_breakdown || {})
              .map(
                ([site, count]) =>
                  `<span class="pill pill-neutral">${escapeHtml(site)} ×${count}</span>`
              )
              .join("");

            return `
            <div class="strategy-card ${isRec ? "recommended" : ""}">
              <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;">
                <strong>${escapeHtml(s.strategy_name)}</strong>
                ${isRec ? `<span class="pill pill-success">Recommended</span>` : ""}
              </div>

              <div class="strategy-cost mono">${formatMoney(s.total_cost, currency)}</div>
              <div class="small muted">
                Saves <strong style="color:var(--success)">${formatMoney(
                  s.total_savings_vs_mrp,
                  currency
                )}</strong> vs MRP · Avg Score <strong>${s.avg_score}/100</strong>
              </div>
              <div class="small muted">
                Avg Rating: <strong>${s.avg_product_rating}★</strong> · Seller Trust: <strong>${
              s.avg_dealer_rating
            }★</strong>
              </div>

              <p class="small" style="margin:2px 0 4px;">${escapeHtml(s.summary_note)}</p>

              <div style="display:flex;flex-wrap:wrap;gap:5px;">
                ${siteChips || `<span class="pill pill-warning">No eligible items</span>`}
              </div>

              ${
                s.missing_products && s.missing_products.length
                  ? `<div class="small" style="color:var(--danger);">Missing / Undeliverable: ${escapeHtml(
                      s.missing_products.join(", ")
                    )}</div>`
                  : ""
              }

              ${
                s.items && s.items.length
                  ? `
                <details style="margin-top:4px;">
                  <summary class="small" style="cursor:pointer;color:var(--primary);font-weight:600;">View ${
                    s.items.length
                  } selected dealer(s)</summary>
                  <div style="margin-top:6px;display:flex;flex-direction:column;gap:4px;">
                    ${s.items
                      .map(
                        (item) => `
                      <div class="small" style="display:flex;justify-content:space-between;gap:8px;padding:4px 0;border-top:1px dashed var(--border);">
                        <span>${escapeHtml(item.product_name)} (×${item.quantity})<br><span class="muted">${escapeHtml(
                          item.scored_offer.offer.site_name
                        )} · ${escapeHtml(item.scored_offer.offer.dealer_name)}</span></span>
                        <span class="mono" style="font-weight:700;">${formatMoney(
                          item.scored_offer.effective_total_cost,
                          currency
                        )}</span>
                      </div>
                    `
                      )
                      .join("")}
                  </div>
                </details>
              `
                  : ""
              }
            </div>
          `;
          })
          .join("")}
      </div>
    </section>
  `;
}
