import { renderBasketOptimizer } from "./components/basketOptimizer.js";
import { renderCompareTray, renderSideCompareModal } from "./components/compareDrawer.js";
import { openCustomOfferModal } from "./components/customOfferModal.js";
import { renderDealerMatrix } from "./components/dealerMatrix.js";
import { renderFilterBar } from "./components/filterBar.js";
import { renderProductQueue } from "./components/productQueue.js";
import { openSavedListsModal, openSettingsModal } from "./components/settingsModal.js";
import { renderSiteSelector } from "./components/siteSelector.js";
import { renderWinnerSummary } from "./components/winnerSummary.js";
import { apiFetch, escapeHtml, formatMoney, showToast } from "./utils.js";

const state = {
  sites: [],
  selectedSites: ["flipkart", "amazon_in", "croma", "reliance_digital", "vijay_sales"],
  showAddSiteForm: false,
  location: { city: "Bengaluru", pincode: "560001" },
  products: [
    { name: "Apple iPhone 16", variant: "128GB", quantity: 1, max_budget: null },
  ],
  sampleBaskets: [],
  weights: {
    cost_weight: 0.5,
    review_weight: 0.5,
    product_vs_dealer_split: 0.6,
    apply_bank_discount: true,
  },
  filters: {
    in_stock_only: true,
    deliverable_only: true,
    min_product_rating: 0,
    min_dealer_rating: 0,
    assured_only: false,
    max_delivery_days: null,
    include_demo: true,
    include_live_api: true,
    include_manual: true,
  },
  currency: "INR",
  capabilities: {},
  isComparing: false,
  comparison: null,
  activeProductIdx: 0,
  tableSiteFilter: "all",
  tableSort: "rank",
  showFilteredOffers: false,
  pinnedOfferIds: [],
};

let rescoreTimer = null;

function renderControlPanels() {
  renderProductQueue(document.getElementById("panel-products"), state, {
    onLocationChange: (loc, fromTyping = false) => {
      state.location = loc;
      if (!fromTyping) {
        renderProductQueue(document.getElementById("panel-products"), state, queueHandlersProxy());
      }
      if (state.comparison) scheduleRescore();
    },
    onAddProduct: (prod) => {
      state.products.push(prod);
      renderControlPanels();
    },
    onUpdateQty: (idx, delta) => {
      const target = state.products[idx];
      if (!target) return;
      target.quantity = Math.max(1, Math.min(50, target.quantity + delta));
      renderControlPanels();
    },
    onRemoveProduct: (idx) => {
      state.products.splice(idx, 1);
      renderControlPanels();
    },
    onRunCompare: runComparison,
    onLoadSampleBasket: (basketId) => {
      const b = state.sampleBaskets.find((item) => item.id === basketId);
      if (!b) return;
      state.products = b.products.map((p) => ({ ...p, max_budget: null }));
      renderControlPanels();
      runComparison();
    },
    onSaveList: async () => {
      const name = window.prompt("Name for this shopping list:", "My Comparison List");
      if (!name || !name.trim()) return;
      try {
        await apiFetch("/api/lists", {
          method: "POST",
          body: JSON.stringify({
            name: name.trim(),
            products: state.products,
            selected_sites: state.selectedSites,
            location: state.location,
            weights: state.weights,
          }),
        });
        showToast("Shopping list saved!", "success");
      } catch (err) {
        showToast(err.message, "danger");
      }
    },
  });

  renderSiteSelector(document.getElementById("panel-sites"), state, {
    onToggleSite: (siteId) => {
      const idx = state.selectedSites.indexOf(siteId);
      if (idx >= 0) {
        if (state.selectedSites.length === 1) {
          showToast("Keep at least one website selected.", "warning");
          return;
        }
        state.selectedSites.splice(idx, 1);
      } else {
        state.selectedSites.push(siteId);
      }
      renderControlPanels();
    },
    onSetSites: (ids) => {
      state.selectedSites = ids;
      renderControlPanels();
    },
    onToggleAddSiteForm: () => {
      state.showAddSiteForm = !state.showAddSiteForm;
      renderControlPanels();
    },
    onAddCustomSite: async ({ name, domain }) => {
      try {
        const res = await apiFetch("/api/sites", {
          method: "POST",
          body: JSON.stringify({ name, domain }),
        });
        state.sites.push(res.site);
        state.selectedSites.push(res.site.id);
        state.showAddSiteForm = false;
        renderControlPanels();
        showToast(`Added ${res.site.name}`, "success");
      } catch (err) {
        showToast(err.message, "danger");
      }
    },
  });

  renderFilterBar(document.getElementById("panel-filters"), state, {
    onWeightsChange: (nextWeights) => {
      state.weights = nextWeights;
      renderFilterBar(document.getElementById("panel-filters"), state, filterHandlersProxy());
      if (state.comparison) scheduleRescore();
    },
    onFiltersChange: (nextFilters) => {
      state.filters = nextFilters;
      renderFilterBar(document.getElementById("panel-filters"), state, filterHandlersProxy());
      if (state.comparison) scheduleRescore();
    },
  });
}

