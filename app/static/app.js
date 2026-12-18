import { renderAuthHeader } from "./components/authModal.js?v=20261218v";
import { renderBasketOptimizer } from "./components/basketOptimizer.js?v=20261218v";
import { renderCategoryOptionsPage } from "./components/categoryOptions.js?v=20261218v";
import { renderChatWidget } from "./components/chatWidget.js?v=20261218v";
import { renderCompareTray, renderSideCompareModal } from "./components/compareDrawer.js?v=20261218v";
import { renderDealDetailsPage } from "./components/dealDetails.js?v=20261218v";
import { renderDealerMatrix } from "./components/dealerMatrix.js?v=20261218v";
import { renderFilterBar } from "./components/filterBar.js?v=20261218v";
import {
  formatLocationHelper,
  formatLocationStatus,
  renderSearchPage,
} from "./components/productQueue.js?v=20261218v";
import { openSavedListsModal, openSettingsModal } from "./components/settingsModal.js?v=20261218v";
import { renderSitesPage } from "./components/siteSelector.js?v=20261218v";
import { renderWinnerSummary } from "./components/winnerSummary.js?v=20261218v";
import {
  apiFetch,
  escapeHtml,
  formatMoney,
  renderSearchLoadingBanner,
  showToast,
} from "./utils.js?v=20261218v";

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
    use_browser_engine: true,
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
  showFiltersDrawer: false,
  showCustomPrice: false,
  basketExpanded: false,
  matrixViewTab: "dealers",
  settings: {},
  sitesLocationKey: "__init__",
  productCategories: [],
  productCategoriesQuerySig: "",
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
  locationMeta: { source: "none", label: "", corrected_from: "" },
  locationInputDraft: "",
  explicitAllIndia: false,
  locationDirty: false,
  hasSavedLocationPref: false,
  isDetectingLocation: false,
  preferences: {
    location: {},
    default_sites: [],
    priority_preset: "balanced",
    apply_bank_discount: true,
  },
  products: [],
  sampleBaskets: [],
  weights: {
    cost_weight: 0.5,
    review_weight: 0.5,
    product_vs_dealer_split: 0.6,
    apply_bank_discount: true,
    waive_small_order_fee: false,
  },
  filters: defaultFilters(),
  currency: "INR",
  capabilities: {},
  isComparing: false,
  loadingStage: "",
  verifyingOfferId: null,
  comparison: null,
  activeProductIdx: 0,
  selectedOfferId: null,
  optionSteps: [],
  activeOptionStepIdx: 0,
  visualDesignsByProduct: {},
  tableSiteFilter: "all",
  tableSort: "rank",
  showFilteredOffers: false,
  pinnedOfferIds: [],
};

let rescoreTimer = null;
let prefTimer = null;

function categoriesKeyOf() {
  return (state.productCategories || []).slice().sort().join(",");
}

function locationKeyOf(loc = state.location) {
  return `${loc?.pincode || ""}|${loc?.city || ""}|${categoriesKeyOf()}`;
}

function applyDefaultSitesPreference() {
  state.userDisabledSites.clear();
  const defSites = state.preferences?.default_sites || [];
  if (defSites.length > 0 && state.sites.length > 0) {
    const allowed = new Set(defSites);
    for (const s of state.sites) {
      if (!allowed.has(s.id)) {
        state.userDisabledSites.add(s.id);
      }
    }
  }
}

function pruneSelectedSitesToDeliverable() {
  const deliverable = state.sites.filter(
    (s) => s.is_deliverable !== false && s.is_category_compatible !== false
  );
  // Automatically include preferred default stores (or all eligible stores if Auto)
  state.selectedSites = deliverable
    .map((s) => s.id)
    .filter((id) => !state.userDisabledSites.has(id));
  if (!state.selectedSites.length && deliverable.length) {
    state.selectedSites = deliverable.map((s) => s.id);
  }
}

