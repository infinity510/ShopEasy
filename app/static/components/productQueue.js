import { apiFetch, escapeHtml, renderSearchLoadingBanner, renderSiteMonogram } from "../utils.js";

const PREVIEW_STORE_IDS = [
  "flipkart",
  "amazon_in",
  "blinkit",
  "zepto",
  "bigbasket",
  "milkbasket",
  "dmart_ready",
  "jiomart",
  "myntra",
  "ajio",
  "nykaa",
  "croma",
];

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

export function formatLocationHelper(location, meta, preferences = {}) {
  const savedLoc = preferences?.location || {};
  const savedLabel =
    savedLoc.city && savedLoc.pincode
      ? `${savedLoc.city} (${savedLoc.pincode})`
      : savedLoc.pincode || savedLoc.city || "";
  if (!(location?.pincode || location?.city)) {
    return savedLabel
      ? `Saved Preference (${savedLabel}) will be used automatically unless you enter another PIN/city.`
      : "Enter a 6-digit PIN code or Indian city name (blank searches All India).";
  }
  if (meta?.corrected_from) {
    return `Matched closest city for "${meta.corrected_from}" → checking stores & delivery ETA.`;
  }
  if (meta?.source === "gps") {
    return "Detected from your device GPS location.";
  }
  if (meta?.source === "ip") {
    return "Auto-detected from network location. Click Detect Location for GPS accuracy or edit PIN/city.";
  }
  if (meta?.source === "saved") {
    return "Using your saved default location from Shopping Preferences.";
  }
  return "Checks store deliverability, quick-commerce availability & ETA for this location.";
}

