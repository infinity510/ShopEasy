import { apiFetch, escapeHtml } from "../utils.js";

const QUICK_LOCATIONS = [
  { label: "Bengaluru (560001)", city: "Bengaluru", pincode: "560001" },
  { label: "Mumbai (400001)", city: "Mumbai", pincode: "400001" },
  { label: "Delhi (110001)", city: "New Delhi", pincode: "110001" },
  { label: "Kolkata (700001)", city: "Kolkata", pincode: "700001" },
  { label: "Jaipur (302001)", city: "Jaipur", pincode: "302001" },
  { label: "Shillong (793001)", city: "Shillong", pincode: "793001" },
];

export function renderSearchPage(container, state, handlers) {
  const { products, location, sampleBaskets, isComparing } = state;

  container.innerHTML = `
    <div class="center-card">
      <h2 class="hero-title">What would you like to buy?</h2>
      <p class="hero-subtitle">
        Enter one or more products and your delivery location to compare websites, dealers, reviews, and landed cost.
      </p>

      <div class="step-block">
        <div class="step-block-label">
          <span>Product(s)</span>
          ${
            products.length
              ? `<button id="btn-save-current-list" class="btn btn-ghost btn-sm" type="button">Save List</button>`
              : ""
          }
        </div>

        <form id="add-product-form" class="search-row" autocomplete="off">
          <div class="autocomplete-wrap">
            <input id="prod-name-input" class="input" type="text" placeholder="Search product (e.g. iPhone 16, Sony XM5, Headphones, Laptop)..." />
            <div id="prod-suggestions" class="suggestions-menu" hidden></div>
          </div>
          <input id="prod-qty-input" class="input" type="number" min="1" max="50" value="1" title="Quantity" />
          <button class="btn btn-secondary" type="submit">+ Add</button>
        </form>

        <div class="product-pills-row" id="product-queue-items">
          ${
            products.length
              ? products
                  .map(
                    (p, idx) => `
              <span class="product-pill">
                <span>${escapeHtml(p.name)}</span>
                <button class="pill-qty-btn" type="button" data-action="dec" data-idx="${idx}" aria-label="Decrease quantity">-</button>
                <span class="mono">${p.quantity}</span>
                <button class="pill-qty-btn" type="button" data-action="inc" data-idx="${idx}" aria-label="Increase quantity">+</button>
                <button class="pill-qty-btn" type="button" data-action="remove" data-idx="${idx}" aria-label="Remove product">✕</button>
              </span>
            `
                  )
                  .join("")
              : `<span class="small muted">Tip: Type a product above and click Next, or click + Add for multiple items.</span>`
          }
        </div>
      </div>

      <div class="step-block">
        <div class="step-block-label">
          <span>Delivery Location (Checks Deliverability &amp; ETA)</span>
          <span id="loc-status-pill" class="pill ${
            location.city || location.pincode ? "pill-success" : "pill-neutral"
          }">
            ${escapeHtml(
              location.city && location.pincode
                ? `${location.city} (${location.pincode})`
                : location.city || location.pincode || "All India"
            )}
          </span>
        </div>

        <div class="form-grid-2">
          <div>
            <label class="field-label" for="loc-pincode">PIN Code (6 digits)</label>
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

        <div class="sample-baskets" style="margin-top:10px;">
          ${QUICK_LOCATIONS.map(
            (loc) => `
            <button class="chip-btn quick-loc-btn" type="button" data-city="${escapeHtml(
              loc.city
            )}" data-pin="${escapeHtml(loc.pincode)}">${escapeHtml(loc.label)}</button>
          `
          ).join("")}
          <button class="chip-btn" id="btn-clear-loc" type="button">All India</button>
        </div>
      </div>

      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-top:24px;">
        <button id="btn-quick-compare" class="btn btn-secondary" type="button" ${
          isComparing ? "disabled" : ""
        }>
          Skip &amp; Compare on Popular Sites
        </button>
        <button id="btn-next-sites" class="btn btn-primary btn-lg" type="button" ${
          isComparing ? "disabled" : ""
        }>
          Next: Choose Websites →
        </button>
      </div>

      ${
        sampleBaskets.length
          ? `
        <div class="divider" style="margin:22px 0 14px;"></div>
        <div class="sample-baskets">
          <span class="small muted">Quick Bundles:</span>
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
      `
          : ""
      }
    </div>
  `;

  const pinEl = container.querySelector("#loc-pincode");
  const cityEl = container.querySelector("#loc-city");
  const locPill = container.querySelector("#loc-status-pill");
  let locTimer = null;
  const triggerLocUpdate = () => {
    const nextLoc = {
      pincode: pinEl.value.trim(),
      city: cityEl.value.trim(),
    };
    locPill.textContent =
      nextLoc.city && nextLoc.pincode
        ? `${nextLoc.city} (${nextLoc.pincode})`
        : nextLoc.city || nextLoc.pincode || "All India";
    locPill.className = `pill ${nextLoc.city || nextLoc.pincode ? "pill-success" : "pill-neutral"}`;
    clearTimeout(locTimer);
    locTimer = setTimeout(() => handlers.onLocationChange(nextLoc, true), 260);
  };
  pinEl.addEventListener("input", triggerLocUpdate);
  cityEl.addEventListener("input", triggerLocUpdate);

  container.querySelectorAll(".quick-loc-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      handlers.onLocationChange({ city: btn.dataset.city, pincode: btn.dataset.pin }, false);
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
    sugTimer = setTimeout(() => showSuggestions(nameInput.value), 150);
  });
  nameInput.addEventListener("blur", () => {
    setTimeout(() => {
      sugMenu.hidden = true;
    }, 180);
  });

  const readDraft = () => {
    const name = nameInput.value.trim();
    if (!name) return null;
    const quantity = Math.max(1, parseInt(container.querySelector("#prod-qty-input").value || "1", 10));
    return { name, variant: "", quantity, max_budget: null };
  };

  container.querySelector("#add-product-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const draft = readDraft();
    if (draft) handlers.onAddProduct(draft);
  });

  container.querySelector("#btn-next-sites").addEventListener("click", () => {
    const draft = readDraft();
    if (draft) handlers.onAddProduct(draft, true);
    if (draft || products.length) {
      handlers.onGoToSites();
    } else {
      nameInput.focus();
    }
  });

  container.querySelector("#btn-quick-compare").addEventListener("click", () => {
    const draft = readDraft();
    if (draft) {
      handlers.onAddProductAndCompare(draft);
    } else if (products.length) {
      handlers.onRunCompare();
    } else {
      nameInput.focus();
    }
  });

  container.querySelectorAll("[data-action]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const idx = Number(btn.dataset.idx);
      const act = btn.dataset.action;
      if (act === "inc") handlers.onUpdateQty(idx, 1);
      if (act === "dec") handlers.onUpdateQty(idx, -1);
      if (act === "remove") handlers.onRemoveProduct(idx);
    });
  });

  const saveBtn = container.querySelector("#btn-save-current-list");
  if (saveBtn) saveBtn.addEventListener("click", handlers.onSaveList);

  container.querySelectorAll(".sample-basket-btn").forEach((btn) => {
    btn.addEventListener("click", () => handlers.onLoadSampleBasket(btn.dataset.basketId));
  });
}
