import { renderAuthHeader } from "./components/authModal.js";
import { renderBasketOptimizer } from "./components/basketOptimizer.js";
import { renderChatWidget } from "./components/chatWidget.js";
import { renderCompareTray, renderSideCompareModal } from "./components/compareDrawer.js";
import { openCustomOfferModal } from "./components/customOfferModal.js";
import { renderDealDetailsPage } from "./components/dealDetails.js";
import { renderDealerMatrix } from "./components/dealerMatrix.js";
import { renderFilterBar } from "./components/filterBar.js";
import {
  formatLocationHelper,
  formatLocationStatus,
  renderSearchPage,
} from "./components/productQueue.js";
import { openSavedListsModal, openSettingsModal } from "./components/settingsModal.js";
import { renderSitesPage } from "./components/siteSelector.js";
import { renderWinnerSummary } from "./components/winnerSummary.js";
import { apiFetch, escapeHtml, formatMoney, showToast } from "./utils.js";

function defaultFilters() {
  return {
    in_stock_only: true,
    deliverable_only: true,
    cod_only: false,
    min_product_rating: 0,
    max_product_rating: 5,
    min_dealer_rating: 0,
    min_product_reviews: 0,
    min_price: null,
    max_price: null,
    selected_brands: [],
    fulfillment_tiers: [],
    assured_only: false,
    max_delivery_days: null,
    include_demo: true,
    include_live_api: true,
    include_manual: true,
  };
}

const state = {
  page: "search", // "search" | "sites" | "results"
  auth: {
    user: { id: "guest", email: "", name: "Guest", picture_url: "", is_authenticated: false },
    google_oauth_configured: false,
    google_gis_configured: false,
    google_client_id: "",
    redirect_uri: "",
    guest_item_counts: { total: 0 },
  },
  sites: [],
  selectedSites: [],
  userDisabledSites: new Set(),
  showAddSiteForm: false,
  showUnavailableSites: false,
  showFiltersDrawer: false,
  showCustomPrice: false,
  basketExpanded: false,
  matrixViewTab: "dealers",
  settings: {},
  sitesLocationKey: "__init__",
  chat: {
    open: false,
    loading: false,
    lastProviderLabel: "Built-in Assistant",
    messages: [
      {
        role: "assistant",
        content:
          "Hi! Ask me anything about the best deal, cheapest seller, review scores, or delivery to your PIN code.",
      },
    ],
  },
  location: { city: "", pincode: "" },
  locationMeta: { source: "none", label: "" },
  locationDirty: false,
  hasSavedLocationPref: false,
  isDetectingLocation: false,
  products: [],
  sampleBaskets: [],
  weights: {
    cost_weight: 0.5,
    review_weight: 0.5,
    product_vs_dealer_split: 0.6,
    apply_bank_discount: true,
  },
  filters: defaultFilters(),
  currency: "INR",
  capabilities: {},
  isComparing: false,
  comparison: null,
  activeProductIdx: 0,
  selectedOfferId: null,
  tableSiteFilter: "all",
  tableSort: "rank",
  showFilteredOffers: false,
  pinnedOfferIds: [],
};

let rescoreTimer = null;
let prefTimer = null;

function locationKeyOf(loc = state.location) {
  return `${loc?.pincode || ""}|${loc?.city || ""}`;
}

function pruneSelectedSitesToDeliverable() {
  const deliverable = state.sites.filter((s) => s.is_deliverable !== false);
  // Automatically include all shopping apps that deliver in this location unless manually unchecked
  state.selectedSites = deliverable
    .map((s) => s.id)
    .filter((id) => !state.userDisabledSites.has(id));
  if (!state.selectedSites.length && deliverable.length) {
    state.userDisabledSites.clear();
    state.selectedSites = deliverable.map((s) => s.id);
  }
}

async function syncSitesForLocation(loc = state.location) {
  const targetKey = locationKeyOf(loc);
  const params = new URLSearchParams();
  if (loc?.pincode) params.set("pincode", loc.pincode);
  if (loc?.city) params.set("city", loc.city);
  const qs = params.toString();
  try {
    const sitesData = await apiFetch(qs ? `/api/sites?${qs}` : "/api/sites");
    if (locationKeyOf(state.location) !== targetKey) return;
    state.sites = sitesData.sites || [];
    state.sitesLocationKey = targetKey;
    pruneSelectedSitesToDeliverable();
    renderStepNav();
    if (state.page === "sites") {
      renderCurrentPage();
    }
  } catch {
    // Non-critical site availability sync
  }
}