function queueHandlersProxy() {
  return {
    onLocationChange: (loc, fromTyping = false) => {
      state.location = loc;
      if (!fromTyping) {
        renderProductQueue(document.getElementById("panel-products"), state, queueHandlersProxy());
      }
      if (state.comparison) scheduleRescore();
    },
    onAddProduct: (prod) => {
      state.products.push(prod);
      renderControlPanels();
    },
    onUpdateQty: (idx, delta) => {
      const target = state.products[idx];
      if (!target) return;
      target.quantity = Math.max(1, Math.min(50, target.quantity + delta));
      renderControlPanels();
    },
    onRemoveProduct: (idx) => {
      state.products.splice(idx, 1);
      renderControlPanels();
    },
    onRunCompare: runComparison,
    onLoadSampleBasket: (basketId) => {
      const b = state.sampleBaskets.find((item) => item.id === basketId);
      if (!b) return;
      state.products = b.products.map((p) => ({ ...p, max_budget: null }));
      renderControlPanels();
      runComparison();
    },
    onSaveList: async () => {
      const name = window.prompt("Name for this shopping list:", "My Comparison List");
      if (!name || !name.trim()) return;
      await apiFetch("/api/lists", {
        method: "POST",
        body: JSON.stringify({
          name: name.trim(),
          products: state.products,
          selected_sites: state.selectedSites,
          location: state.location,
          weights: state.weights,
        }),
      });
      showToast("Shopping list saved!", "success");
    },
  };
}

function filterHandlersProxy() {
  return {
    onWeightsChange: (nextWeights) => {
      state.weights = nextWeights;
      renderFilterBar(document.getElementById("panel-filters"), state, filterHandlersProxy());
      if (state.comparison) scheduleRescore();
    },
    onFiltersChange: (nextFilters) => {
      state.filters = nextFilters;
      renderFilterBar(document.getElementById("panel-filters"), state, filterHandlersProxy());
      if (state.comparison) scheduleRescore();
    },
  };
}

function getPinnedOfferObjects() {
  if (!state.comparison) return [];
  const activeProd = state.comparison.products[state.activeProductIdx];
  if (!activeProd) return [];
  const byId = new Map(activeProd.offers.map((o) => [o.offer.id, o]));
  return state.pinnedOfferIds.map((id) => byId.get(id)).filter(Boolean);
}

