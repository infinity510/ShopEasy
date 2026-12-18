import { escapeHtml, renderSearchLoadingBanner } from "../utils.js";
import { formatLocationStatus } from "./productQueue.js";

export function renderCategoryOptionsPage(container, state, handlers) {
  const {
    optionSteps,
    activeOptionStepIdx,
    products,
    selectedSites,
    location,
    locationMeta,
    isComparing,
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
}