async function openSitesStep() {
  if (!state.products.length) return;
  if (state.sitesLocationKey !== locationKeyOf(state.location)) {
    await syncSitesForLocation(state.location);
  }
  navigate("sites");
}

function navigate(page) {
  state.page = page;
  const targetHash = `#/${page}`;
  if (window.location.hash !== targetHash) {
    window.location.hash = targetHash;
  }
  renderApp();
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function persistLocationPreference() {
  clearTimeout(prefTimer);
  prefTimer = setTimeout(async () => {
    try {
      await apiFetch("/api/preferences", {
        method: "POST",
        body: JSON.stringify({ location: state.location }),
      });
    } catch {
      // Non-critical background preference save
    }
  }, 400);
}

function syncLocationElements(updateInput = true) {
  const pinEl = document.getElementById("loc-pincode");
  const pillEl = document.getElementById("loc-status-pill");
  const helperEl = document.getElementById("loc-helper-text");
  const clearBtn = document.getElementById("btn-clear-loc");
  const detectBtn = document.getElementById("btn-detect-loc");

  const hasLoc = Boolean(state.location?.pincode || state.location?.city);
  if (pinEl && updateInput && document.activeElement !== pinEl) {
    pinEl.value = state.location?.pincode || "";
  }
  if (pillEl) {
    pillEl.textContent = formatLocationStatus(state.location, state.locationMeta);
    pillEl.className = `pill ${hasLoc ? "pill-success" : "pill-neutral"}`;
  }
  if (helperEl) {
    helperEl.textContent = formatLocationHelper(state.location, state.locationMeta);
  }
  if (clearBtn) {
    clearBtn.hidden = !hasLoc;
  }
  if (detectBtn) {
    detectBtn.disabled = Boolean(state.isDetectingLocation);
    detectBtn.textContent = state.isDetectingLocation ? "Detecting..." : "Detect Location";
  }
  const resDetectBtn = document.getElementById("btn-res-detect-loc");
  if (resDetectBtn) {
    resDetectBtn.disabled = Boolean(state.isDetectingLocation);
    resDetectBtn.textContent = state.isDetectingLocation ? "Detecting..." : "Auto-detect";
  }
}

async function resolvePincodeIntoState(pin, source = "manual", savePref = true) {
  if (!pin || pin.length !== 6) return;
  try {
    const res = await apiFetch(`/api/location/resolve?pincode=${encodeURIComponent(pin)}`);
    // Ignore stale response if user changed input meanwhile
    if ((state.location?.pincode || "") !== pin) return;
    state.location = { pincode: res.pincode || pin, city: res.city || "" };
    state.locationMeta = { source, label: res.label || "" };
    if (savePref) persistLocationPreference();
    syncLocationElements(false);
    syncSitesForLocation(state.location);
  } catch {
    // Non-critical lookup failure; raw 6-digit PIN still works locally
  }
}

function getBrowserCoordinates(timeoutMs = 7000) {
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) {
      reject(new Error("Browser geolocation is unavailable."));
      return;
    }
    navigator.geolocation.getCurrentPosition(resolve, reject, {
      enableHighAccuracy: false,
      timeout: timeoutMs,
      maximumAge: 300000,
    });
  });
}

async function detectUserLocation({ interactive = true } = {}) {
  if (state.isDetectingLocation) return;
  state.isDetectingLocation = true;
  if (interactive) syncLocationElements(false);

  let data = null;
  try {
    if (interactive) {
      try {
        const pos = await getBrowserCoordinates();
        data = await apiFetch(
          `/api/location/detect?lat=${encodeURIComponent(pos.coords.latitude)}&lon=${encodeURIComponent(
            pos.coords.longitude
          )}`
        );
      } catch {
        data = await apiFetch("/api/location/detect?mode=ip");
      }
    } else {
      data = await apiFetch("/api/location/detect?mode=ip");
    }
  } catch {
    data = { detected: false, message: "Could not detect location automatically." };
  } finally {
    state.isDetectingLocation = false;
  }

  // On passive startup auto-detect, don't overwrite if the user already typed a PIN or cleared it
  if (!interactive && state.locationDirty) {
    return;
  }

  if (data && data.detected && (data.pincode || data.city)) {
    state.location = {
      pincode: data.pincode || "",
      city: data.city || "",
    };
    state.locationMeta = {
      source: data.source || "ip",
      label: data.label || "",
    };
    persistLocationPreference();
    syncLocationElements(true);
    await syncSitesForLocation(state.location);
    if (interactive && (state.page === "results" || state.page === "details") && state.products.length) {
      await runComparison();
    } else if (state.page !== "search") {
      renderApp();
    }
    if (interactive) {
      showToast(`Location set to ${data.label || `${data.city} (${data.pincode})`}`, "success");
    }
  } else {
    if (interactive) {
      syncLocationElements(false);
      showToast(
        (data && data.message) || "Could not auto-detect location. Please enter your 6-digit PIN code.",
        "warning"
      );
      const pinEl = document.getElementById("loc-pincode");
      if (pinEl) pinEl.focus();
    }
  }
}