function renderResults() {
  const root = document.getElementById("results-root");
  const alertsEl = document.getElementById("global-alerts");
  const exportControls = document.getElementById("export-controls");

  if (!state.comparison) {
    exportControls.hidden = true;
    alertsEl.innerHTML = "";
    root.innerHTML = `
      <div class="hero-empty">
        <h2>Compare Products Across Sites &amp; Dealers</h2>
        <p>
          Add the products you want to buy, set your delivery PIN code to verify serviceability,
          choose websites like Flipkart, Amazon.in, and Croma, and get an explainable ranking across every seller.
        </p>
        <div style="display:flex;justify-content:center;gap:10px;flex-wrap:wrap;">
          <button id="btn-hero-compare-now" class="btn btn-primary" type="button">
            Compare Queued Item (${escapeHtml(state.products[0]?.name || "Sample")})
          </button>
        </div>
        <div class="basket-launch-grid">
          ${state.sampleBaskets
            .map(
              (b) => `
            <div class="basket-launch-card" data-launch-basket="${escapeHtml(b.id)}">
              <strong>${escapeHtml(b.name)}</strong>
              <p class="small muted" style="margin:6px 0 0;">${escapeHtml(b.description)}</p>
            </div>
          `
            )
            .join("")}
        </div>
      </div>
    `;
    root.querySelector("#btn-hero-compare-now").addEventListener("click", runComparison);
    root.querySelectorAll("[data-launch-basket]").forEach((card) => {
      card.addEventListener("click", () => {
        const b = state.sampleBaskets.find((item) => item.id === card.dataset.launchBasket);
        if (!b) return;
        state.products = b.products.map((p) => ({ ...p, max_budget: null }));
        renderControlPanels();
        runComparison();
      });
    });
    renderCompareTray(document.getElementById("compare-tray"), [], {});
    return;
  }

  const cmp = state.comparison;
  exportControls.hidden = false;
  const currency = cmp.currency || state.currency;

  const sourcesText = cmp.data_sources_used.length
    ? cmp.data_sources_used.join(", ")
    : "no matching listings";

  alertsEl.innerHTML = `
    <div class="alert alert-info" style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
      <span>
        📍 Delivery Location: <strong>${escapeHtml(cmp.resolved_location_label || "All India")}</strong>
        · Sources: <strong>${escapeHtml(sourcesText)}</strong>
      </span>
      <span class="small muted">Weights: ${Math.round(cmp.weights.cost_weight * 100)}% Cost / ${Math.round(
    cmp.weights.review_weight * 100
  )}% Review</span>
    </div>
    ${(cmp.warnings || []).map((w) => `<div class="alert alert-warning">${escapeHtml(w)}</div>`).join("")}
  `;

  if (state.activeProductIdx >= cmp.products.length) state.activeProductIdx = 0;
  const activeProduct = cmp.products[state.activeProductIdx];

  const tabsHtml =
    cmp.products.length > 1
      ? `
      <div class="product-tabs">
        ${cmp.products
          .map((p, idx) => {
            const best = p.best_overall;
            return `
            <button class="product-tab ${idx === state.activeProductIdx ? "active" : ""}" data-tab-idx="${idx}" type="button">
              <div style="font-weight:700;font-size:13px;">${escapeHtml(p.query.name)}</div>
              <div class="small muted" style="margin-top:2px;">
                ${
                  best
                    ? `${formatMoney(best.effective_unit_cost, currency)} · ${escapeHtml(
                        best.offer.site_name
                      )} (${escapeHtml(best.offer.dealer_name)})`
                    : "No deliverable offer"
                }
              </div>
            </button>
          `;
          })
          .join("")}
      </div>
    `
      : "";

  root.innerHTML = `
    ${renderBasketOptimizer(cmp.basket_strategies, currency, cmp.resolved_location_label)}
    ${tabsHtml}
    ${activeProduct ? renderWinnerSummary(activeProduct, currency) : ""}
    <div id="dealer-matrix-root"></div>
  `;

  root.querySelectorAll("[data-tab-idx]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.activeProductIdx = Number(btn.dataset.tabIdx);
      state.tableSiteFilter = "all";
      state.pinnedOfferIds = [];
      renderResults();
    });
  });

  if (activeProduct) {
    renderDealerMatrix(document.getElementById("dealer-matrix-root"), activeProduct, {
      currency,
      tableSiteFilter: state.tableSiteFilter,
      tableSort: state.tableSort,
      showFilteredOffers: state.showFilteredOffers,
      pinnedOfferIds: state.pinnedOfferIds,
    }, {
      onSiteFilterChange: (sid) => {
        state.tableSiteFilter = sid;
        renderResults();
      },
      onSortChange: (sortKey) => {
        state.tableSort = sortKey;
        renderResults();
      },
      onToggleShowFiltered: (show) => {
        state.showFilteredOffers = show;
        renderResults();
      },
      onTogglePin: (offerId) => {
        const idx = state.pinnedOfferIds.indexOf(offerId);
        if (idx >= 0) {
          state.pinnedOfferIds.splice(idx, 1);
        } else {
          if (state.pinnedOfferIds.length >= 4) {
            showToast("You can pin up to 4 dealers at a time.", "warning");
            return;
          }
          state.pinnedOfferIds.push(offerId);
        }
        renderResults();
      },
      onDeleteManualOffer: async (offerId) => {
        try {
          await apiFetch(`/api/offers/custom/${offerId}`, { method: "DELETE" });
          showToast("Custom offer deleted.", "info");
          await runComparison();
        } catch (err) {
          showToast(err.message, "danger");
        }
      },
    });
  }

  const pinnedObjs = getPinnedOfferObjects();
  renderCompareTray(document.getElementById("compare-tray"), pinnedObjs, {
    onOpenCompareModal: () =>
      renderSideCompareModal(document.getElementById("modal-root"), pinnedObjs, currency, () => {
        document.getElementById("modal-root").innerHTML = "";
      }),
    onClearPins: () => {
      state.pinnedOfferIds = [];
      renderResults();
    },
  });
}

