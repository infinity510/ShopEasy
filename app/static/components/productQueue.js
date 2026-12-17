import { apiFetch, escapeHtml, formatMoney } from "../utils.js";

const QUICK_LOCATIONS = [
  { label: "Bengaluru", city: "Bengaluru", pincode: "560001" },
  { label: "Mumbai", city: "Mumbai", pincode: "400001" },
  { label: "Delhi", city: "New Delhi", pincode: "110001" },
  { label: "Kolkata", city: "Kolkata", pincode: "700001" },
  { label: "Jaipur", city: "Jaipur", pincode: "302001" },
  { label: "Shillong (Remote)", city: "Shillong", pincode: "793001" },
];

export function renderProductQueue(container, state, handlers) {
  const { products, location, sampleBaskets, isComparing } = state;

  container.innerHTML = `
    <div class="panel-header">
      <h2 class="panel-title"><span class="step-num">1</span> Location &amp; Products</h2>
      <button id="btn-save-current-list" class="btn btn-ghost btn-sm" type="button" ${
        products.length ? "" : "disabled"
      }>Save List</button>
    </div>

    <div class="location-box" style="padding:10px;border:1px solid var(--border);border-radius:var(--radius-sm);background:var(--surface-alt);margin-bottom:12px;">
      <div class="slider-header" style="margin-bottom:6px;">
        <span>Delivery Location (Deliverability Check)</span>
        <span id="loc-status-pill" class="pill ${location.pincode || location.city ? "pill-success" : "pill-neutral"}">
          ${escapeHtml(location.city || location.pincode || "All India")}
        </span>
      </div>
      <div class="form-grid-2">
        <div>
          <label class="field-label" for="loc-pincode">PIN Code</label>
          <input id="loc-pincode" class="input" type="text" maxlength="6" placeholder="e.g. 560001" value="${escapeHtml(
            location.pincode || ""
          )}" />
        </div>
        <div>
          <label class="field-label" for="loc-city">City / Area</label>
          <input id="loc-city" class="input" type="text" placeholder="e.g. Bengaluru" value="${escapeHtml(
            location.city || ""
          )}" />
        </div>
      </div>
      <div class="sample-baskets" style="margin-top:8px;">
        ${QUICK_LOCATIONS.map(
          (loc) => `
          <button class="chip-btn quick-loc-btn" type="button" data-city="${escapeHtml(
            loc.city
          )}" data-pin="${escapeHtml(loc.pincode)}">${escapeHtml(loc.label)}</button>
        `
        ).join("")}
        <button class="chip-btn" id="btn-clear-loc" type="button">Clear</button>
      </div>
    </div>

    <form id="add-product-form" autocomplete="off">
      <div class="autocomplete-wrap">
        <label class="field-label" for="prod-name-input">Product Name or Model</label>
        <input id="prod-name-input" class="input" type="text" placeholder="e.g. Sony WH-1000XM5, iPhone 16..." />
        <div id="prod-suggestions" class="suggestions-menu" hidden></div>
      </div>

      <div class="form-grid-3" style="margin-top:8px;">
        <div>
          <label class="field-label" for="prod-variant-input">Variant / Notes</label>
          <input id="prod-variant-input" class="input" type="text" placeholder="e.g. 256GB / Black" />
        </div>
        <div>
          <label class="field-label" for="prod-qty-input">Qty</label>
          <input id="prod-qty-input" class="input" type="number" min="1" max="50" value="1" />
        </div>
        <div>
          <label class="field-label" for="prod-budget-input">Max Budget</label>
          <input id="prod-budget-input" class="input" type="number" min="0" placeholder="Optional" />
        </div>
      </div>

      <div style="display:flex;gap:8px;margin-top:10px;">
        <button class="btn btn-secondary btn-block" type="submit">+ Add to List</button>
      </div>
    </form>

    <div class="queue-list" id="product-queue-items">
      ${
        products.length
          ? products
              .map(
                (p, idx) => `
          <div class="queue-item" data-index="${idx}">
            <div style="min-width:0;">
              <div class="queue-item-name">${escapeHtml(p.name)}</div>
              <div class="queue-item-meta">
                ${p.variant ? `${escapeHtml(p.variant)} · ` : ""}Qty ${p.quantity}${
                  p.max_budget ? ` · Max ${formatMoney(p.max_budget)}` : ""
                }
              </div>
            </div>
            <div class="qty-controls">
              <button class="qty-btn" type="button" data-action="dec" data-idx="${idx}" aria-label="Decrease quantity">-</button>
              <span class="mono small">${p.quantity}</span>
              <button class="qty-btn" type="button" data-action="inc" data-idx="${idx}" aria-label="Increase quantity">+</button>
              <button class="btn btn-danger-ghost" type="button" data-action="remove" data-idx="${idx}" aria-label="Remove product">✕</button>
            </div>
          </div>
        `
              )
              .join("")
          : `<p class="small muted" style="margin:6px 0;">No products queued yet. Add items above or pick a sample basket below.</p>`
      }
    </div>

    <button id="btn-run-compare" class="btn btn-primary btn-block" type="button" ${
      !products.length || isComparing ? "disabled" : ""
    }>
      ${isComparing ? "Comparing Sellers..." : `Compare ${products.length || ""} Product${products.length === 1 ? "" : "s"}`}
    </button>

    ${
      sampleBaskets.length
        ? `
      <div style="margin-top:12px;">
        <div class="field-label">Quick Sample Baskets</div>
        <div class="sample-baskets">
          ${sampleBaskets
            .map(
              (b) => `
            <button class="chip-btn sample-basket-btn" type="button" data-basket-id="${escapeHtml(
              b.id
            )}">${escapeHtml(b.name)}</button>
          `
            )
            .join("")}
        </div>
      </div>
    `
        : ""
    }
  `;

  // Location handlers
  const pinEl = container.querySelector("#loc-pincode");
  const cityEl = container.querySelector("#loc-city");
  const locPill = container.querySelector("#loc-status-pill");
  let locTimer = null;
  const triggerLocUpdate = () => {
    const nextLoc = {
      pincode: pinEl.value.trim(),
      city: cityEl.value.trim(),
    };
    locPill.textContent = nextLoc.city || nextLoc.pincode || "All India";
    locPill.className = `pill ${nextLoc.pincode || nextLoc.city ? "pill-success" : "pill-neutral"}`;
    clearTimeout(locTimer);
    locTimer = setTimeout(() => {
      handlers.onLocationChange(nextLoc, true);
    }, 320);
  };
  pinEl.addEventListener("input", triggerLocUpdate);
  cityEl.addEventListener("input", triggerLocUpdate);

  container.querySelectorAll(".quick-loc-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      handlers.onLocationChange({
        city: btn.dataset.city,
        pincode: btn.dataset.pin,
      }, false);
    });
  });

  container.querySelector("#btn-clear-loc").addEventListener("click", () => {
    handlers.onLocationChange({ city: "", pincode: "" }, false);
  });

  // Autocomplete
  const nameInput = container.querySelector("#prod-name-input");
  const sugMenu = container.querySelector("#prod-suggestions");
  let sugTimer = null;

  const showSuggestions = async (q) => {
    try {
      const data = await apiFetch(`/api/catalog/suggestions?q=${encodeURIComponent(q)}`);
      if (!data.suggestions || !data.suggestions.length) {
        sugMenu.hidden = true;
        return;
      }
      sugMenu.innerHTML = data.suggestions
        .map(
          (s) => `
        <button class="suggestion-item" type="button" data-title="${escapeHtml(s.title)}">
          <span>${escapeHtml(s.title)}</span>
          <span class="pill pill-neutral">${escapeHtml(s.category)}</span>
        </button>
      `
        )
        .join("");
      sugMenu.hidden = false;
      sugMenu.querySelectorAll(".suggestion-item").forEach((itemBtn) => {
        itemBtn.addEventListener("click", () => {
          nameInput.value = itemBtn.dataset.title;
          sugMenu.hidden = true;
        });
      });
    } catch {
      sugMenu.hidden = true;
    }
  };

  nameInput.addEventListener("focus", () => showSuggestions(nameInput.value));
  nameInput.addEventListener("input", () => {
    clearTimeout(sugTimer);
    sugTimer = setTimeout(() => showSuggestions(nameInput.value), 160);
  });
  nameInput.addEventListener("blur", () => {
    setTimeout(() => {
      sugMenu.hidden = true;
    }, 180);
  });

  // Add product form
  container.querySelector("#add-product-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const name = nameInput.value.trim();
    if (!name) return;
    const variant = container.querySelector("#prod-variant-input").value.trim();
    const quantity = Math.max(1, parseInt(container.querySelector("#prod-qty-input").value || "1", 10));
    const budgetRaw = container.querySelector("#prod-budget-input").value.trim();
    const max_budget = budgetRaw ? Number(budgetRaw) : null;
    handlers.onAddProduct({ name, variant, quantity, max_budget });
  });

  // Queue item controls
  container.querySelectorAll("[data-action]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const idx = Number(btn.dataset.idx);
      const act = btn.dataset.action;
      if (act === "inc") handlers.onUpdateQty(idx, 1);
      if (act === "dec") handlers.onUpdateQty(idx, -1);
      if (act === "remove") handlers.onRemoveProduct(idx);
    });
  });

  container.querySelector("#btn-run-compare").addEventListener("click", handlers.onRunCompare);
  container.querySelector("#btn-save-current-list").addEventListener("click", handlers.onSaveList);

  container.querySelectorAll(".sample-basket-btn").forEach((btn) => {
    btn.addEventListener("click", () => handlers.onLoadSampleBasket(btn.dataset.basketId));
  });
}