const searchPageHandlers = {
  onPincodeInput: (pin, opts = {}) => {
    state.locationDirty = true;
    if (!pin) {
      state.location = { city: "", pincode: "" };
      state.locationMeta = { source: "manual", label: "" };
      persistLocationPreference();
      syncLocationElements(false);
      syncSitesForLocation(state.location);
      return;
    }
    if (opts.partial) {
      state.location = { pincode: pin, city: "" };
      state.locationMeta = { source: "manual", label: `Enter 6 digits (${pin}...)` };
      syncLocationElements(false);
      return;
    }
    state.location = { pincode: pin, city: "" };
    state.locationMeta = { source: "manual", label: `Checking PIN ${pin}...` };
    syncLocationElements(false);
    resolvePincodeIntoState(pin, "manual", true);
  },
  onDetectLocation: () => {
    state.locationDirty = true;
    detectUserLocation({ interactive: true });
  },
  onClearLocation: () => {
    state.locationDirty = true;
    state.location = { city: "", pincode: "" };
    state.locationMeta = { source: "manual", label: "" };
    persistLocationPreference();
    syncLocationElements(true);
    syncSitesForLocation(state.location);
    const pinEl = document.getElementById("loc-pincode");
    if (pinEl) pinEl.focus();
  },
  onAddProduct: (prod, silent = false) => {
    const exists = state.products.some(
      (p) => p.name.trim().toLowerCase() === prod.name.trim().toLowerCase()
    );
    if (!exists) state.products.push(prod);
    if (!silent) renderCurrentPage();
  },
  onAddProductAndCompare: (prod) => {
    const exists = state.products.some(
      (p) => p.name.trim().toLowerCase() === prod.name.trim().toLowerCase()
    );
    if (!exists) state.products.push(prod);
    runComparison();
  },
  onUpdateQty: (idx, delta) => {
    const target = state.products[idx];
    if (!target) return;
    target.quantity = Math.max(1, Math.min(50, target.quantity + delta));
    renderCurrentPage();
  },
  onRemoveProduct: (idx) => {
    state.products.splice(idx, 1);
    renderCurrentPage();
  },
  onGoToSites: openSitesStep,
  onRunCompare: runComparison,
  onLoadSampleBasket: (basketId) => {
    const b = state.sampleBaskets.find((item) => item.id === basketId);
    if (!b) return;
    state.products = b.products.map((p) => ({ ...p, max_budget: null }));
    runComparison();
  },
  onSaveList: async () => {
    if (!state.products.length) return;
    const defaultTitle = state.auth.user?.is_authenticated
      ? `${state.auth.user.name.split(" ")[0]}'s List`
      : "My Shopping List";
    const name = window.prompt("Name for this shopping list:", defaultTitle);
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
};

const sitesPageHandlers = {
  onBackToSearch: () => navigate("search"),
  onRunCompare: runComparison,
  onToggleSite: (siteId) => {
    const idx = state.selectedSites.indexOf(siteId);
    if (idx >= 0) {
      if (state.selectedSites.length === 1) {
        showToast("Keep at least one website selected.", "warning");
        return;
      }
      state.selectedSites.splice(idx, 1);
      state.userDisabledSites.add(siteId);
    } else {
      state.selectedSites.push(siteId);
      state.userDisabledSites.delete(siteId);
    }
    renderCurrentPage();
  },
  onSetSites: (ids) => {
    const nextSet = new Set(ids);
    state.userDisabledSites.clear();
    for (const s of state.sites) {
      if (s.is_deliverable !== false && !nextSet.has(s.id)) {
        state.userDisabledSites.add(s.id);
      }
    }
    state.selectedSites = ids;
    renderCurrentPage();
  },
  onToggleAddSiteForm: () => {
    state.showAddSiteForm = !state.showAddSiteForm;
    renderCurrentPage();
  },
  onToggleUnavailableSites: () => {
    state.showUnavailableSites = !state.showUnavailableSites;
    renderCurrentPage();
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
      renderCurrentPage();
      showToast(`Added ${res.site.name}`, "success");
    } catch (err) {
      showToast(err.message, "danger");
    }
  },
};

