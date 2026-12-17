import { apiFetch, escapeHtml } from "../utils.js";

export function formatLocationStatus(location, meta) {
  if (meta && meta.label && (location?.pincode || location?.city)) {
    return meta.label;
  }
  if (location?.city && location?.pincode) {
    return `${location.city} (${location.pincode})`;
  }
  if (location?.pincode) {
    return `PIN ${location.pincode}`;
  }
  if (location?.city) {
    return location.city;
  }
  return "All India";
}

export function formatLocationHelper(location, meta) {
  if (!(location?.pincode || location?.city)) {
    return "Optional — detect or type a 6-digit PIN code to check delivery & ETA (blank searches All India).";
  }
  if (meta?.source === "gps") {
    return "Detected from your device GPS location.";
  }
  if (meta?.source === "ip") {
    return "Auto-detected from network location. Click Detect Location for GPS accuracy or edit PIN.";
  }
  return "Checks dealer deliverability, quick-commerce availability & ETA for this PIN code.";
}

export function renderSearchPage(container, state, handlers) {
  const { products, location, locationMeta, isDetectingLocation, sampleBaskets, isComparing } = state;
  const hasLoc = Boolean(location?.city || location?.pincode);

  container.innerHTML = `
    <div class="center-card">
      <h2 class="hero-title">What would you like to buy?</h2>
      <p class="hero-subtitle">
        Enter one or more products and your delivery PIN code to compare websites, dealers, reviews, and landed cost.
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
            <input id="prod-name-input" class="input" type="text" placeholder="Search product (e.g. rice, tshirt, shoes, iphone, laptop)..." />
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
          <span>Delivery PIN Code</span>
          <span id="loc-status-pill" class="pill ${hasLoc ? "pill-success" : "pill-neutral"}">
            ${escapeHtml(formatLocationStatus(location, locationMeta))}
          </span>
        </div>

        <div class="pincode-row">
          <input
            id="loc-pincode"
            class="input"
            type="text"
            inputmode="numeric"
            maxlength="6"
            placeholder="Enter 6-digit PIN code (or auto-detect)"
            value="${escapeHtml(location.pincode || "")}"
          />
          <button
            id="btn-detect-loc"
            class="btn btn-secondary"
            type="button"
            ${isDetectingLocation ? "disabled" : ""}
          >
            ${isDetectingLocation ? "Detecting..." : "Detect Location"}
          </button>
          <button
            id="btn-clear-loc"
            class="btn btn-ghost btn-sm"
            type="button"
            title="Clear PIN code (All India)"
            ${hasLoc ? "" : "hidden"}
          >
            Clear
          </button>
        </div>

        <div id="loc-helper-text" class="small muted" style="margin-top:6px;">
          ${escapeHtml(formatLocationHelper(location, locationMeta))}
        </div>
      </div>

      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-top:24px;">
        <button id="btn-quick-compare" class="btn btn-secondary" type="button" ${
          isComparing ? "disabled" : ""
        }>
          Compare All Available Stores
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
  const detectBtn = container.querySelector("#btn-detect-loc");
  const clearBtn = container.querySelector("#btn-clear-loc");
  let locTimer = null;

  pinEl.addEventListener("input", () => {
    const cleaned = pinEl.value.replace(/\D/g, "").slice(0, 6);
    if (pinEl.value !== cleaned) pinEl.value = cleaned;
    clearTimeout(locTimer);
    if (!cleaned) {
      handlers.onPincodeInput("");
      return;
    }
    if (cleaned.length === 6) {
      handlers.onPincodeInput(cleaned);
    } else {
      locTimer = setTimeout(() => handlers.onPincodeInput(cleaned, { partial: true }), 80);
    }
  });

  detectBtn.addEventListener("click", handlers.onDetectLocation);
  clearBtn.addEventListener("click", () => {
    clearTimeout(locTimer);
    handlers.onClearLocation();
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
