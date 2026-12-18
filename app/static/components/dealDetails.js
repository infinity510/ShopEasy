import { escapeHtml, formatEta, formatMoney, renderSiteMonogram, renderSpecsGrid } from "../utils.js";

export function renderDealDetailsPage(container, state, handlers) {
  const { comparison, activeProductIdx, selectedOfferId, currency, weights, pinnedOfferIds, sites, verifyingOfferId } = state;
  if (!comparison || !comparison.products || !comparison.products.length) {
    handlers.onBackToResults();
    return;
  }

  const productComp = comparison.products[activeProductIdx] || comparison.products[0];
  const scored =
    (productComp.offers || []).find((item) => item.offer.id === selectedOfferId) ||
    productComp.best_overall ||
    productComp.offers[0];

  if (!scored) {
    handlers.onBackToResults();
    return;
  }

  const o = scored.offer;
  const qty = productComp.query.quantity || 1;
  const isPinned = pinnedOfferIds.includes(o.id);
  const eta = scored.location_adjusted_delivery_days ?? o.delivery_days;
  const mrpInstantDiscount = Math.max(0, o.mrp - o.listed_price);
  const mrpDiscountPct = o.mrp > 0 ? Math.round((mrpInstantDiscount / o.mrp) * 100) : 0;
  const appliedBankDiscount = weights.apply_bank_discount ? o.bank_discount : 0;
  const effectiveShipping =
    weights.waive_small_order_fee && o.shipping_fee <= 49 ? 0 : o.shipping_fee;
  const estPrefix = o.source_mode === "demo" ? "~" : "";
  const finalDisplayTotal = qty > 1 ? scored.effective_total_cost : scored.effective_unit_cost;
  const isVerifying = verifyingOfferId === o.id;
  const priceSourceMeta =
    o.source_mode === "live_api"
      ? o.price_source_label === "Live Store Page"
        ? {
            pill: "pill-success",
            label: "Live Website DOM",
            hint: `Dynamically loaded from ${o.site_name}'s public webpage via ShopEasy's inner Chromium engine.`,
          }
        : o.price_source_label === "Store Index Quote"
        ? {
            pill: "pill-success",
            label: "Store Index Quote",
            hint: "Indexed from store product page — live dark-store stock & checkout PIN fees may differ slightly.",
          }
        : {
            pill: "pill-success",
            label: o.price_source_label || "Live Store Quote",
            hint: `Price reported by ${o.site_name} via Google Shopping merchant feed — hyper-local dark-store prices & flash drops change dynamically on ${o.site_name}. Tap Verify Live Price or Open Product above to check checkout price.`,
          }
      : o.source_mode === "manual" || o.source_mode === "url_metadata"
      ? { pill: "pill-info", label: o.price_source_label || "Verified User Link", hint: "Quote extracted from your saved link or entry." }
      : {
          pill: "pill-neutral",
          label: o.price_source_label || "Catalog Estimate",
          hint: `Reference catalog price — ${o.site_name} did not expose a live price via search index. Click Verify Live Price or the store button above to check live pricing.`,
        };

  const altSellers = (productComp.offers || [])
    .filter((item) => !item.filtered_out && item.offer.id !== o.id)
    .slice(0, 4);

  container.innerHTML = `
    <div class="center-card wide-card" style="display:flex;flex-direction:column;gap:16px;">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;">
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
          <button id="btn-back-to-results" class="btn btn-secondary btn-sm" type="button">← Back to All Deals</button>
          <span class="pill pill-success">📍 ${escapeHtml(comparison.resolved_location_label || "All India")}</span>
        </div>
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
          <button
            id="btn-verify-live-offer"
            class="btn btn-secondary btn-sm"
            type="button"
            ${isVerifying ? "disabled" : ""}
            title="Load live store webpage via ShopEasy's inner Chromium engine to verify price & stock"
          >
            ${isVerifying ? "Loading Live Site..." : "↻ Verify Live Price"}
          </button>
          <button id="btn-detail-pin" class="btn btn-sm ${isPinned ? "btn-primary" : "btn-secondary"}" type="button">
            ${isPinned ? "✓ Pinned to Compare" : "+ Pin to Compare"}
          </button>
          ${
            o.product_url
              ? `<a class="btn btn-primary btn-sm" href="${escapeHtml(
                  o.product_url
                )}" target="_blank" rel="noopener">${
                  o.is_direct_product_url
                    ? `Open Product on ${escapeHtml(o.site_name)} ↗`
                    : `Search on ${escapeHtml(o.site_name)} ↗`
                }</a>`
              : ""
          }
        </div>
      </div>

      <div style="display:flex;align-items:flex-start;justify-content:space-between;gap:14px;flex-wrap:wrap;padding-bottom:14px;border-bottom:1px solid var(--border);">
        <div style="display:flex;align-items:flex-start;gap:12px;min-width:0;flex:1 1 320px;">
          ${renderSiteMonogram(o.site_id, o.site_name, sites)}
          <div style="min-width:0;">
            <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin-bottom:4px;">
              <span class="pill pill-neutral">${escapeHtml(o.fulfillment_badge)}</span>
              ${o.brand ? `<span class="pill pill-info">${escapeHtml(o.brand)}</span>` : ""}
              ${
                scored.stock_alert
                  ? `<span class="pill ${
                      scored.stock_alert === "Out of stock" ? "pill-danger" : "pill-warning"
                    }">${escapeHtml(scored.stock_alert)}</span>`
                  : ""
              }
              ${
                !scored.filtered_out
                  ? `<span class="pill ${scored.rank === 1 ? "pill-success" : "pill-neutral"}">${
                      scored.rank === 1 ? "🏆 #1 Best Overall" : `Rank #${scored.rank}`
                    }</span>`
                  : `<span class="pill pill-danger">Excluded by Filter</span>`
              }
            </div>
            <h2 style="margin:0;font-size:20px;font-weight:800;letter-spacing:-0.015em;">
              ${escapeHtml(o.product_title)}
            </h2>
            <div class="small muted" style="margin-top:4px;">
              Sold on <strong>${escapeHtml(o.site_name)}</strong> by <strong>${escapeHtml(
    o.dealer_name
  )}</strong> (${o.dealer_rating.toFixed(1)}★ seller rating)
            </div>
          </div>
        </div>

        <div style="text-align:right;">
          <div class="mono" style="font-size:26px;font-weight:800;line-height:1.1;">
            ${estPrefix}${formatMoney(scored.effective_unit_cost, currency)}
          </div>
          <div class="small muted" style="margin-top:3px;">
            MRP <span style="text-decoration:line-through;">${formatMoney(o.mrp, currency)}</span>
            · <strong style="color:var(--success);">${scored.savings_pct_vs_mrp}% off</strong>
          </div>
        </div>
      </div>

      <div class="details-grid">
        <!-- Card 1: Complete Discounts & Price Waterfall -->
        <div class="panel" style="padding:16px 18px;">
          <div class="panel-header" style="margin-bottom:8px;">
            <h3 class="panel-title">All Discounts &amp; Price Breakdown</h3>
            <span class="pill pill-success">Save ${formatMoney(scored.savings_vs_mrp, currency)} vs MRP</span>
          </div>

          <div>
            <div class="discount-row">
              <span class="muted">MRP (Original Retail Price)</span>
              <span class="mono" style="text-decoration:line-through;">${formatMoney(o.mrp, currency)}</span>
            </div>
            <div class="discount-row">
              <span>Seller Instant Discount ${mrpDiscountPct > 0 ? `(${mrpDiscountPct}% off)` : ""}</span>
              <span class="mono" style="color:var(--success);font-weight:700;">
                ${mrpInstantDiscount > 0 ? `−${formatMoney(mrpInstantDiscount, currency)}` : "₹0"}
              </span>
            </div>
            <div class="discount-row">
              <span class="muted">Listed Store Price</span>
              <span class="mono">${formatMoney(o.listed_price, currency)}</span>
            </div>
            <div class="discount-row">
              <span>Delivery / Shipping Fee</span>
              <span class="mono" style="color:${
                effectiveShipping > 0
                  ? "inherit"
                  : o.shipping_fee_verified === false
                  ? "var(--text-subtle)"
                  : "var(--success)"
              };font-weight:600;">
                ${
                  o.shipping_fee > 0
                    ? effectiveShipping === 0
                      ? `FREE (${formatMoney(o.shipping_fee, currency)} small-order fee waived)`
                      : `+${formatMoney(effectiveShipping, currency)}${
                          o.shipping_fee_verified === false ? " (Est.)" : ""
                        }`
                    : o.shipping_fee_verified === false
                    ? "Check at Checkout"
                    : "FREE"
                }
              </span>
            </div>
            ${
              o.shipping_fee_note
                ? `<div class="small muted" style="margin:-2px 0 8px;">${escapeHtml(o.shipping_fee_note)}</div>`
                : ""
            }
            ${
              o.shipping_fee > 0 && o.shipping_fee <= 49
                ? `
              <label class="toggle-row" style="font-size:12px;margin:4px 0 8px;color:var(--text-subtle);">
                <span>Waive ≤₹49 small-order fee (₹199+ free-delivery cart)</span>
                <input id="chk-detail-waive-fee" type="checkbox" ${weights.waive_small_order_fee ? "checked" : ""} />
              </label>
            `
                : ""
            }
            ${
              scored.location_shipping_surcharge > 0
                ? `
              <div class="discount-row">
                <span>Remote Zone Surcharge</span>
                <span class="mono" style="color:var(--warning);font-weight:600;">
                  +${formatMoney(scored.location_shipping_surcharge, currency)}
                </span>
              </div>
            `
                : ""
            }
            <div class="discount-row">
              <span>Bank / Card Offer</span>
              <span class="mono" style="color:${
                appliedBankDiscount > 0 ? "var(--success)" : "var(--text-subtle)"
              };font-weight:700;">
                ${
                  o.bank_discount > 0
                    ? appliedBankDiscount > 0
                      ? `−${formatMoney(appliedBankDiscount, currency)}`
                      : `−${formatMoney(o.bank_discount, currency)} (unchecked)`
                    : "None listed"
                }
              </span>
            </div>
          </div>

          ${
            o.bank_discount > 0
              ? `
            <div class="discount-highlight-box" style="margin-top:10px;display:flex;flex-direction:column;gap:8px;">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
                <strong class="small" style="color:var(--success);">
                  💳 ${escapeHtml(o.bank_offer_text || `Save ${formatMoney(o.bank_discount, currency)} with eligible bank/card`)}
                </strong>
                <span class="pill pill-success">−${formatMoney(o.bank_discount, currency)}</span>
              </div>
              <label class="toggle-row" style="font-size:12px;">
                <span>Include bank/card discount in final price</span>
                <input id="chk-detail-bank-discount" type="checkbox" ${weights.apply_bank_discount ? "checked" : ""} />
              </label>
            </div>
          `
              : ""
          }

          <div class="divider" style="margin:12px 0;"></div>

          <div style="display:flex;justify-content:space-between;align-items:baseline;gap:8px;">
            <div>
              <strong>Final Price to Pay ${qty > 1 ? `(Qty ×${qty})` : "(Per Unit)"}</strong>
              ${
                scored.savings_vs_max_offer > 0
                  ? `<div class="small" style="color:var(--success);">${formatMoney(
                      scored.savings_vs_max_offer,
                      currency
                    )} cheaper than highest seller</div>`
                  : ""
              }
            </div>
            <div class="mono" style="font-size:21px;font-weight:800;">
              ${estPrefix}${formatMoney(finalDisplayTotal, currency)}
            </div>
          </div>
        </div>

        <!-- Card 2: Delivery, Reviews, Seller Trust & Terms -->
        <div class="panel" style="padding:16px 18px;display:flex;flex-direction:column;gap:12px;">
          <div class="panel-header" style="margin-bottom:0;">
            <h3 class="panel-title">Delivery, Reviews &amp; Store Policy</h3>
            <span class="pill pill-neutral mono">Score ${scored.total_score.toFixed(1)}/100</span>
          </div>

          <div style="display:flex;flex-direction:column;">
              <div class="discount-row">
                <span class="muted">Delivery Status</span>
                <span class="pill ${scored.is_deliverable ? "pill-success" : "pill-danger"}">
                  ${
                    scored.is_deliverable
                      ? `✓ ${escapeHtml(scored.delivery_status_label || formatEta(eta))}`
                      : `✕ ${escapeHtml(scored.delivery_status_label || "Not Deliverable")}`
                  }
                </span>
              </div>
              <div class="discount-row">
                <span class="muted">Price Authenticity</span>
                <span class="pill ${priceSourceMeta.pill}">${escapeHtml(priceSourceMeta.label)}</span>
              </div>
              ${
                scored.stock_alert
                  ? `
                <div class="discount-row">
                  <span class="muted">Availability</span>
                  <span class="pill ${
                    scored.stock_alert === "Out of stock" ? "pill-danger" : "pill-warning"
                  }">
                    ${escapeHtml(scored.stock_alert)}
                  </span>
                </div>
              `
                  : ""
              }
            <div class="discount-row">
              <span class="muted">Cash on Delivery (COD)</span>
              <span>${
                scored.cod_available_at_location ? "✓ Available" : "✕ Unavailable at this PIN"
              }</span>
            </div>
            <div class="discount-row">
              <span class="muted">Return Policy</span>
              <span>${o.return_days > 0 ? `${o.return_days}-day return / replacement` : "No returns"}</span>
            </div>
            <div class="discount-row">
              <span class="muted">Warranty</span>
              <span>${
                o.warranty_months > 0 ? `${o.warranty_months} months manufacturer warranty` : "No brand warranty"
              }</span>
            </div>
            <div class="discount-row">
              <span class="muted">Product Rating</span>
              <span><strong>${o.product_rating.toFixed(1)}★</strong> (${o.product_review_count.toLocaleString()} customer reviews)</span>
            </div>
            <div class="discount-row">
              <span class="muted">Seller Rating</span>
              <span><strong>${o.dealer_rating.toFixed(1)}★</strong> (${o.dealer_review_count.toLocaleString()} ratings)</span>
            </div>
            ${
              o.available_sizes && o.available_sizes.length
                ? `<div class="discount-row"><span class="muted">Sizes Available</span><span>${escapeHtml(
                    o.available_sizes.join(", ")
                  )}</span></div>`
                : ""
            }
            ${
              o.fit_type || o.fabric_type
                ? `<div class="discount-row"><span class="muted">Fit &amp; Material</span><span>${escapeHtml(
                    [o.fit_type, o.fabric_type].filter(Boolean).join(" · ")
                  )}</span></div>`
                : ""
            }
            ${
              o.color_options && o.color_options.length
                ? `<div class="discount-row"><span class="muted">Colors</span><span>${escapeHtml(
                    o.color_options.join(", ")
                  )}</span></div>`
                : ""
            }
            ${
              o.pack_weight_label
                ? `<div class="discount-row"><span class="muted">Pack Size &amp; Rate</span><span>${escapeHtml(
                    o.pack_weight_label
                  )}${scored.unit_price_label ? ` (${escapeHtml(scored.unit_price_label)})` : ""}</span></div>`
                : ""
            }
          </div>

          <div class="score-bar-group">
            <div class="score-bar-row">
              <span class="muted" style="width:88px;">Price Score</span>
              <div class="score-track"><div class="score-fill" style="width:${Math.round(
                scored.cost_score
              )}%"></div></div>
              <span class="mono" style="width:36px;text-align:right;">${scored.cost_score.toFixed(0)}</span>
            </div>
            <div class="score-bar-row">
              <span class="muted" style="width:88px;">Review Score</span>
              <div class="score-track"><div class="score-fill" style="width:${Math.round(
                scored.review_trust_score
              )}%;background:var(--success)"></div></div>
              <span class="mono" style="width:36px;text-align:right;">${scored.review_trust_score.toFixed(0)}</span>
            </div>
          </div>

          <div class="alert alert-info" style="margin:0;">
            <strong>Price &amp; Link Note:</strong> ${escapeHtml(priceSourceMeta.hint)}
            ${
              o.is_direct_product_url
                ? " Button opens the product page directly."
                : " Button opens store search for this item."
            }
            ${o.notes ? ` <span class="muted">(${escapeHtml(o.notes)})</span>` : ""}
          </div>

          ${
            scored.why_reasons && scored.why_reasons.length
              ? `
            <div>
              <div class="small" style="font-weight:700;margin-bottom:4px;">Why Ranked #${
                scored.filtered_out ? "—" : scored.rank
              }</div>
              <ul class="why-list">
                ${scored.why_reasons.map((r) => `<li>${escapeHtml(r)}</li>`).join("")}
              </ul>
            </div>
          `
              : ""
          }
        </div>
      </div>

      <div class="panel" style="padding:16px 18px;">
        <div class="panel-header" style="margin-bottom:6px;">
          <h3 class="panel-title">Product Specifications &amp; Highlights</h3>
          <span class="small muted">
            ${
              o.key_specs && o.key_specs.length
                ? `${o.key_specs.length} attribute(s) from ${escapeHtml(o.site_name)}`
                : "Detailed specs not listed on this feed item"
            }
          </span>
        </div>
        ${
          o.key_specs && o.key_specs.length
            ? renderSpecsGrid(o.key_specs)
            : `<div class="small muted">
                Click <strong>↻ Verify Live Price</strong> at the top to open ${escapeHtml(
                  o.site_name
                )}'s product page in ShopEasy's virtual browser and pull specifications, latest bank offers &amp; delivery fees.
              </div>`
        }
      </div>

      ${
        altSellers.length > 0
          ? `
        <div>
          <div class="small muted" style="font-weight:700;text-transform:uppercase;letter-spacing:0.05em;margin-bottom:8px;">
            Compare Other Sellers &amp; Discounts (${altSellers.length})
          </div>
          <div class="alt-sellers-grid">
            ${altSellers
              .map((alt) => {
                const ao = alt.offer;
                return `
                <div class="alt-seller-card" data-switch-offer="${escapeHtml(ao.id)}" role="button" tabindex="0">
                  <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">
                    <div style="display:flex;align-items:center;gap:7px;min-width:0;">
                      ${renderSiteMonogram(ao.site_id, ao.site_name, sites, true)}
                      <strong style="font-size:13px;">${escapeHtml(ao.site_name)}</strong>
                    </div>
                    <strong class="mono" style="font-size:14px;">${formatMoney(alt.effective_unit_cost, currency)}</strong>
                  </div>
                  <div class="small muted" style="margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">
                    ${escapeHtml(ao.dealer_name)} · ${escapeHtml(formatEta(alt.location_adjusted_delivery_days))}
                  </div>
                  <div class="small" style="margin-top:4px;color:${
                    ao.bank_discount > 0 ? "var(--success)" : "var(--text-subtle)"
                  };">
                    ${
                      ao.bank_discount > 0
                        ? `−${formatMoney(ao.bank_discount, currency)} bank offer`
                        : `${ao.product_rating.toFixed(1)}★ · ${ao.return_days}d return`
                    }
                  </div>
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

  container.querySelector("#btn-back-to-results").addEventListener("click", handlers.onBackToResults);
  container.querySelector("#btn-detail-pin").addEventListener("click", () => handlers.onTogglePin(o.id));
  const verifyBtn = container.querySelector("#btn-verify-live-offer");
  if (verifyBtn && handlers.onVerifyLiveOffer) {
    verifyBtn.addEventListener("click", () => handlers.onVerifyLiveOffer(o.id));
  }

  const bankChk = container.querySelector("#chk-detail-bank-discount");
  if (bankChk) {
    bankChk.addEventListener("change", (e) => handlers.onToggleBankDiscount(e.target.checked));
  }
  const waiveFeeChk = container.querySelector("#chk-detail-waive-fee");
  if (waiveFeeChk) {
    waiveFeeChk.addEventListener("change", (e) => handlers.onToggleWaiveFee(e.target.checked));
  }

  container.querySelectorAll("[data-switch-offer]").forEach((card) => {
    const open = () => handlers.onSelectOffer(card.dataset.switchOffer);
    card.addEventListener("click", open);
    card.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        open();
      }
    });
  });
}