async function runComparison() {
  if (!state.products.length || !state.selectedSites.length) return;
  state.isComparing = true;
  renderControlPanels();
  try {
    const resp = await apiFetch("/api/compare", {
      method: "POST",
      body: JSON.stringify({
        products: state.products,
        selected_sites: state.selectedSites,
        location: state.location,
        weights: state.weights,
        filters: state.filters,
      }),
    });
    state.comparison = resp;
    state.activeProductIdx = 0;
    state.tableSiteFilter = "all";
    state.pinnedOfferIds = [];
    renderResults();
  } catch (err) {
    showToast(err.message, "danger");
  } finally {
    state.isComparing = false;
    renderControlPanels();
  }
}

function scheduleRescore() {
  if (!state.comparison) return;
  clearTimeout(rescoreTimer);
  rescoreTimer = setTimeout(async () => {
    try {
      const updated = await apiFetch("/api/rescore", {
        method: "POST",
        body: JSON.stringify({
          comparison_id: state.comparison.comparison_id,
          location: state.location,
          weights: state.weights,
          filters: state.filters,
        }),
      });
      state.comparison = updated;
      renderResults();
    } catch (err) {
      showToast(err.message, "danger");
    }
  }, 140);
}

async function refreshStatusAndSites() {
  const [health, sitesData, sugData] = await Promise.all([
    apiFetch("/api/health"),
    apiFetch("/api/sites"),
    apiFetch("/api/catalog/suggestions"),
  ]);
  state.sites = sitesData.sites;
  state.sampleBaskets = sugData.sample_baskets || [];
  state.capabilities = health.capabilities || {};
  state.currency = (health.settings && health.settings.currency) || "INR";

  const badge = document.getElementById("mode-badge");
  if (state.capabilities.live_api) {
    badge.textContent = "Live API + Demo + Custom";
    badge.className = "pill pill-success";
  } else {
    badge.textContent = "Demo + Custom Ready";
    badge.className = "pill pill-info";
  }
}

async function init() {
  // Restore theme
  const savedTheme = localStorage.getItem("dealscope_theme") || "light";
  document.documentElement.setAttribute("data-theme", savedTheme);
  document.getElementById("btn-toggle-theme").textContent =
    savedTheme === "dark" ? "Light Mode" : "Dark Mode";

  document.getElementById("btn-toggle-theme").addEventListener("click", () => {
    const current = document.documentElement.getAttribute("data-theme");
    const next = current === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem("dealscope_theme", next);
    document.getElementById("btn-toggle-theme").textContent =
      next === "dark" ? "Light Mode" : "Dark Mode";
  });

  document.getElementById("btn-open-custom-offer").addEventListener("click", () => {
    openCustomOfferModal(document.getElementById("modal-root"), state, {
      onSavedCustomOffer: (queryName, siteId) => {
        if (!state.selectedSites.includes(siteId)) state.selectedSites.push(siteId);
        if (!state.products.some((p) => p.name.toLowerCase() === queryName.toLowerCase())) {
          state.products.push({ name: queryName, variant: "", quantity: 1, max_budget: null });
        }
        renderControlPanels();
        runComparison();
      },
    });
  });

  document.getElementById("btn-open-saved").addEventListener("click", () => {
    openSavedListsModal(document.getElementById("modal-root"), {
      onLoadSavedList: (saved) => {
        state.products = saved.products;
        state.selectedSites = saved.selected_sites;
        if (saved.location) state.location = saved.location;
        if (saved.weights) state.weights = saved.weights;
        renderControlPanels();
        runComparison();
      },
      onLoadHistory: (payload) => {
        state.comparison = payload;
        if (payload.location) state.location = payload.location;
        if (payload.weights) state.weights = payload.weights;
        if (payload.filters) state.filters = payload.filters;
        state.products = payload.products.map((p) => p.query);
        state.selectedSites = payload.selected_sites;
        state.activeProductIdx = 0;
        renderControlPanels();
        renderResults();
      },
    });
  });

  document.getElementById("btn-open-settings").addEventListener("click", () => {
    openSettingsModal(document.getElementById("modal-root"), {
      onSettingsUpdated: async () => {
        await refreshStatusAndSites();
        if (state.comparison) runComparison();
      },
    });
  });

  document.getElementById("btn-export-csv").addEventListener("click", () => {
    if (!state.comparison) return;
    window.open(`/api/export/${state.comparison.comparison_id}?format=csv`, "_blank");
  });

  document.getElementById("btn-export-json").addEventListener("click", () => {
    if (!state.comparison) return;
    window.open(`/api/export/${state.comparison.comparison_id}?format=json`, "_blank");
  });

  try {
    await refreshStatusAndSites();
    renderControlPanels();
    renderResults();
  } catch (err) {
    showToast(`Failed to initialize app: ${err.message}`, "danger");
  }
}

init();