const filterBarHandlers = {
  onToggleFiltersDrawer: () => {
    state.showFiltersDrawer = !state.showFiltersDrawer;
    const filterMount = document.getElementById("results-filter-mount");
    if (filterMount) renderFilterBar(filterMount, state, filterBarHandlers);
  },
  onSetCustomPriceOpen: (open) => {
    state.showCustomPrice = open;
    const filterMount = document.getElementById("results-filter-mount");
    if (filterMount) renderFilterBar(filterMount, state, filterBarHandlers);
  },
  onWeightsChange: (nextWeights) => {
    state.weights = nextWeights;
    const filterMount = document.getElementById("results-filter-mount");
    if (filterMount) renderFilterBar(filterMount, state, filterBarHandlers);
    if (state.comparison) scheduleRescore();
  },
  onFiltersChange: (nextFilters, fromTyping = false) => {
    state.filters = nextFilters;
    if (!fromTyping) {
      const filterMount = document.getElementById("results-filter-mount");
      if (filterMount) renderFilterBar(filterMount, state, filterBarHandlers);
    }
    if (state.comparison) scheduleRescore();
  },
  onResetFilters: () => {
    state.filters = defaultFilters();
    state.showCustomPrice = false;
    const filterMount = document.getElementById("results-filter-mount");
    if (filterMount) renderFilterBar(filterMount, state, filterBarHandlers);
    if (state.comparison) scheduleRescore();
  },
};

const authHandlers = {
  onAuthChanged: async () => {
    await refreshStatusAndSites();
    renderApp();
    if (state.comparison && state.page === "results") runComparison();
  },
  onLogout: async () => {
    try {
      await apiFetch("/api/auth/logout", { method: "POST" });
      state.comparison = null;
      await refreshStatusAndSites();
      navigate("search");
      showToast("Signed out.", "info");
    } catch (err) {
      showToast(err.message, "danger");
    }
  },
  onImportGuest: async () => {
    try {
      const res = await apiFetch("/api/auth/import-guest", { method: "POST" });
      await refreshStatusAndSites();
      renderApp();
      showToast(`Imported ${res.migrated} item(s) into your Google account.`, "success");
    } catch (err) {
      showToast(err.message, "danger");
    }
  },
};

function renderStepNav() {
  const nav = document.getElementById("step-nav");
  const hasProducts = state.products.length > 0;
  const hasResults = Boolean(state.comparison);
  const hasDetail = hasResults && Boolean(state.selectedOfferId);

  nav.innerHTML = `
    <button class="step-link ${state.page === "search" ? "active" : ""}" data-nav="search" type="button">
      1. Search &amp; PIN
    </button>
    <button class="step-link ${state.page === "sites" ? "active" : ""}" data-nav="sites" type="button" ${
      hasProducts ? "" : "disabled"
    }>
      2. Websites (${state.selectedSites.length})
    </button>
    <button class="step-link ${state.page === "results" ? "active" : ""}" data-nav="results" type="button" ${
      hasResults ? "" : "disabled"
    }>
      3. Best Deals
    </button>
    ${
      hasDetail
        ? `<button class="step-link ${state.page === "details" ? "active" : ""}" data-nav="details" type="button">
            4. Deal Details
          </button>`
        : ""
    }
  `;

  nav.querySelectorAll("[data-nav]").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (btn.dataset.nav === "sites") openSitesStep();
      else navigate(btn.dataset.nav);
    });
  });
}

function getPinnedOfferObjects() {
  if (!state.comparison) return [];
  const activeProd = state.comparison.products[state.activeProductIdx];
  if (!activeProd) return [];
  const byId = new Map(activeProd.offers.map((o) => [o.offer.id, o]));
  return state.pinnedOfferIds.map((id) => byId.get(id)).filter(Boolean);
}