function applyProductAnalysisToState(analysis, notifyCorrection = false) {
  const steps = [];
  for (const item of analysis?.products || []) {
    const prod = state.products[item.product_index];
    if (prod) {
      if (item.category_group) {
        prod.category_group = item.category_group;
      }
      if (item.resolved_intent && !item.resolved_intent.includes("_")) {
        prod.resolved_intent = item.resolved_intent;
      }
      if (item.typo_corrected && item.corrected_query) {
        if (notifyCorrection) {
          showToast(`Closest match: "${prod.name}" → "${item.corrected_query}"`, "info");
        }
        prod.name = item.corrected_query;
      }
      if (item.extracted_budget && !prod.max_budget) {
        prod.max_budget = item.extracted_budget;
      }
      prod.preferences = { ...(item.defaults || {}), ...(prod.preferences || {}) };
      prod.variant = Object.values(prod.preferences).filter((v) => v && v !== "Any").join(" · ");
    }
    if (item.needs_preferences) steps.push(item);
  }
  state.productCategories = Array.from(
    new Set((analysis?.products || []).map((item) => item.category_group).filter(Boolean))
  );
  state.productCategoriesQuerySig = state.products
    .map((p) => `${p.name.trim().toLowerCase()}:${p.category_group || ""}`)
    .join("|");
  return steps;
}

async function ensureProductCategoriesAnalyzed() {
  const sig = state.products
    .map((p) => `${p.name.trim().toLowerCase()}:${p.category_group || ""}`)
    .join("|");
  if (!sig) {
    state.productCategories = [];
    state.productCategoriesQuerySig = "";
    return null;
  }
  if (state.productCategoriesQuerySig === sig && state.productCategories.length) {
    return null;
  }
  try {
    const analysis = await apiFetch("/api/search/analyze", {
      method: "POST",
      body: JSON.stringify({
        products: state.products,
        location: state.location,
      }),
    });
    applyProductAnalysisToState(analysis, false);
    return analysis;
  } catch {
    return null;
  }
}

async function applySavedLocationFallbackIfEmpty() {
  if (state.location?.pincode || state.location?.city || state.explicitAllIndia) return;
  const savedLoc = state.preferences?.location || {};
  if (savedLoc.pincode || savedLoc.city) {
    state.location = {
      pincode: savedLoc.pincode || "",
      city: savedLoc.city || "",
    };
    state.locationInputDraft = savedLoc.pincode || savedLoc.city || "";
    state.locationMeta = { source: "saved", label: "", corrected_from: "" };
    await resolveLocationQueryIntoState(state.locationInputDraft, "saved", false);
  }
}

async function syncSitesForLocation(loc = state.location) {
  const targetKey = locationKeyOf(loc);
  const params = new URLSearchParams();
  if (loc?.pincode) params.set("pincode", loc.pincode);
  if (loc?.city) params.set("city", loc.city);
  if (state.productCategories && state.productCategories.length) {
    params.set("categories", state.productCategories.join(","));
  }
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

async function ensurePendingLocationResolved() {
  const draft = (state.locationInputDraft || "").trim();
  if (!draft) return;
  const resolvedMatch =
    state.location?.pincode === draft ||
    (state.location?.city && state.location.city.toLowerCase() === draft.toLowerCase());
  if (!resolvedMatch) {
    await resolveLocationQueryIntoState(draft, "manual", false);
  }
}

async function openSitesStep() {
  if (!state.products.length) return;
  await ensurePendingLocationResolved();
  await applySavedLocationFallbackIfEmpty();
  await ensureProductCategoriesAnalyzed();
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
    pinEl.value = state.locationInputDraft || state.location?.pincode || state.location?.city || "";
  }
  if (pillEl) {
    pillEl.textContent = formatLocationStatus(state.location, state.locationMeta);
    pillEl.className = `pill ${hasLoc ? "pill-success" : "pill-neutral"}`;
  }
  if (helperEl) {
    helperEl.textContent = formatLocationHelper(
      state.location,
      state.locationMeta,
      state.preferences
    );
  }
  if (clearBtn) {
    clearBtn.hidden = !(hasLoc || state.locationInputDraft);
  }
  if (detectBtn) {
    detectBtn.disabled = Boolean(state.isDetectingLocation);
    detectBtn.textContent = state.isDetectingLocation ? "Detecting..." : "📍 Use My Location";
  }
  const resDetectBtn = document.getElementById("btn-res-detect-loc");
  if (resDetectBtn) {
    resDetectBtn.disabled = Boolean(state.isDetectingLocation);
    resDetectBtn.textContent = state.isDetectingLocation ? "Detecting..." : "Auto-detect";
  }
}

