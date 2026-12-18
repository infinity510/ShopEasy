import { escapeHtml, formatMoney, renderSearchLoadingBanner } from "../utils.js";
import { formatLocationStatus } from "./productQueue.js";

function _renderVisualDesignGallery(step, productObj, visualState) {
  if (!step.supports_visual_designs) return "";
  const selected = productObj.selected_design || null;
  const designs = (visualState && visualState.designs) || [];
  const loading = Boolean(visualState && visualState.loading);
  const error = (visualState && visualState.error) || "";
  const storesChecked = (visualState && visualState.stores_checked) || [];
  const activeStyle = (visualState && visualState.activeStyle) || "all";

  const styleCounts = new Map();
  for (const d of designs) {
    for (const tg of d.design_tags || []) {
      styleCounts.set(tg, (styleCounts.get(tg) || 0) + 1);
    }
  }
  const topStyles = [...styleCounts.entries()]
    .sort((a, b) => b[1] - a[1])
    .slice(0, 10);

  const filteredDesigns =
    activeStyle === "all"
      ? designs
      : designs.filter((d) =>
          (d.design_tags || []).some((tg) => tg.toLowerCase() === activeStyle.toLowerCase())
        );

  return `
    <div class="option-section-card" style="border-color:rgba(99,102,241,0.35);">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:8px;">
        <div>
          <div class="option-section-label" style="margin-bottom:2px;display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
            <span>Browse All Unique Designs &amp; Photos</span>
            ${
              designs.length
                ? `<span class="pill pill-info">${filteredDesigns.length} ${
                    activeStyle === "all" ? "Unique Styles" : `in ${escapeHtml(activeStyle)}`
                  }</span>`
                : ""
            }
          </div>
          <div class="small muted">
            Scroll through unique styles across stores — click any photo to compare prices${
              storesChecked.length ? ` · checked ${escapeHtml(storesChecked.slice(0, 6).join(", "))}` : ""
            }
          </div>
        </div>
        <button id="btn-refresh-visual-designs" class="btn btn-secondary btn-sm" type="button" ${
          loading ? "disabled" : ""
        }>
          ${loading ? "Loading Photos..." : "↻ Refresh Store Photos"}
        </button>
      </div>

      ${
        !loading && topStyles.length > 1
          ? `
        <div class="design-filter-bar" role="tablist" aria-label="Filter unique designs by style">
          <button
            type="button"
            class="chip-btn design-filter-chip ${activeStyle === "all" ? "active" : ""}"
            data-design-filter="all"
          >
            All Unique (${designs.length})
          </button>
          ${topStyles
            .map(
              ([tg, cnt]) => `
            <button
              type="button"
              class="chip-btn design-filter-chip ${
                activeStyle.toLowerCase() === tg.toLowerCase() ? "active" : ""
              }"
              data-design-filter="${escapeHtml(tg)}"
            >
              ${escapeHtml(tg)} (${cnt})
            </button>
          `
            )
            .join("")}
        </div>
      `
          : ""
      }

      ${
        selected
          ? `
        <div class="selected-design-banner">
          <div style="display:flex;align-items:center;gap:10px;min-width:0;flex:1;">
            ${
              selected.image_url
                ? `<img class="offer-thumb" src="${escapeHtml(selected.image_url)}" alt="" onerror="this.remove()" />`
                : ""
            }
            <div style="min-width:0;">
              <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                <span class="pill pill-success">✓ Selected Design</span>
                <span class="small muted">${escapeHtml(selected.site_name)} · ${escapeHtml(
              formatMoney(selected.price)
            )}</span>
              </div>
              <div style="font-weight:700;font-size:13px;margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">
                ${escapeHtml(selected.title)}
              </div>
            </div>
          </div>
          <div style="display:flex;gap:6px;flex-wrap:wrap;">
            <button id="btn-clear-visual-design" class="btn btn-ghost btn-sm" type="button">Change Design</button>
            <button id="btn-compare-selected-design" class="btn btn-primary btn-sm" type="button">Compare Selected →</button>
          </div>
        </div>
      `
          : ""
      }

      ${
        loading
          ? renderSearchLoadingBanner(
              "Fetching unique product photos & styles across stores...",
              "Collecting diverse designs, photos & live prices for your search"
            )
          : error
          ? `<div class="alert alert-warning">${escapeHtml(error)}</div>`
          : filteredDesigns.length
          ? `
          <div class="design-gallery-scroll" id="design-gallery-scroll" tabindex="0" aria-label="Scrollable unique designs gallery">
            <div class="design-gallery-grid">
              ${filteredDesigns
                .map((d, dIdx) => {
                  const isSel = selected && selected.id === d.id;
                  const discPct = d.mrp > d.price ? Math.round(((d.mrp - d.price) / d.mrp) * 100) : 0;
                  const imgLoading = dIdx < 12 ? "eager" : "lazy";
                  return `
                  <div
                    class="design-card ${isSel ? "selected" : ""}"
                    data-design-id="${escapeHtml(d.id)}"
                    role="button"
                    tabindex="0"
                  >
                    <div class="design-card-media">
                      ${
                        d.image_url
                          ? `<img src="${escapeHtml(d.image_url)}" alt="${escapeHtml(
                              d.title
                            )}" loading="${imgLoading}" onerror="this.style.display='none';this.nextElementSibling.style.display='flex';" />
                             <div class="design-card-fallback" style="display:none;">👕</div>`
                          : `<div class="design-card-fallback">👕</div>`
                      }
                      <span class="design-store-badge">${escapeHtml(d.site_name)}</span>
                      ${isSel ? `<span class="design-picked-badge">✓ Picked</span>` : ""}
                    </div>
                    <div class="design-card-body">
                      <div class="design-card-title" title="${escapeHtml(d.title)}">${escapeHtml(d.title)}</div>
                      ${
                        (d.design_tags && d.design_tags.length) || d.color
                          ? `<div class="design-tags-row">
                              ${(d.design_tags || [])
                                .slice(0, 2)
                                .map((tg) => `<span class="pill pill-neutral">${escapeHtml(tg)}</span>`)
                                .join("")}
                              ${
                                d.color && !(d.design_tags || []).some((tg) => tg.toLowerCase() === d.color.toLowerCase())
                                  ? `<span class="pill pill-info">${escapeHtml(d.color)}</span>`
                                  : ""
                              }
                            </div>`
                          : ""
                      }
                      <div style="display:flex;justify-content:space-between;align-items:baseline;margin-top:auto;padding-top:6px;">
                        <div>
                          <strong class="mono" style="font-size:14px;">${d.source_label === "Catalog" ? "~" : ""}${formatMoney(d.price)}</strong>
                          ${
                            discPct > 0
                              ? `<span class="small" style="color:var(--success);font-weight:700;margin-left:4px;">${discPct}% off</span>`
                              : ""
                          }
                          ${
                            d.source_label === "Catalog"
                              ? `<span class="pill pill-neutral" style="margin-left:4px;font-size:10px;padding:1px 6px;">~Est.</span>`
                              : ""
                          }
                        </div>
                        ${
                          d.rating > 0
                            ? `<span class="small muted">${d.rating.toFixed(1)}★</span>`
                            : ""
                        }
                      </div>
                    </div>
                  </div>
                `;
                })
                .join("")}
            </div>
          </div>
          ${
            filteredDesigns.length > 6
              ? `<div class="design-scroll-footer">
                  <span>Showing all ${filteredDesigns.length} unique designs · Scroll inside box to browse more ↓</span>
                </div>`
              : ""
          }
        `
          : `<div class="small muted">No matching designs found for this filter — click All Unique or ↻ Refresh Store Photos above.</div>`
      }
    </div>
  `;
}