export function renderSearchPage(container, state, handlers) {
  const {
    products,
    location,
    locationMeta,
    locationInputDraft,
    preferences,
    isDetectingLocation,
    isComparing,
    sites = [],
  } = state;
  const hasLoc = Boolean(location?.city || location?.pincode);
  const inputDisplayValue =
    locationInputDraft != null && locationInputDraft !== ""
      ? locationInputDraft
      : location?.pincode || location?.city || "";
  const siteById = new Map((sites || []).map((s) => [s.id, s]));
  const previewStores = PREVIEW_STORE_IDS.map((id) => siteById.get(id)).filter(Boolean);

  const categoryTips = [
    {
      id: "groceries",
      title: "Groceries &amp; Staples",
      subtitle: "Atta, rice, veggies, dairy &amp; daily essentials",
      badge: "Compare Fast Delivery",
      image: "/static/assets/cat-groceries.jpg",
      placeholder: "Try: Basmati Rice 1kg, Tata Besan, Fresh Apples, Amul Butter...",
      hint: "Tip: Search in English or Hinglish (like chini, aata, dal) — we compare pack prices &amp; quick-delivery fees.",
    },
    {
      id: "fashion",
      title: "Fashion &amp; Footwear",
      subtitle: "Browse store photos, styles, sizes &amp; best prices",
      badge: "Visual Style Picker",
      image: "/static/assets/cat-fashion.jpg",
      placeholder: "Try: Cotton Kurti, Slim Fit Jeans, Men's Casual Shirt, Sneakers...",
      hint: "Tip: Clothing &amp; shoe searches let you preview live store style photos and pick your fit before comparing.",
    },
    {
      id: "electronics",
      title: "Electronics &amp; Audio",
      subtitle: "Earbuds, smartwatches, phones &amp; accessories",
      badge: "Warranty &amp; Bank Offers",
      image: "/static/assets/cat-electronics.jpg",
      placeholder: "Try: Wireless Earbuds, Smart Watch, Power Bank, Bluetooth Speaker...",
      hint: "Tip: Compare warranty terms, bank card discounts &amp; genuine seller ratings side by side.",
    },
    {
      id: "beauty",
      title: "Beauty &amp; Personal Care",
      subtitle: "Skincare, haircare, sunscreens &amp; grooming",
      badge: "Genuine Sellers",
      image: "/static/assets/cat-beauty.jpg",
      placeholder: "Try: Vitamin C Serum, Sunscreen SPF 50, Gentle Face Wash...",
      hint: "Tip: Filter by pack size and compare verified beauty stores alongside multi-category marketplaces.",
    },
  ];

  container.innerHTML = `
    <div class="search-hero-wrap">
      <section class="hero-banner-card">
        <div class="hero-copy-col">
          <span class="pill pill-info hero-eyebrow">🇮🇳 Compare India’s Top 21 Shopping Apps</span>
          <h2 class="search-hero-title">
            Find the Lowest Price &amp; <span class="hero-gradient-text">Best Seller</span> Near You
          </h2>
          <p class="search-hero-subtitle">
            Check real checkout prices, bank offers, delivery fees &amp; genuine customer ratings for your PIN code — all in one simple view.
          </p>
          <div class="hero-benefit-pills">
            <span class="hero-benefit-pill">✓ True Final Price</span>
            <span class="hero-benefit-pill">✓ Local PIN Availability</span>
            <span class="hero-benefit-pill">✓ Direct Store Links</span>
          </div>
        </div>
        <div class="hero-visual-col">
          <div class="hero-visual-frame">
            <img
              class="hero-visual-img"
              src="/static/assets/hero-showcase.jpg"
              alt="Compare groceries, fashion, electronics and beauty across top Indian stores"
            />
            <div class="hero-visual-caption">
              <span class="hero-visual-dot" aria-hidden="true"></span>
              <span>Smart savings across daily essentials, fashion &amp; tech</span>
            </div>
          </div>
        </div>
      </section>

      <div class="center-card search-stage-card">
        <div class="search-field-card search-field-card--product" id="product-entry-card">
          <div class="step-block-label">
            <span>What do you want to buy?</span>
            ${
              products.length
                ? `<span style="display:inline-flex;gap:6px;align-items:center;">
                    <button id="btn-save-current-list" class="btn btn-ghost btn-sm" type="button">Save List</button>
                    <button id="btn-clear-products" class="btn btn-ghost btn-sm" type="button" title="Clear all products">Clear All</button>
                  </span>`
                : `<span class="small muted" style="font-weight:500;">Works in English or Hinglish (e.g. chini, atta, shoes)</span>`
            }
          </div>

          <form id="add-product-form" class="search-row" autocomplete="off">
            <div class="autocomplete-wrap">
              <input id="prod-name-input" class="input input-lg" type="text" placeholder="Type product name (e.g. India Gate rice 1kg, chini, cotton t-shirt, earbuds)..." />
              <div id="prod-suggestions" class="suggestions-menu" hidden></div>
            </div>
            <button class="btn btn-secondary btn-lg-secondary" type="submit">+ Add Item</button>
          </form>

          <div class="product-pills-row" id="product-queue-items">
            ${
              products.length
                ? products
                    .map(
                      (p, idx) => `
                <span class="product-pill">
                  <span>${escapeHtml(p.name)}</span>
                  ${
                    p.limited_stock_label
                      ? `<span class="pill pill-warning">${escapeHtml(p.limited_stock_label)}</span>`
                      : ""
                  }
                  <button class="pill-qty-btn" type="button" data-action="remove" data-idx="${idx}" aria-label="Remove product">✕</button>
                </span>
              `
                    )
                    .join("")
                : `<span id="search-helper-caption" class="small muted">Type a product and click <strong>Find Best Deals →</strong>, or click <strong>+ Add Item</strong> to compare multiple products.</span>`
            }
          </div>
        </div>

        <div class="search-field-card">
          <div class="step-block-label">
            <span>Delivery PIN Code or City</span>
            <span id="loc-status-pill" class="pill ${hasLoc ? "pill-success" : "pill-neutral"}">
              ${escapeHtml(formatLocationStatus(location, locationMeta))}
            </span>
          </div>

          <div class="pincode-row">
            <input
              id="loc-pincode"
              class="input input-lg"
              type="text"
              placeholder="Enter 6-digit PIN code or city (e.g. 560043, Bengaluru, Mumbai)"
              value="${escapeHtml(inputDisplayValue)}"
            />
            <button
              id="btn-detect-loc"
              class="btn btn-secondary btn-lg-secondary"
              type="button"
              ${isDetectingLocation ? "disabled" : ""}
            >
              ${isDetectingLocation ? "Detecting..." : "📍 Use My Location"}
            </button>
            <button
              id="btn-clear-loc"
              class="btn btn-ghost btn-sm"
              type="button"
              title="Clear location (All India)"
              ${hasLoc || inputDisplayValue ? "" : "hidden"}
            >
              Clear
            </button>
          </div>

          <div id="loc-helper-text" class="small muted" style="margin-top:8px;">
            ${escapeHtml(formatLocationHelper(location, locationMeta, preferences))}
          </div>
        </div>

        <div class="search-cta-row">
          <button id="btn-next-sites" class="btn btn-secondary btn-lg-secondary" type="button" ${
            isComparing ? "disabled" : ""
          }>
            Choose Stores First
          </button>
          <button id="btn-quick-compare" class="btn btn-primary btn-hero-cta" type="button" ${
            isComparing ? "disabled" : ""
          }>
            ${
              isComparing
                ? `<span class="btn-spinner" aria-hidden="true"></span>Finding Best Options...`
                : "Find Best Deals →"
            }
          </button>
        </div>
        ${
          isComparing
            ? renderSearchLoadingBanner(
                state.loadingStage === "compare"
                  ? "Checking live websites & finding best deals..."
                  : "Checking available stores & matching options...",
                "Finding live website prices, stock availability & delivery fees for your PIN code"
              )
            : ""
        }
      </div>

      <section class="category-showcase-section" aria-label="Browse shopping categories">
        <div class="category-showcase-head">
          <h3 class="category-showcase-heading">Shop Smart Across Every Category</h3>
          <span class="small muted">Tap a category card below to tailor your search bar</span>
        </div>
        <div class="category-showcase-grid">
          ${categoryTips
            .map(
              (cat) => `
            <button
              type="button"
              class="category-showcase-card"
              data-category-focus="${cat.id}"
              data-category-placeholder="${escapeHtml(cat.placeholder)}"
              data-category-hint="${escapeHtml(cat.hint)}"
            >
              <img class="category-showcase-bg" src="${cat.image}" alt="" loading="lazy" />
              <span class="category-showcase-scrim" aria-hidden="true"></span>
              <span class="category-showcase-content">
                <span class="category-showcase-badge">${cat.badge}</span>
                <span class="category-showcase-title">${cat.title}</span>
                <span class="category-showcase-sub">${cat.subtitle}</span>
                <span class="category-showcase-cta">Search here ↑</span>
              </span>
            </button>
          `
            )
            .join("")}
        </div>
      </section>

      <div class="trust-highlights" aria-hidden="true">
        <span class="trust-item">✓ Shows real final price with delivery &amp; card offers</span>
        <span class="trust-item">✓ Direct product links &amp; seller ratings</span>
        <span class="trust-item">✓ Only shows stores delivering to your PIN</span>
      </div>

      ${
        previewStores.length
          ? `
        <div class="store-preview-strip" aria-label="Supported Indian shopping sites">
          <div class="store-preview-label">Top Indian stores checked for your PIN code</div>
          <div class="store-preview-logos">
            ${previewStores
              .map(
                (s) => `<span class="store-preview-pill">${renderSiteMonogram(s.id, s.name, sites, true)}<span>${escapeHtml(
                  s.name
                )}</span></span>`
              )
              .join("")}
            <span class="store-preview-pill">+9 more stores</span>
          </div>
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
    const rawVal = pinEl.value;
    const trimmed = rawVal.trim();
    clearTimeout(locTimer);
    if (!trimmed) {
      handlers.onPincodeInput("");
      return;
    }
    if (/^\d{6}$/.test(trimmed)) {
      handlers.onPincodeInput(trimmed);
      return;
    }
    if (/^\d+$/.test(trimmed) && trimmed.length < 6) {
      handlers.onPincodeInput(trimmed, { partial: true });
      return;
    }
    if (trimmed.length >= 3) {
      handlers.onPincodeInput(trimmed, { pendingCity: true });
      locTimer = setTimeout(() => handlers.onPincodeInput(trimmed), 320);
    } else {
      handlers.onPincodeInput(trimmed, { partial: true });
    }
  });
  pinEl.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      clearTimeout(locTimer);
      handlers.onPincodeInput(pinEl.value.trim());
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
  const limitedStockByTitle = new Map();
  let sugTimer = null;

  const showSuggestions = async (q) => {
    try {
      const data = await apiFetch(`/api/catalog/suggestions?q=${encodeURIComponent(q)}`);
      if (!data.suggestions || !data.suggestions.length) {
        sugMenu.hidden = true;
        return;
      }
      for (const s of data.suggestions) {
        if (s.limited_stock_label) {
          limitedStockByTitle.set(String(s.title || "").toLowerCase(), s.limited_stock_label);
        }
      }
      sugMenu.innerHTML = data.suggestions
        .map(
          (s) => `
        <button class="suggestion-item" type="button" data-title="${escapeHtml(s.title)}">
          <span>${escapeHtml(s.title)}</span>
          <span style="display:flex;gap:6px;align-items:center;">
            ${
              s.is_closest_match
                ? `<span class="pill pill-info">Closest match</span>`
                : ""
            }
            ${
              s.limited_stock_label
                ? `<span class="pill pill-warning">${escapeHtml(s.limited_stock_label)}</span>`
                : ""
            }
            <span class="pill pill-neutral">${escapeHtml(s.category)}</span>
          </span>
        </button>
      `
        )
        .join("");
      sugMenu.hidden = false;
      sugMenu.querySelectorAll(".suggestion-item").forEach((itemBtn) => {
        itemBtn.addEventListener("mousedown", (e) => {
          e.preventDefault();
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
    const limited_stock_label = limitedStockByTitle.get(name.toLowerCase()) || "";
    return { name, variant: "", quantity: 1, max_budget: null, preferences: {}, limited_stock_label };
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
    if (draft) handlers.onAddProduct(draft, true);
    if (draft || products.length) {
      handlers.onStartSmartSearch();
    } else {
      nameInput.focus();
    }
  });

  container.querySelectorAll("[data-action='remove']").forEach((btn) => {
    btn.addEventListener("click", () => {
      const idx = Number(btn.dataset.idx);
      handlers.onRemoveProduct(idx);
    });
  });

  container.querySelectorAll("[data-category-focus]").forEach((card) => {
    card.addEventListener("click", () => {
      const nextPh = card.dataset.categoryPlaceholder;
      const nextHint = card.dataset.categoryHint;
      if (nextPh) nameInput.placeholder = nextPh;
      const helperEl = container.querySelector("#search-helper-caption");
      if (helperEl && nextHint) helperEl.innerHTML = nextHint;

      const entryCard = container.querySelector("#product-entry-card");
      if (entryCard) {
        entryCard.classList.remove("is-spotlight");
        void entryCard.offsetWidth;
        entryCard.classList.add("is-spotlight");
      }
      nameInput.scrollIntoView({ behavior: "smooth", block: "center" });
      setTimeout(() => nameInput.focus(), 180);
    });
  });

  const saveBtn = container.querySelector("#btn-save-current-list");
  if (saveBtn) saveBtn.addEventListener("click", handlers.onSaveList);
  const clearProdsBtn = container.querySelector("#btn-clear-products");
  if (clearProdsBtn) clearProdsBtn.addEventListener("click", handlers.onClearProducts);
}
