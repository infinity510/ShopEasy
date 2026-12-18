import { escapeHtml, formatEta, formatMoney, formatShippingShort } from "../utils.js";

export function renderCompareTray(trayEl, pinnedOffers, handlers) {
  if (!pinnedOffers.length) {
    trayEl.hidden = true;
    trayEl.innerHTML = "";
    return;
  }

  trayEl.hidden = false;
  trayEl.innerHTML = `
    <span class="small"><strong>${pinnedOffers.length}</strong> / 4 dealers pinned</span>
    <div style="display:flex;gap:6px;flex-wrap:wrap;">
      ${pinnedOffers
        .map(
          (item) => `
        <span class="pill pill-info">
          ${escapeHtml(item.offer.site_name)}: ${escapeHtml(item.offer.dealer_name)}
        </span>
      `
        )
        .join("")}
    </div>
    <button id="btn-open-side-compare" class="btn btn-primary btn-sm" type="button" ${
      pinnedOffers.length < 2 ? "disabled" : ""
    }>
      Compare Side-by-Side
    </button>
    <button id="btn-clear-pins" class="btn btn-ghost btn-sm" type="button">Clear</button>
  `;

  trayEl.querySelector("#btn-open-side-compare").addEventListener("click", handlers.onOpenCompareModal);
  trayEl.querySelector("#btn-clear-pins").addEventListener("click", handlers.onClearPins);
}

export function renderSideCompareModal(modalRoot, pinnedOffers, currency, onClose) {
  if (pinnedOffers.length < 2) return;

  const minCost = Math.min(...pinnedOffers.map((i) => i.effective_unit_cost));
  const maxProdRating = Math.max(...pinnedOffers.map((i) => i.bayesian_product_rating));
  const maxDealerTrust = Math.max(...pinnedOffers.map((i) => i.dealer_trust_score));
  const minEta = Math.min(
    ...pinnedOffers.map((i) => i.location_adjusted_delivery_days ?? i.offer.delivery_days)
  );
  const maxScore = Math.max(...pinnedOffers.map((i) => i.total_score));

  const rows = [
    {
      label: "Website",
      render: (i) => `<strong>${escapeHtml(i.offer.site_name)}</strong>`,
    },
    {
      label: "Dealer / Seller",
      render: (i) =>
        `${escapeHtml(i.offer.dealer_name)}<br><span class="pill pill-neutral">${escapeHtml(
          i.offer.fulfillment_badge
        )}</span>`,
    },
    {
      label: "Effective Landed Cost",
      render: (i) => `<span class="mono">${formatMoney(i.effective_unit_cost, currency)}</span>`,
      isBest: (i) => i.effective_unit_cost === minCost,
    },
    {
      label: "Listed / Ship / Discount",
      render: (i) =>
        `<span class="small">${formatMoney(i.offer.listed_price, currency)} + ${formatMoney(
          i.offer.shipping_fee + (i.location_shipping_surcharge || 0),
          currency
        )} ship − ${formatMoney(i.offer.bank_discount, currency)} bank</span>`,
    },
    {
      label: "Deliverability",
      render: (i) =>
        i.is_deliverable
          ? `<span class="pill pill-success">✓ Deliverable</span><div class="small muted">${escapeHtml(
              i.delivery_status_label
            )}</div>`
          : `<span class="pill pill-danger">✕ Not Deliverable</span><div class="small muted">${escapeHtml(
              i.delivery_status_label
            )}</div>`,
    },
    {
      label: "Delivery ETA",
      render: (i) => escapeHtml(formatEta(i.location_adjusted_delivery_days ?? i.offer.delivery_days)),
      isBest: (i) =>
        i.is_deliverable && (i.location_adjusted_delivery_days ?? i.offer.delivery_days) === minEta,
    },
    {
      label: "Product Rating",
      render: (i) =>
        `${i.offer.product_rating.toFixed(1)}★ (${i.offer.product_review_count.toLocaleString()} reviews)<br><span class="small muted">Bayesian: ${i.bayesian_product_rating.toFixed(
          2
        )}★</span>`,
      isBest: (i) => i.bayesian_product_rating === maxProdRating,
    },
    {
      label: "Dealer Rating & Trust",
      render: (i) =>
        `${i.offer.dealer_rating.toFixed(1)}★ (${i.offer.dealer_review_count.toLocaleString()})<br><span class="small muted">Trust Score: ${i.dealer_trust_score}/100</span>`,
      isBest: (i) => i.dealer_trust_score === maxDealerTrust,
    },
    {
      label: "Returns & Warranty",
      render: (i) => `${i.offer.return_days}d return · ${i.offer.warranty_months}m warranty`,
    },
    {
      label: "Delivery Fee Status",
      render: (i) =>
        `<strong>${escapeHtml(formatShippingShort(i.offer))}</strong>${
          i.offer.shipping_fee_note
            ? `<div class="small muted">${escapeHtml(i.offer.shipping_fee_note)}</div>`
            : ""
        }`,
    },
    {
      label: "Product Specifications",
      render: (i) =>
        i.offer.key_specs && i.offer.key_specs.length
          ? `<ul class="why-list" style="margin:0;padding-left:16px;">${i.offer.key_specs
              .slice(0, 5)
              .map((sp) => `<li class="small">${escapeHtml(sp)}</li>`)
              .join("")}</ul>`
          : `<span class="small muted">Check Latest Price for full details</span>`,
    },
    {
      label: "Overall Composite Score",
      render: (i) => `<strong class="mono">${i.total_score}/100</strong>`,
      isBest: (i) => i.total_score === maxScore,
    },
  ];

  modalRoot.innerHTML = `
    <div class="modal-backdrop" id="side-compare-backdrop">
      <div class="modal-dialog wide" role="dialog" aria-modal="true" aria-label="Side-by-Side Dealer Comparison">
        <div class="modal-header">
          <h2 class="modal-title">Side-by-Side Dealer Comparison</h2>
          <button id="btn-close-side-compare" class="btn btn-ghost btn-sm" type="button">Close ✕</button>
        </div>

        <div class="table-scroll">
          <table class="compare-columns-table">
            <tbody>
              ${rows
                .map(
                  (row) => `
                <tr>
                  <th>${escapeHtml(row.label)}</th>
                  ${pinnedOffers
                    .map(
                      (item) =>
                        `<td class="${row.isBest && row.isBest(item) ? "best-cell" : ""}">${row.render(
                          item
                        )}</td>`
                    )
                    .join("")}
                </tr>
              `
                )
                .join("")}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  `;

  modalRoot.querySelector("#btn-close-side-compare").addEventListener("click", onClose);
  modalRoot.querySelector("#side-compare-backdrop").addEventListener("click", (e) => {
    if (e.target.id === "side-compare-backdrop") onClose();
  });
}