export function renderCategoryOptionsPage(container, state, handlers) {
  const {
    optionSteps,
    activeOptionStepIdx,
    products,
    selectedSites,
    location,
    locationMeta,
    isComparing,
    visualDesignsByProduct = {},
  } = state;

  if (!optionSteps || !optionSteps.length) {
    handlers.onSkipAllOptions();
    return;
  }

  const safeIdx = Math.min(Math.max(0, activeOptionStepIdx), optionSteps.length - 1);
  const step = optionSteps[safeIdx];
  const productObj = products[step.product_index];
  if (!productObj) {
    handlers.onSkipAllOptions();
    return;
  }

  const currentPrefs = productObj.preferences || {};
  const defaults = step.defaults || {};
  const intentOptions = Array.isArray(step.intent_options) ? step.intent_options : [];
  const hasMoreSteps = safeIdx < optionSteps.length - 1;
  const locText = formatLocationStatus(location, locationMeta);
  const visualState = visualDesignsByProduct[step.product_index] || null;

  container.innerHTML = `
    <div class="center-card">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:14px;">
        <button id="btn-opt-back" class="btn btn-ghost btn-sm" type="button">
          ${safeIdx > 0 ? "← Previous Product" : "← Edit Search"}
        </button>
        <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
          <span class="pill pill-neutral">📍 ${escapeHtml(locText)} · ${selectedSites.length} apps</span>
        </div>
      </div>

      ${
        optionSteps.length > 1
          ? `
        <div class="option-step-pills">
          ${optionSteps
            .map(
              (s, i) => `
            <button
              class="select-pill opt-tab-jump ${i === safeIdx ? "active" : ""}"
              type="button"
              data-step-idx="${i}"
            >
              ${i + 1}. ${escapeHtml(s.category_label)}: ${escapeHtml(s.query_name)}
            </button>
          `
            )
            .join("")}
        </div>
      `
          : ""
      }

      <div style="margin-bottom:16px;">
        <div class="small" style="font-weight:700;color:var(--primary);text-transform:uppercase;letter-spacing:0.04em;">
          ${escapeHtml(step.category_label)}
          ${optionSteps.length > 1 ? ` · Step ${safeIdx + 1} of ${optionSteps.length}` : ""}
        </div>
        <h2 class="hero-title" style="font-size:22px;margin-top:4px;">${escapeHtml(step.page_title)}</h2>
        <p class="hero-subtitle" style="margin-bottom:0;">${escapeHtml(step.agent_summary)}</p>
      </div>

      ${
        intentOptions.length >= 2
          ? `
        <div class="option-section-card" style="border-color:var(--primary);">
          <div class="option-section-label">Choose Exact Product Meaning</div>
          <div class="selectable-chips">
            ${intentOptions
              .map((opt, oIdx) => {
                const isSelectedIntent =
                  (productObj.category_group && productObj.category_group === opt.category_group &&
                    (!productObj.resolved_intent || productObj.resolved_intent === opt.label)) ||
                  (!productObj.resolved_intent && oIdx === 0);
                return `
                <button
                  class="select-pill opt-intent-pill ${isSelectedIntent ? "active" : ""}"
                  type="button"
                  data-step-idx="${safeIdx}"
                  data-prod-idx="${step.product_index}"
                  data-intent-idx="${oIdx}"
                >
                  ${escapeHtml(opt.label)}
                </button>
              `;
              })
              .join("")}
          </div>
        </div>
      `
          : ""
      }

      ${step.option_groups
        .map((grp) => {
          const activeVal = currentPrefs[grp.key] ?? defaults[grp.key] ?? "Any";
          return `
          <div class="option-section-card">
            <div class="option-section-label">${escapeHtml(grp.label)}</div>
            <div class="selectable-chips">
              ${grp.options
                .map((opt) => {
                  const isActive = String(activeVal).toLowerCase() === String(opt).toLowerCase();
                  return `
                  <button
                    class="select-pill opt-choice-pill ${isActive ? "active" : ""}"
                    type="button"
                    data-prod-idx="${step.product_index}"
                    data-opt-key="${escapeHtml(grp.key)}"
                    data-opt-val="${escapeHtml(opt)}"
                  >
                    ${escapeHtml(opt)}
                  </button>
                `;
                })
                .join("")}
            </div>
          </div>
        `;
        })
        .join("")}

      ${_renderVisualDesignGallery(step, productObj, visualState)}

      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-top:20px;">
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          <button id="btn-opt-skip-compare" class="btn btn-ghost btn-sm" type="button" ${
            isComparing ? "disabled" : ""
          }>
            Skip Options &amp; Compare All
          </button>
          <button id="btn-opt-stores" class="btn btn-secondary btn-sm" type="button">
            Choose Stores (${selectedSites.length})
          </button>
        </div>

        <button id="btn-opt-next" class="btn btn-primary btn-lg" type="button" ${
          isComparing ? "disabled" : ""
        }>
          ${
            hasMoreSteps
              ? `Next: ${escapeHtml(optionSteps[safeIdx + 1].category_label)} →`
              : isComparing
              ? `<span class="btn-spinner" aria-hidden="true"></span>AI Finding Best Choice...`
              : "Let AI Compare & Pick Best →"
          }
        </button>
      </div>
      ${
        isComparing
          ? renderSearchLoadingBanner(
              "AI is loading stores & finding best deals...",
              "Checking live product pages, in-stock status & delivery speed for your options"
            )
          : ""
      }
    </div>
  `;

  container.querySelectorAll(".opt-intent-pill").forEach((btn) => {
    btn.addEventListener("click", () => {
      const intentOpt = intentOptions[Number(btn.dataset.intentIdx)];
      if (intentOpt && handlers.onSelectIntent) {
        handlers.onSelectIntent(Number(btn.dataset.stepIdx), Number(btn.dataset.prodIdx), intentOpt);
      }
    });
  });

  container.querySelectorAll(".opt-choice-pill").forEach((btn) => {
    btn.addEventListener("click", () => {
      handlers.onSetOption(
        Number(btn.dataset.prodIdx),
        btn.dataset.optKey,
        btn.dataset.optVal
      );
    });
  });

  container.querySelectorAll(".opt-tab-jump").forEach((btn) => {
    btn.addEventListener("click", () => {
      handlers.onJumpOptionStep(Number(btn.dataset.stepIdx));
    });
  });

  container.querySelector("#btn-opt-back").addEventListener("click", () => {
    if (safeIdx > 0) handlers.onJumpOptionStep(safeIdx - 1);
    else handlers.onBackToSearch();
  });

  container.querySelector("#btn-opt-skip-compare").addEventListener("click", handlers.onSkipAllOptions);
  container.querySelector("#btn-opt-stores").addEventListener("click", handlers.onOpenStores);

  container.querySelector("#btn-opt-next").addEventListener("click", () => {
    if (hasMoreSteps) {
      handlers.onJumpOptionStep(safeIdx + 1);
    } else {
      handlers.onFinishOptionsCompare();
    }
  });

  const refDesignBtn = container.querySelector("#btn-refresh-visual-designs");
  if (refDesignBtn && handlers.onRefreshVisualDesigns) {
    refDesignBtn.addEventListener("click", () => handlers.onRefreshVisualDesigns(step.product_index));
  }
  const clrDesignBtn = container.querySelector("#btn-clear-visual-design");
  if (clrDesignBtn && handlers.onClearVisualDesign) {
    clrDesignBtn.addEventListener("click", () => handlers.onClearVisualDesign(step.product_index));
  }
  const cmpDesignBtn = container.querySelector("#btn-compare-selected-design");
  if (cmpDesignBtn) {
    cmpDesignBtn.addEventListener("click", () => {
      if (hasMoreSteps) handlers.onJumpOptionStep(safeIdx + 1);
      else handlers.onFinishOptionsCompare();
    });
  }
  const loadedDesigns = (visualState && visualState.designs) || [];
  container.querySelectorAll("[data-design-filter]").forEach((fBtn) => {
    fBtn.addEventListener("click", () => {
      if (handlers.onSetVisualDesignFilter) {
        handlers.onSetVisualDesignFilter(step.product_index, fBtn.dataset.designFilter || "all");
      }
    });
  });
  container.querySelectorAll("[data-design-id]").forEach((cardEl) => {
    const pick = () => {
      const target = loadedDesigns.find((d) => d.id === cardEl.dataset.designId);
      if (target && handlers.onSelectVisualDesign) {
        handlers.onSelectVisualDesign(step.product_index, target);
      }
    };
    cardEl.addEventListener("click", pick);
    cardEl.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        pick();
      }
    });
  });
}