function openDealDetails(offerId) {
  if (!offerId || !state.comparison) return;
  state.selectedOfferId = offerId;
  navigate("details");
}

function togglePinnedOffer(offerId) {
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
  if (state.page === "results") renderMatrixAndTray();
  else renderCurrentPage();
}

function updateCompareTrayWidget(currency) {
  const pinnedObjs = getPinnedOfferObjects();
  renderCompareTray(document.getElementById("compare-tray"), pinnedObjs, {
    onOpenCompareModal: () =>
      renderSideCompareModal(document.getElementById("modal-root"), pinnedObjs, currency, () => {
        document.getElementById("modal-root").innerHTML = "";
      }),
    onClearPins: () => {
      state.pinnedOfferIds = [];
      if (state.page === "results") renderMatrixAndTray();
      else renderCurrentPage();
    },
  });
}

function renderMatrixAndTray() {
  const cmp = state.comparison;
  if (!cmp || state.page !== "results") {
    renderCompareTray(document.getElementById("compare-tray"), [], {});
    return;
  }
  const currency = cmp.currency || state.currency;
  const activeProduct = cmp.products[state.activeProductIdx];
  const matrixRoot = document.getElementById("dealer-matrix-root");

  if (activeProduct && matrixRoot) {
    renderDealerMatrix(
      matrixRoot,
      activeProduct,
      {
        sites: state.sites,
        currency,
        tableSiteFilter: state.tableSiteFilter,
        tableSort: state.tableSort,
        showFilteredOffers: state.showFilteredOffers,
        pinnedOfferIds: state.pinnedOfferIds,
        matrixViewTab: state.matrixViewTab,
      },
      {
        onMatrixTabChange: (tab) => {
          state.matrixViewTab = tab;
          renderMatrixAndTray();
        },
        onSiteFilterChange: (sid, jumpToDealers = false) => {
          state.tableSiteFilter = sid;
          if (jumpToDealers) state.matrixViewTab = "dealers";
          renderMatrixAndTray();
        },
        onSortChange: (sortKey) => {
          state.tableSort = sortKey;
          renderMatrixAndTray();
        },
        onToggleShowFiltered: (show) => {
          state.showFilteredOffers = show;
          renderMatrixAndTray();
        },
        onOpenOffer: openDealDetails,
        onTogglePin: togglePinnedOffer,
        onDeleteManualOffer: async (offerId) => {
          try {
            await apiFetch(`/api/offers/custom/${offerId}`, { method: "DELETE" });
            showToast("Custom offer deleted.", "info");
            await runComparison();
          } catch (err) {
            showToast(err.message, "danger");
          }
        },
      }
    );
  }

  updateCompareTrayWidget(currency);
}