async function resolveLocationQueryIntoState(rawQuery, source = "manual", rerunResults = false) {
  const q = (rawQuery || "").trim();
  if (!q) return;
  try {
    const res = await apiFetch(`/api/location/resolve?q=${encodeURIComponent(q)}`);
    // Ignore stale response if user cleared or typed something else meanwhile
    if (
      state.page === "search" &&
      state.locationInputDraft &&
      state.locationInputDraft.trim().toLowerCase() !== q.toLowerCase()
    ) {
      return;
    }
    state.location = { pincode: res.pincode || "", city: res.city || "" };
    state.locationMeta = {
      source,
      label: res.label || "",
      corrected_from: res.corrected_from || "",
    };
    syncLocationElements(false);
    await syncSitesForLocation(state.location);
    if (rerunResults && (state.page === "results" || state.page === "details") && state.products.length) {
      await runComparison();
    }
  } catch {
    // Non-critical lookup failure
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
    state.explicitAllIndia = false;
    state.location = {
      pincode: data.pincode || "",
      city: data.city || "",
    };
    state.locationInputDraft = data.pincode || data.city || "";
    state.locationMeta = {
      source: data.source || "ip",
      label: data.label || "",
      corrected_from: "",
    };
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
  onPincodeInput: (rawInput, opts = {}) => {
    state.locationDirty = true;
    const val = (rawInput || "").trim();
    state.locationInputDraft = val;
    if (!val) {
      state.explicitAllIndia = true;
      state.location = { city: "", pincode: "" };
      state.locationMeta = { source: "manual", label: "", corrected_from: "" };
      syncLocationElements(false);
      syncSitesForLocation(state.location);
      return;
    }
    state.explicitAllIndia = false;
    if (opts.partial) {
      state.location = { pincode: /^\d+$/.test(val) ? val : "", city: /^\d+$/.test(val) ? "" : val };
      state.locationMeta = {
        source: "manual",
        label: /^\d+$/.test(val) ? `Enter 6 digits (${val}...)` : `Typing ${val}...`,
        corrected_from: "",
      };
      syncLocationElements(false);
      return;
    }
    if (opts.pendingCity) {
      state.locationMeta = { source: "manual", label: `Finding ${val}...`, corrected_from: "" };
      syncLocationElements(false);
      return;
    }
    state.locationMeta = { source: "manual", label: `Checking ${val}...`, corrected_from: "" };
    syncLocationElements(false);
    resolveLocationQueryIntoState(val, "manual", false);
  },
  onDetectLocation: () => {
    state.locationDirty = true;
    state.explicitAllIndia = false;
    detectUserLocation({ interactive: true });
  },
  onClearLocation: () => {
    state.locationDirty = true;
    state.explicitAllIndia = true;
    state.locationInputDraft = "";
    state.location = { city: "", pincode: "" };
    state.locationMeta = { source: "manual", label: "", corrected_from: "" };
    syncLocationElements(true);
    syncSitesForLocation(state.location);
    const pinEl = document.getElementById("loc-pincode");
    if (pinEl) pinEl.focus();
  },
  onAddProduct: (prod, silent = false) => {
    const exists = state.products.some(
      (p) => p.name.trim().toLowerCase() === prod.name.trim().toLowerCase()
    );
    if (!exists) {
      state.products.push(prod);
      state.productCategories = [];
      state.productCategoriesQuerySig = "";
    }
    if (!silent) renderCurrentPage();
  },
  onAddProductAndCompare: (prod) => {
    const exists = state.products.some(
      (p) => p.name.trim().toLowerCase() === prod.name.trim().toLowerCase()
    );
    if (!exists) {
      state.products.push(prod);
      state.productCategories = [];
      state.productCategoriesQuerySig = "";
    }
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
    state.productCategories = [];
    state.productCategoriesQuerySig = "";
    renderCurrentPage();
  },
  onClearProducts: () => {
    state.products = [];
    state.productCategories = [];
    state.productCategoriesQuerySig = "";
    state.optionSteps = [];
    state.visualDesignsByProduct = {};
    state.comparison = null;
    state.selectedOfferId = null;
    renderApp();
  },
  onGoToSites: openSitesStep,
  onStartSmartSearch: startSmartSearch,
  onRunCompare: runComparison,
  onLoadSampleBasket: (basketId) => {
    const b = state.sampleBaskets.find((item) => item.id === basketId);
    if (!b) return;
    state.products = b.products.map((p) => ({ ...p, max_budget: null, preferences: {} }));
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

async function loadVisualDesignsForProduct(prodIdx, forceRefresh = false) {
  const prod = state.products[prodIdx];
  if (!prod) return;
  const browseName = prod.orig_query_name || prod.name;
  const cacheSig = JSON.stringify({
    q: browseName,
    cat: prod.category_group || "",
    color: prod.preferences?.color || "",
    design: prod.preferences?.design || "",
    fit: prod.preferences?.fit || "",
    fabric: prod.preferences?.fabric || "",
    occasion: prod.preferences?.occasion || "",
    sites: [...(state.selectedSites || [])].sort().join(","),
    loc: state.location?.pincode || state.location?.city || "",
  });
  const existing = state.visualDesignsByProduct[prodIdx];
  if (!forceRefresh && existing && existing.sig === cacheSig && (existing.loading || existing.designs?.length)) {
    return;
  }
  state.visualDesignsByProduct[prodIdx] = {
    sig: cacheSig,
    loading: true,
    query: browseName,
    stores_checked: existing?.stores_checked || [],
    designs: existing?.designs || [],
    activeStyle: existing?.activeStyle || "all",
    error: "",
  };
  if (state.page === "options") renderCurrentPage();

  try {
    const res = await apiFetch("/api/search/visual-designs", {
      method: "POST",
      body: JSON.stringify({
        query: {
          ...prod,
          name: browseName,
        },
        selected_sites: state.selectedSites,
        location: state.location,
        limit: 60,
      }),
    });
    state.visualDesignsByProduct[prodIdx] = {
      sig: cacheSig,
      loading: false,
      query: res.query || browseName,
      stores_checked: res.stores_checked || [],
      designs: res.designs || [],
      activeStyle: "all",
      error: "",
    };
  } catch (err) {
    state.visualDesignsByProduct[prodIdx] = {
      sig: cacheSig,
      loading: false,
      query: browseName,
      stores_checked: [],
      designs: [],
      activeStyle: "all",
      error: err.message || "Could not load store designs right now.",
    };
  }
  if (state.page === "options") renderCurrentPage();
}

const optionsPageHandlers = {
  onSelectIntent: async (stepIdx, prodIdx, intentOpt) => {
    const prod = state.products[prodIdx];
    const step = state.optionSteps[stepIdx];
    if (!prod || !step || !intentOpt) return;
    prod.name = intentOpt.query || prod.name;
    prod.orig_query_name = prod.name;
    prod.selected_design = null;
    prod._designInferredKeys = [];
    prod.category_group = intentOpt.category_group || "general";
    prod.resolved_intent = intentOpt.label || "";
    prod.preferences = {};
    prod.variant = "";
    step.query_name = prod.name;
    step.category_group = prod.category_group;
    step.category_label = intentOpt.label || step.category_label;
    step.defaults = {};
    step.supports_visual_designs = ["apparel_top", "apparel_bottom", "footwear"].includes(step.category_group);
    try {
      const analyzeRes = await apiFetch("/api/search/analyze", {
        method: "POST",
        body: JSON.stringify({
          products: [{ name: prod.name, category_group: prod.category_group, quantity: prod.quantity || 1 }],
        }),
      });
      const analyzedItem = (analyzeRes.products || [])[0];
      if (analyzedItem) {
        step.option_groups = analyzedItem.option_groups || [];
        step.defaults = analyzedItem.defaults || {};
      }
    } catch {
      step.option_groups = step.category_group.startsWith("groceries")
        ? [
            { key: "weight", label: "Pack Weight", options: ["Any", "500 g", "1 kg", "2 kg", "5 kg", "10 kg"] },
            { key: "quality", label: "Grade / Preference", options: ["Any", "Regular", "Organic", "Premium"] },
          ]
        : [];
    }
    state.productCategories = Array.from(
      new Set(state.products.map((p) => p.category_group).filter(Boolean))
    );
    state.productCategoriesQuerySig = state.products
      .map((p) => `${p.name.trim().toLowerCase()}:${p.category_group || ""}`)
      .join("|");
    await syncSitesForLocation(state.location);
    if (step.supports_visual_designs) {
      loadVisualDesignsForProduct(prodIdx, true);
    }
    renderCurrentPage();
  },
  onSetOption: (prodIdx, key, val) => {
    const prod = state.products[prodIdx];
    if (!prod) return;
    const nextPrefs = { ...(prod.preferences || {}) };
    if (!val || val === "Any") {
      delete nextPrefs[key];
    } else {
      nextPrefs[key] = val;
    }
    prod.preferences = nextPrefs;
    prod.variant = Object.values(nextPrefs).filter(Boolean).join(" · ");
    renderCurrentPage();
  },
  onRefreshVisualDesigns: (prodIdx) => loadVisualDesignsForProduct(prodIdx, true),
  onSetVisualDesignFilter: (prodIdx, styleKey) => {
    const vis = state.visualDesignsByProduct[prodIdx];
    if (!vis) return;
    vis.activeStyle = styleKey || "all";
    renderCurrentPage();
    const scrollEl = document.getElementById("design-gallery-scroll");
    if (scrollEl) scrollEl.scrollTop = 0;
  },
  onSelectVisualDesign: (prodIdx, design) => {
    const prod = state.products[prodIdx];
    if (!prod || !design) return;
    const prevScrollEl = document.getElementById("design-gallery-scroll");
    const savedScrollTop = prevScrollEl ? prevScrollEl.scrollTop : 0;
    const restoreScroll = () => {
      const nextScrollEl = document.getElementById("design-gallery-scroll");
      if (nextScrollEl) nextScrollEl.scrollTop = savedScrollTop;
    };
    const clearDesignInferredPrefs = () => {
      const nextPrefs = { ...(prod.preferences || {}) };
      for (const k of prod._designInferredKeys || []) {
        delete nextPrefs[k];
      }
      prod._designInferredKeys = [];
      return nextPrefs;
    };
    if (!prod.orig_query_name) prod.orig_query_name = prod.name;
    if (prod.selected_design && prod.selected_design.id === design.id) {
      delete prod.selected_design;
      prod.name = prod.orig_query_name;
      prod.resolved_intent = "";
      prod.preferences = clearDesignInferredPrefs();
      prod.variant = Object.values(prod.preferences).filter(Boolean).join(" · ");
      renderCurrentPage();
      restoreScroll();
      return;
    }
    prod.selected_design = design;
    prod.name = design.clean_query || design.title;
    prod.resolved_intent = design.clean_query || design.title;
    const nextPrefs = clearDesignInferredPrefs();
    const inferred = [];
    if (design.color && !nextPrefs.color) {
      nextPrefs.color = design.color;
      inferred.push("color");
    }
    if (design.fit_type && !nextPrefs.fit) {
      nextPrefs.fit = design.fit_type;
      inferred.push("fit");
    }
    if (design.fabric_type && !nextPrefs.fabric) {
      nextPrefs.fabric = design.fabric_type;
      inferred.push("fabric");
    }
    if (design.design_tags && design.design_tags.length && !nextPrefs.design) {
      nextPrefs.design = design.design_tags[0];
      inferred.push("design");
    }
    prod._designInferredKeys = inferred;
    prod.preferences = nextPrefs;
    prod.variant = Object.values(nextPrefs).filter(Boolean).join(" · ");
    renderCurrentPage();
    restoreScroll();
  },
  onClearVisualDesign: (prodIdx) => {
    const prod = state.products[prodIdx];
    if (!prod) return;
    if (prod.orig_query_name) prod.name = prod.orig_query_name;
    delete prod.selected_design;
    prod.resolved_intent = "";
    const nextPrefs = { ...(prod.preferences || {}) };
    for (const k of prod._designInferredKeys || []) {
      delete nextPrefs[k];
    }
    prod._designInferredKeys = [];
    prod.preferences = nextPrefs;
    prod.variant = Object.values(nextPrefs).filter(Boolean).join(" · ");
    renderCurrentPage();
  },
  onJumpOptionStep: (idx) => {
    state.activeOptionStepIdx = idx;
    const nextStep = state.optionSteps[idx];
    if (nextStep && nextStep.supports_visual_designs) {
      loadVisualDesignsForProduct(nextStep.product_index, false);
    }
    renderCurrentPage();
  },
  onBackToSearch: () => navigate("search"),
  onOpenStores: openSitesStep,
  onSkipAllOptions: () => {
    for (const p of state.products) {
      p.preferences = {};
      p.variant = "";
    }
    runComparison();
  },
  onFinishOptionsCompare: () => runComparison(),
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
      if (s.is_deliverable !== false && s.is_category_compatible !== false && !nextSet.has(s.id)) {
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
    const needsFullRefresh =
      (!state.filters.use_browser_engine && nextFilters.use_browser_engine) ||
      (state.filters.in_stock_only && !nextFilters.in_stock_only);
    state.filters = nextFilters;
    if (!fromTyping) {
      const filterMount = document.getElementById("results-filter-mount");
      if (filterMount) renderFilterBar(filterMount, state, filterBarHandlers);
    }
    if (state.comparison) {
      if (needsFullRefresh) runComparison();
      else scheduleRescore();
    }
  },
  onRefreshLivePrices: () => {
    if (state.products.length) runComparison();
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
  const hasOptions = state.optionSteps.length > 0;
  const hasResults = Boolean(state.comparison);
  const hasDetail = hasResults && Boolean(state.selectedOfferId);

  nav.innerHTML = `
    <button class="step-link ${state.page === "search" ? "active" : ""}" data-nav="search" type="button">
      1. Search &amp; PIN
    </button>
    ${
      hasOptions
        ? `<button class="step-link ${state.page === "options" ? "active" : ""}" data-nav="options" type="button">
            Size / Pack (${state.optionSteps.length})
          </button>`
        : ""
    }
    <button class="step-link ${state.page === "sites" ? "active" : ""}" data-nav="sites" type="button" ${
      hasProducts ? "" : "disabled"
    }>
      Stores (${state.selectedSites.length})
    </button>
    <button class="step-link ${state.page === "results" ? "active" : ""}" data-nav="results" type="button" ${
      hasResults ? "" : "disabled"
    }>
      Best Prices
    </button>
    ${
      hasDetail
        ? `<button class="step-link ${state.page === "details" ? "active" : ""}" data-nav="details" type="button">
            Price Details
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
                  placeholder="PIN or city"
                  title="Enter 6-digit PIN code or city name"
                  value="${escapeHtml(state.location?.pincode || state.location?.city || "")}"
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
        </div>
        <div id="results-filter-mount"></div>
      </div>

      ${
        state.isComparing
          ? renderSearchLoadingBanner(
              "Refreshing prices across selected stores...",
              "Checking current prices, discounts, delivery fees & product details for your area"
            )
          : ""
      }
      ${(cmp.warnings || []).map((w) => `<div class="alert alert-warning">${escapeHtml(w)}</div>`).join("")}

      <div id="results-content-body" class="results-stack"></div>
    </div>
  `;

  const resPinEl = container.querySelector("#res-pin-input");
  let resLocTimer = null;
  const applyInlineLocation = async (rawText) => {
    const val = (rawText || "").trim();
    state.locationDirty = true;
    state.locationInputDraft = val;
    if (!val) {
      state.explicitAllIndia = true;
      state.location = { city: "", pincode: "" };
      state.locationMeta = { source: "manual", label: "", corrected_from: "" };
      await syncSitesForLocation(state.location);
      await runComparison();
      return;
    }
    state.explicitAllIndia = false;
    await resolveLocationQueryIntoState(val, "manual", true);
  };
  resPinEl.addEventListener("input", () => {
    const val = resPinEl.value.trim();
    clearTimeout(resLocTimer);
    if (!val) {
      resLocTimer = setTimeout(() => applyInlineLocation(""), 250);
      return;
    }
    if (/^\d{6}$/.test(val)) {
      applyInlineLocation(val);
    } else if (val.length >= 3 && !/^\d+$/.test(val)) {
      resLocTimer = setTimeout(() => applyInlineLocation(val), 480);
    }
  });
  resPinEl.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      clearTimeout(resLocTimer);
      applyInlineLocation(resPinEl.value);
    }
  });
  container.querySelector("#btn-res-detect-loc").addEventListener("click", () => {
    state.locationDirty = true;
    detectUserLocation({ interactive: true });
  });
  container.querySelector("#btn-res-edit-search").addEventListener("click", () => navigate("search"));
  container.querySelector("#btn-res-edit-sites").addEventListener("click", openSitesStep);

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

  bodyEl.querySelectorAll("[data-open-offer]").forEach((card) => {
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
  bodyEl.querySelectorAll(".btn-switch-intent").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const targetProd = state.products[state.activeProductIdx];
      if (!targetProd) return;
      targetProd.name = btn.dataset.intentQuery || targetProd.name;
      targetProd.category_group = btn.dataset.intentGroup || "general";
      targetProd.resolved_intent = btn.dataset.intentLabel || "";
      targetProd.preferences = {};
      targetProd.variant = "";
      state.productCategories = Array.from(
        new Set(state.products.map((p) => p.category_group).filter(Boolean))
      );
      state.productCategoriesQuerySig = state.products
        .map((p) => `${p.name.trim().toLowerCase()}:${p.category_group || ""}`)
        .join("|");
      await syncSitesForLocation(state.location);
      await runComparison();
    });
  });

  const showAllWeightsBtn = bodyEl.querySelector("#btn-show-all-weights");
  if (showAllWeightsBtn) {
    showAllWeightsBtn.addEventListener("click", async () => {
      const targetProd = state.products[state.activeProductIdx];
      if (!targetProd) return;
      const nextPrefs = { ...(targetProd.preferences || {}) };
      delete nextPrefs.weight;
      targetProd.preferences = nextPrefs;
      targetProd.variant = Object.values(nextPrefs)
        .filter((v) => v && v !== "Any")
        .join(" · ");
      await runComparison();
    });
  }

  const showEstimatesBtn = bodyEl.querySelector("#btn-show-estimates");
  if (showEstimatesBtn) {
    showEstimatesBtn.addEventListener("click", () => {
      state.filters = { ...state.filters, include_demo: true };
      const filterMount = document.getElementById("results-filter-mount");
      if (filterMount) renderFilterBar(filterMount, state, filterBarHandlers);
      scheduleRescore();
    });
  }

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
  if (state.page === "options") {
    if (!state.optionSteps.length || !state.products.length) {
      state.page = "search";
    } else {
      renderCategoryOptionsPage(pageRoot, state, optionsPageHandlers);
      renderCompareTray(document.getElementById("compare-tray"), [], {});
      return;
    }
  }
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
      onToggleWaiveFee: (waiveFee) => {
        state.weights = { ...state.weights, waive_small_order_fee: waiveFee };
        scheduleRescore();
      },
      onVerifyLiveOffer: async (offerId) => {
        if (!state.comparison || state.verifyingOfferId) return;
        state.verifyingOfferId = offerId;
        renderCurrentPage();
        try {
          const resp = await apiFetch("/api/offers/verify-live", {
            method: "POST",
            body: JSON.stringify({
              comparison_id: state.comparison.comparison_id,
              product_index: state.activeProductIdx,
              offer_id: offerId,
              force_refresh: true,
            }),
          });
          if (resp.status === "ok" && resp.comparison) {
            state.comparison = resp.comparison;
            if (resp.updated_offer_id) state.selectedOfferId = resp.updated_offer_id;
            showToast(resp.message || "Verified live store price.", "success");
          } else {
            showToast(resp.message || "Could not verify live page.", resp.status === "blocked" ? "warning" : "info");
          }
        } catch (err) {
          showToast(err.message || "Live verification failed.", "danger");
        } finally {
          state.verifyingOfferId = null;
          renderCurrentPage();
        }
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

async function startSmartSearch() {
  if (!state.products.length) {
    showToast("Enter at least one product first.", "warning");
    navigate("search");
    return;
  }
  state.isComparing = true;
  state.loadingStage = "analyze";
  renderCurrentPage();
  await ensurePendingLocationResolved();
  await applySavedLocationFallbackIfEmpty();
  try {
    const analysis = await apiFetch("/api/search/analyze", {
      method: "POST",
      body: JSON.stringify({
        products: state.products,
        location: state.location,
      }),
    });
    const steps = applyProductAnalysisToState(analysis, true);
    if (state.sitesLocationKey !== locationKeyOf(state.location)) {
      await syncSitesForLocation(state.location);
    }
    state.optionSteps = steps;
    state.activeOptionStepIdx = 0;
    state.visualDesignsByProduct = {};

    if (steps.length > 0) {
      state.isComparing = false;
      state.loadingStage = "";
      navigate("options");
      if (steps[0].supports_visual_designs) {
        loadVisualDesignsForProduct(steps[0].product_index, false);
      }
    } else {
      await runComparison();
    }
  } catch {
    state.isComparing = false;
    state.loadingStage = "";
    await runComparison();
  }
}

async function runComparison() {
  if (!state.products.length) {
    showToast("Enter at least one product first.", "warning");
    navigate("search");
    return;
  }
  state.isComparing = true;
  state.loadingStage = "compare";
  renderCurrentPage();
  await ensurePendingLocationResolved();
  await applySavedLocationFallbackIfEmpty();
  await ensureProductCategoriesAnalyzed();
  if (state.sitesLocationKey !== locationKeyOf(state.location)) {
    await syncSitesForLocation(state.location);
  }
  if (!state.selectedSites.length) {
    state.isComparing = false;
    state.loadingStage = "";
    showToast("Select at least one website.", "warning");
    navigate("sites");
    return;
  }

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
    state.loadingStage = "";
    navigate("results");
  } catch (err) {
    state.isComparing = false;
    state.loadingStage = "";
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

function applyWeightsFromPreferences(prefs) {
  const preset = prefs?.priority_preset || "balanced";
  const applyBank = prefs?.apply_bank_discount !== false;
  if (preset === "budget") {
    state.weights = { ...state.weights, cost_weight: 0.8, review_weight: 0.2, apply_bank_discount: applyBank };
  } else if (preset === "trust") {
    state.weights = { ...state.weights, cost_weight: 0.2, review_weight: 0.8, apply_bank_discount: applyBank };
  } else {
    state.weights = { ...state.weights, cost_weight: 0.5, review_weight: 0.5, apply_bank_discount: applyBank };
  }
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
  state.currency = "INR";
  state.preferences = {
    location: {},
    default_sites: [],
    priority_preset: "balanced",
    apply_bank_discount: true,
    ...(authMe.preferences || {}),
  };
  applyWeightsFromPreferences(state.preferences);

  const savedLoc = state.preferences.location;
  const hasSavedLoc = Boolean(savedLoc && (savedLoc.pincode || savedLoc.city));
  state.hasSavedLocationPref = hasSavedLoc;
  if (hasSavedLoc) {
    state.explicitAllIndia = false;
    state.location = {
      pincode: savedLoc.pincode || "",
      city: savedLoc.city || "",
    };
    state.locationInputDraft = savedLoc.pincode || savedLoc.city || "";
    state.locationMeta = { source: "saved", label: "", corrected_from: "" };
  } else {
    state.location = { city: "", pincode: "" };
    state.locationInputDraft = "";
    state.locationMeta = { source: "none", label: "", corrected_from: "" };
  }

  await syncSitesForLocation(state.location);
  applyDefaultSitesPreference();
  pruneSelectedSitesToDeliverable();
  renderStepNav();
  if (hasSavedLoc) {
    resolveLocationQueryIntoState(savedLoc.pincode || savedLoc.city, "saved", false);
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
    openSettingsModal(document.getElementById("modal-root"), state, {
      onSettingsUpdated: async () => {
        state.explicitAllIndia = false;
        await refreshStatusAndSites();
        renderApp();
        if (state.comparison && (state.page === "results" || state.page === "details")) {
          await runComparison();
        }
      },
    });
  });

  window.addEventListener("hashchange", () => {
    const h = window.location.hash.replace(/^#\/?/, "");
    if (h === "options" && state.optionSteps.length && state.products.length) {
      state.page = "options";
      renderApp();
    } else if (h === "sites" && state.products.length) {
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
