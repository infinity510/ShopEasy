import { apiFetch, escapeHtml, showToast } from "../utils.js";

export function openCustomOfferModal(modalRoot, state, handlers) {
  const defaultProduct = state.products[0]?.name || "";

  modalRoot.innerHTML = `
    <div class="modal-backdrop" id="custom-offer-backdrop">
      <div class="modal-dialog" role="dialog" aria-modal="true" aria-label="Add Custom Dealer Offer">
        <div class="modal-header">
          <div>
            <h2 class="modal-title">Add Custom Dealer Offer / Paste Product URL</h2>
            <p class="small muted" style="margin:2px 0 0;">
              Extract public metadata or manually enter a real dealer quote to compare alongside other stores.
            </p>
          </div>
          <button id="btn-close-offer-modal" class="btn btn-ghost btn-sm" type="button">Close ✕</button>
        </div>

        <div style="display:flex;gap:8px;margin-bottom:10px;">
          <input id="co-url-input" class="input" type="url" placeholder="Paste Flipkart / Amazon / Croma / any store URL (optional)" />
          <button id="btn-parse-url" class="btn btn-secondary" type="button" style="white-space:nowrap;">Fetch URL Metadata</button>
        </div>
        <div id="co-url-status"></div>

        <form id="custom-offer-form" style="display:flex;flex-direction:column;gap:10px;">
          <div class="form-grid-3">
            <div>
              <label class="field-label" for="co-query">Matches Product Query *</label>
              <input id="co-query" class="input" type="text" required value="${escapeHtml(
                defaultProduct
              )}" placeholder="e.g. Sony WH-1000XM5" />
            </div>
            <div>
              <label class="field-label" for="co-title">Exact Listing Title *</label>
              <input id="co-title" class="input" type="text" required value="${escapeHtml(
                defaultProduct
              )}" placeholder="Listing title on site" />
            </div>
            <div>
              <label class="field-label" for="co-brand">Brand</label>
              <input id="co-brand" class="input" type="text" placeholder="e.g. Sony, Apple" />
            </div>
          </div>

          <div class="form-grid-3">
            <div>
              <label class="field-label" for="co-site">Website *</label>
              <select id="co-site" class="select">
                ${state.sites
                  .map(
                    (s) =>
                      `<option value="${escapeHtml(s.id)}">${escapeHtml(s.name)}</option>`
                  )
                  .join("")}
              </select>
            </div>
            <div>
              <label class="field-label" for="co-dealer">Dealer / Seller Name *</label>
              <input id="co-dealer" class="input" type="text" required placeholder="e.g. SuperComNet" />
            </div>
            <div>
              <label class="field-label" for="co-tier">Seller Tier</label>
              <select id="co-tier" class="select">
                <option value="brand_official">Brand Official</option>
                <option value="platform_assured">Platform Assured / Prime</option>
                <option value="verified_seller" selected>Verified Seller</option>
                <option value="third_party">3rd-Party Seller</option>
              </select>
            </div>
          </div>

          <div class="form-grid-3">
            <div>
              <label class="field-label" for="co-price">Listed Price *</label>
              <input id="co-price" class="input" type="number" min="1" step="0.01" required placeholder="e.g. 23990" />
            </div>
            <div>
              <label class="field-label" for="co-shipping">Shipping Fee</label>
              <input id="co-shipping" class="input" type="number" min="0" step="0.01" value="0" />
            </div>
            <div>
              <label class="field-label" for="co-discount">Bank / Coupon Discount</label>
              <input id="co-discount" class="input" type="number" min="0" step="0.01" value="0" />
            </div>
          </div>

          <div class="form-grid-3">
            <div>
              <label class="field-label" for="co-mrp">MRP (Optional)</label>
              <input id="co-mrp" class="input" type="number" min="1" step="0.01" placeholder="Defaults to price" />
            </div>
            <div>
              <label class="field-label" for="co-prod-rating">Product Rating (0–5)</label>
              <input id="co-prod-rating" class="input" type="number" min="0" max="5" step="0.1" value="4.5" />
            </div>
            <div>
              <label class="field-label" for="co-prod-reviews">Product Review Count</label>
              <input id="co-prod-reviews" class="input" type="number" min="0" value="250" />
            </div>
          </div>

          <div class="form-grid-3">
            <div>
              <label class="field-label" for="co-dealer-rating">Dealer Rating (0–5)</label>
              <input id="co-dealer-rating" class="input" type="number" min="0" max="5" step="0.1" value="4.4" />
            </div>
            <div>
              <label class="field-label" for="co-eta">Base Delivery (Days)</label>
              <input id="co-eta" class="input" type="number" min="0" max="60" value="2" />
            </div>
            <div>
              <label class="field-label" for="co-return">Return Window (Days)</label>
              <input id="co-return" class="input" type="number" min="0" max="90" value="7" />
            </div>
          </div>

          <div class="form-grid-2">
            <div>
              <label class="field-label" for="co-zones">Serviceable Delivery Coverage</label>
              <select id="co-zones" class="select">
                <option value="metro,tier2,tier3_remote">All India (Metro, Tier-2 &amp; Remote)</option>
                <option value="metro,tier2">Metro &amp; Tier-2 Cities Only</option>
                <option value="metro">Metro Cities Only</option>
              </select>
            </div>
            <div>
              <label class="field-label" for="co-pins">Restrict to PIN Codes (Optional comma-sep)</label>
              <input id="co-pins" class="input" type="text" placeholder="e.g. 560001, 400001" />
            </div>
          </div>

          <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:6px;">
            <button id="btn-cancel-offer" class="btn btn-ghost" type="button">Cancel</button>
            <button class="btn btn-primary" type="submit">Save Dealer Quote</button>
          </div>
        </form>
      </div>
    </div>
  `;

  const close = () => {
    modalRoot.innerHTML = "";
  };

  modalRoot.querySelector("#btn-close-offer-modal").addEventListener("click", close);
  modalRoot.querySelector("#btn-cancel-offer").addEventListener("click", close);
  modalRoot.querySelector("#custom-offer-backdrop").addEventListener("click", (e) => {
    if (e.target.id === "custom-offer-backdrop") close();
  });

  modalRoot.querySelector("#btn-parse-url").addEventListener("click", async () => {
    const url = modalRoot.querySelector("#co-url-input").value.trim();
    const statusBox = modalRoot.querySelector("#co-url-status");
    if (!url) return;
    statusBox.innerHTML = `<div class="alert alert-info">Fetching public page metadata...</div>`;
    try {
      const res = await apiFetch("/api/offers/parse-url", {
        method: "POST",
        body: JSON.stringify({ url }),
      });
      const alertType = res.status === "ok" ? "info" : "warning";
      statusBox.innerHTML = `<div class="alert alert-${alertType}">${escapeHtml(res.message)}</div>`;
      if (res.site_id) modalRoot.querySelector("#co-site").value = res.site_id;
      if (res.product_title) {
        modalRoot.querySelector("#co-title").value = res.product_title;
        if (!modalRoot.querySelector("#co-query").value.trim()) {
          modalRoot.querySelector("#co-query").value = res.product_title;
        }
      }
      if (res.brand) modalRoot.querySelector("#co-brand").value = res.brand;
      if (res.listed_price) modalRoot.querySelector("#co-price").value = res.listed_price;
      if (res.dealer_name) modalRoot.querySelector("#co-dealer").value = res.dealer_name;
      if (res.product_rating) modalRoot.querySelector("#co-prod-rating").value = res.product_rating;
      if (res.product_review_count != null)
        modalRoot.querySelector("#co-prod-reviews").value = res.product_review_count;
    } catch (err) {
      statusBox.innerHTML = `<div class="alert alert-danger">${escapeHtml(err.message)}</div>`;
    }
  });

  modalRoot.querySelector("#custom-offer-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const tier = modalRoot.querySelector("#co-tier").value;
    const badgeMap = {
      brand_official: "Brand Official",
      platform_assured: "Platform Assured",
      verified_seller: "Verified Seller",
      third_party: "3P Seller",
    };
    const pinsRaw = modalRoot.querySelector("#co-pins").value.trim();
    const serviceable_pincodes = pinsRaw
      ? pinsRaw
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean)
      : [];

    const payload = {
      product_query: modalRoot.querySelector("#co-query").value.trim(),
      product_title: modalRoot.querySelector("#co-title").value.trim(),
      brand: modalRoot.querySelector("#co-brand").value.trim(),
      site_id: modalRoot.querySelector("#co-site").value,
      dealer_name: modalRoot.querySelector("#co-dealer").value.trim(),
      fulfillment_tier: tier,
      fulfillment_badge: badgeMap[tier] || "Custom Quote",
      mrp: modalRoot.querySelector("#co-mrp").value
        ? Number(modalRoot.querySelector("#co-mrp").value)
        : null,
      listed_price: Number(modalRoot.querySelector("#co-price").value),
      shipping_fee: Number(modalRoot.querySelector("#co-shipping").value || 0),
      bank_discount: Number(modalRoot.querySelector("#co-discount").value || 0),
      product_rating: Number(modalRoot.querySelector("#co-prod-rating").value || 0),
      product_review_count: parseInt(modalRoot.querySelector("#co-prod-reviews").value || "0", 10),
      dealer_rating: Number(modalRoot.querySelector("#co-dealer-rating").value || 0),
      delivery_days: parseInt(modalRoot.querySelector("#co-eta").value || "2", 10),
      return_days: parseInt(modalRoot.querySelector("#co-return").value || "7", 10),
      product_url: modalRoot.querySelector("#co-url-input").value.trim(),
      serviceable_zones: modalRoot.querySelector("#co-zones").value.split(","),
      serviceable_pincodes,
    };

    try {
      await apiFetch("/api/offers/custom", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      showToast("Custom dealer quote saved & ready for comparison.", "success");
      close();
      handlers.onSavedCustomOffer(payload.product_query, payload.site_id);
    } catch (err) {
      showToast(err.message, "danger");
    }
  });
}