function renderResultsPage(container) {
  const cmp = state.comparison;
  if (!cmp) {
    navigate("search");
    return;
  }

  container.innerHTML = `
    <div class="results-stack">
      <div class="compact-toolbar">
        <div class="toolbar-row">
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
            <div class="inline-pin-bar">
              <span class="small" style="font-weight:700;color:var(--success);">📍 ${escapeHtml(
                cmp.resolved_location_label || "All India"
              )}</span>
              <input
                id="res-pin-input"
                class="inline-pin-input"
                type="text"
                inputmode="numeric"
                maxlength="6"
                placeholder="PIN"
                title="Change 6-digit PIN code"
                value="${escapeHtml(state.location?.pincode || "")}"
              />
              <button
                id="btn-res-detect-loc"
                class="btn btn-primary btn-sm"
                type="button"
                ${state.isDetectingLocation ? "disabled" : ""}
              >
                ${state.isDetectingLocation ? "Detecting..." : "Auto-detect"}
              </button>
            </div>
            <button id="btn-res-edit-search" class="btn btn-secondary btn-sm" type="button">Edit Search</button>
            <button id="btn-res-edit-sites" class="btn btn-secondary btn-sm" type="button">Websites (${
              cmp.selected_sites.length
            })</button>
          </div>
          <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
            <button id="btn-res-add-quote" class="btn btn-secondary btn-sm" type="button">+ Add Quote</button>
            <button id="btn-res-csv" class="btn btn-ghost btn-sm" type="button">Export CSV</button>
            <button id="btn-res-json" class="btn btn-ghost btn-sm" type="button">JSON</button>
          </div>
        </div>
        <div id="results-filter-mount"></div>
      </div>

      ${(cmp.warnings || []).map((w) => `<div class="alert alert-warning">${escapeHtml(w)}</div>`).join("")}

      <div id="results-content-body" class="results-stack"></div>
    </div>
  `;

  const resPinEl = container.querySelector("#res-pin-input");
  resPinEl.addEventListener("input", async () => {
    const cleaned = resPinEl.value.replace(/\D/g, "").slice(0, 6);
    if (resPinEl.value !== cleaned) resPinEl.value = cleaned;
    state.locationDirty = true;
    if (!cleaned) {
      state.location = { city: "", pincode: "" };
      state.locationMeta = { source: "manual", label: "" };
      persistLocationPreference();
      await syncSitesForLocation(state.location);
      await runComparison();
      return;
    }
    if (cleaned.length === 6) {
      state.location = { pincode: cleaned, city: "" };
      await resolvePincodeIntoState(cleaned, "manual", true);
      await syncSitesForLocation(state.location);
      await runComparison();
    }
  });
  container.querySelector("#btn-res-detect-loc").addEventListener("click", () => {
    state.locationDirty = true;
    detectUserLocation({ interactive: true });
  });
  container.querySelector("#btn-res-edit-search").addEventListener("click", () => navigate("search"));
  container.querySelector("#btn-res-edit-sites").addEventListener("click", openSitesStep);
  container.querySelector("#btn-res-add-quote").addEventListener("click", openAddCustomQuoteFlow);
  container.querySelector("#btn-res-csv").addEventListener("click", () => {
    window.open(`/api/export/${cmp.comparison_id}?format=csv`, "_blank");
  });
  container.querySelector("#btn-res-json").addEventListener("click", () => {
    window.open(`/api/export/${cmp.comparison_id}?format=json`, "_blank");
  });

  renderFilterBar(document.getElementById("results-filter-mount"), state, filterBarHandlers);
  renderResultsOnlyBody();
}

function renderResultsOnlyBody() {
  const cmp = state.comparison;
  if (!cmp || state.page !== "results") return;
  const currency = cmp.currency || state.currency;
  if (state.activeProductIdx >= cmp.products.length) state.activeProductIdx = 0;
  const activeProduct = cmp.products[state.activeProductIdx];
  const bodyEl = document.getElementById("results-content-body");
  if (!bodyEl) {
    renderCurrentPage();
    return;
  }

  const basketHtml =
    cmp.products.length > 1
      ? renderBasketOptimizer(
          cmp.basket_strategies,
          currency,
          cmp.resolved_location_label,
          state.basketExpanded
        )
      : "";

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
                      )}`
                    : "No match"
                }
              </div>
            </button>
          `;
          })
          .join("")}
      </div>
    `
      : "";

  const siteMap = new Map(state.sites.map((s) => [s.id, s.name]));
  const suggestedIds = activeProduct?.suggested_sites || [];
  const suggestedNames = suggestedIds.map((id) => siteMap.get(id) || id);
  const suggestBannerHtml =
    suggestedIds.length > 0
      ? `
      <div class="alert alert-info" style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;">
        <span>Also available on <strong>${escapeHtml(suggestedNames.join(", "))}</strong></span>
        <button id="btn-include-suggested-sites" class="btn btn-primary btn-sm" type="button">
          Include These Websites &amp; Re-Compare
        </button>
      </div>
    `
      : "";

  const noOfferActionsHtml =
    activeProduct && activeProduct.total_offers === 0
      ? `
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px;">
        <button id="btn-empty-add-quote" class="btn btn-primary btn-sm" type="button">+ Add Custom Quote / Paste URL</button>
        <button id="btn-empty-change-sites" class="btn btn-secondary btn-sm" type="button">Change Websites</button>
      </div>
    `
      : "";

  bodyEl.innerHTML = `
    ${tabsHtml}
    ${basketHtml}
    ${suggestBannerHtml}
    ${activeProduct ? renderWinnerSummary(activeProduct, currency, state.sites) : ""}
    ${noOfferActionsHtml}
    <div id="dealer-matrix-root"></div>
  `;

  bodyEl.querySelectorAll(".podium-card[data-open-offer]").forEach((card) => {
    const open = () => openDealDetails(card.dataset.openOffer);
    card.addEventListener("click", open);
    card.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        open();
      }
    });
  });

  const basketBtn = bodyEl.querySelector("#btn-toggle-basket-details");
  if (basketBtn) {
    basketBtn.addEventListener("click", () => {
      state.basketExpanded = !state.basketExpanded;
      renderResultsOnlyBody();
    });
  }
  const includeBtn = bodyEl.querySelector("#btn-include-suggested-sites");
  if (includeBtn) {
    includeBtn.addEventListener("click", () => {
      const merged = new Set([...state.selectedSites, ...suggestedIds]);
      state.selectedSites = Array.from(merged);
      runComparison();
    });
  }
  const addQuoteBtn = bodyEl.querySelector("#btn-empty-add-quote");
  if (addQuoteBtn) addQuoteBtn.addEventListener("click", openAddCustomQuoteFlow);
  const changeSitesBtn = bodyEl.querySelector("#btn-empty-change-sites");
  if (changeSitesBtn) changeSitesBtn.addEventListener("click", () => navigate("sites"));

  bodyEl.querySelectorAll("[data-tab-idx]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.activeProductIdx = Number(btn.dataset.tabIdx);
      state.tableSiteFilter = "all";
      state.pinnedOfferIds = [];
      renderResultsOnlyBody();
    });
  });

  renderMatrixAndTray();
}

function renderCurrentPage() {
  const pageRoot = document.getElementById("page-root");
  if (state.page === "sites") {
    if (!state.products.length) {
      state.page = "search";
    } else {
      renderSitesPage(pageRoot, state, sitesPageHandlers);
      renderCompareTray(document.getElementById("compare-tray"), [], {});
      return;
    }
  }
  if (state.page === "details" && state.comparison) {
    renderDealDetailsPage(pageRoot, state, {
      onBackToResults: () => navigate("results"),
      onSelectOffer: openDealDetails,
      onTogglePin: togglePinnedOffer,
      onToggleBankDiscount: (applyBank) => {
        state.weights = { ...state.weights, apply_bank_discount: applyBank };
        scheduleRescore();
      },
    });
    updateCompareTrayWidget(state.comparison.currency || state.currency);
    return;
  }
  if (state.page === "results" && state.comparison) {
    renderResultsPage(pageRoot);
    return;
  }
  state.page = "search";
  renderSearchPage(pageRoot, state, searchPageHandlers);
  renderCompareTray(document.getElementById("compare-tray"), [], {});
}

const chatHandlers = {
  onToggleChat: () => {
    state.chat.open = !state.chat.open;
    renderChat();
  },
  onAppendMessage: (msg) => {
    state.chat.messages.push(msg);
    renderChat();
  },
  onSetLoading: (loading) => {
    state.chat.loading = loading;
    renderChat();
  },
  onReceiveReply: (reply, providerLabel) => {
    state.chat.messages.push({ role: "assistant", content: reply });
    if (providerLabel) state.chat.lastProviderLabel = providerLabel;
    renderChat();
  },
};

function renderChat() {
  const el = document.getElementById("chatbot-root");
  if (el) renderChatWidget(el, state, chatHandlers);
}

function renderApp() {
  renderAuthHeader(document.getElementById("auth-controls"), state, authHandlers);
  renderStepNav();
  renderCurrentPage();
  renderChat();
}

async function runComparison() {
  if (!state.products.length) {
    showToast("Enter at least one product first.", "warning");
    navigate("search");
    return;
  }
  if (state.sitesLocationKey !== locationKeyOf(state.location)) {
    await syncSitesForLocation(state.location);
  }
  if (!state.selectedSites.length) {
    showToast("Select at least one website.", "warning");
    navigate("sites");
    return;
  }

  state.isComparing = true;
  renderCurrentPage();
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
    state.selectedOfferId = null;
    state.tableSiteFilter = "all";
    state.pinnedOfferIds = [];
    state.isComparing = false;
    navigate("results");
  } catch (err) {
    state.isComparing = false;
    renderCurrentPage();
    showToast(err.message, "danger");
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
      if (state.page === "details") {
        renderCurrentPage();
      } else {
        renderResultsOnlyBody();
      }
    } catch (err) {
      showToast(err.message, "danger");
    }
  }, 130);
}

function openAddCustomQuoteFlow() {
  openCustomOfferModal(document.getElementById("modal-root"), state, {
    onSavedCustomOffer: (queryName, siteId) => {
      if (!state.selectedSites.includes(siteId)) state.selectedSites.push(siteId);
      if (!state.products.some((p) => p.name.toLowerCase() === queryName.toLowerCase())) {
        state.products.push({ name: queryName, variant: "", quantity: 1, max_budget: null });
      }
      runComparison();
    },
  });
}

async function refreshStatusAndSites() {
  const [health, authMe, sugData] = await Promise.all([
    apiFetch("/api/health"),
    apiFetch("/api/auth/me"),
    apiFetch("/api/catalog/suggestions"),
  ]);
  state.auth = authMe;
  state.sampleBaskets = sugData.sample_baskets || [];
  state.capabilities = health.capabilities || {};
  state.settings = health.settings || {};
  state.currency =
    (authMe.preferences && authMe.preferences.currency) ||
    (health.settings && health.settings.currency) ||
    "INR";

  const savedLoc = authMe.preferences && authMe.preferences.location;
  const hasExplicitLocKey = savedLoc && typeof savedLoc === "object" && Object.keys(savedLoc).length > 0;
  state.hasSavedLocationPref = Boolean(hasExplicitLocKey);
  if (hasExplicitLocKey) {
    state.location = {
      pincode: savedLoc.pincode || "",
      city: savedLoc.city || "",
    };
    state.locationMeta = { source: "saved", label: "" };
  } else {
    state.location = { city: "", pincode: "" };
    state.locationMeta = { source: "none", label: "" };
  }

  await syncSitesForLocation(state.location);
  if (hasExplicitLocKey && state.location.pincode && state.location.pincode.length === 6) {
    resolvePincodeIntoState(state.location.pincode, "saved", false);
  }
}

async function init() {
  const savedTheme = localStorage.getItem("shopeasy_theme") || "light";
  document.documentElement.setAttribute("data-theme", savedTheme);
  document.getElementById("btn-toggle-theme").textContent = savedTheme === "dark" ? "Light" : "Dark";

  document.getElementById("btn-toggle-theme").addEventListener("click", () => {
    const current = document.documentElement.getAttribute("data-theme");
    const next = current === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem("shopeasy_theme", next);
    document.getElementById("btn-toggle-theme").textContent = next === "dark" ? "Light" : "Dark";
  });

  document.getElementById("brand-home-link").addEventListener("click", (e) => {
    e.preventDefault();
    navigate("search");
  });

  document.getElementById("btn-open-saved").addEventListener("click", () => {
    openSavedListsModal(document.getElementById("modal-root"), {
      onLoadSavedList: (saved) => {
        state.products = saved.products;
        state.selectedSites = saved.selected_sites;
        if (saved.location) state.location = saved.location;
        if (saved.weights) state.weights = saved.weights;
        runComparison();
      },
      onLoadHistory: (payload) => {
        state.comparison = payload;
        if (payload.location) state.location = payload.location;
        if (payload.weights) state.weights = payload.weights;
        if (payload.filters) state.filters = { ...defaultFilters(), ...payload.filters };
        state.products = payload.products.map((p) => p.query);
        state.selectedSites = payload.selected_sites;
        state.activeProductIdx = 0;
        navigate("results");
      },
    });
  });

  document.getElementById("btn-open-settings").addEventListener("click", () => {
    openSettingsModal(document.getElementById("modal-root"), {
      onSettingsUpdated: async () => {
        await refreshStatusAndSites();
        renderApp();
        if (state.comparison && state.page === "results") runComparison();
      },
    });
  });

  window.addEventListener("hashchange", () => {
    const h = window.location.hash.replace(/^#\/?/, "");
    if (h === "sites" && state.products.length) {
      openSitesStep();
    } else if (h === "details" && state.comparison && state.selectedOfferId) {
      state.page = "details";
      renderApp();
    } else if (h === "results" && state.comparison) {
      state.page = "results";
      renderApp();
    } else {
      state.page = "search";
      renderApp();
    }
  });

  const urlParams = new URLSearchParams(window.location.search);
  const authError = urlParams.get("auth_error");
  if (authError) {
    showToast(`Google sign-in returned error: ${authError}`, "danger");
    window.history.replaceState({}, document.title, window.location.pathname);
  }

  try {
    await refreshStatusAndSites();
    renderApp();
    if (!state.hasSavedLocationPref && !state.locationDirty) {
      detectUserLocation({ interactive: false });
    }
  } catch (err) {
    showToast(`Failed to initialize ShopEasy: ${err.message}`, "danger");
  }
}

init();
