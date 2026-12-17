import { escapeHtml } from "../utils.js";

const POPULAR_IDS = [
  "flipkart",
  "amazon_in",
  "zepto",
  "blinkit",
  "bigbasket",
  "swiggy_instamart",
  "jiomart",
  "croma",
];

export function renderSitesPage(container, state, handlers) {
  const { sites, selectedSites, showAddSiteForm, products, location, isComparing } = state;
  const selectedSet = new Set(selectedSites);
  const locText =
    location.city && location.pincode
      ? `${location.city} (${location.pincode})`
      : location.city || location.pincode || "All India";

  const categories = ["Marketplace", "Quick Commerce", "Electronics", "Fashion & Beauty", "Custom"];
  const grouped = categories
    .map((cat) => ({
      cat,
      items: sites.filter((s) => (s.category || (s.is_custom ? "Custom" : "Marketplace")) === cat),
    }))
    .filter((g) => g.items.length > 0);

  container.innerHTML = `
    <div class="center-card wide-card">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-bottom:14px;">
        <button id="btn-back-search" class="btn btn-ghost btn-sm" type="button">← Edit Products &amp; Location</button>
        <div style="display:flex;gap:6px;flex-wrap:wrap;">
          ${products.map((p) => `<span class="pill pill-info">${escapeHtml(p.name)} ×${p.quantity}</span>`).join("")}
          <span class="pill pill-success">📍 ${escapeHtml(locText)}</span>
        </div>
      </div>

      <div style="display:flex;justify-content:space-between;align-items:flex-end;flex-wrap:wrap;gap:10px;margin-bottom:14px;">
        <div>
          <h2 class="hero-title" style="font-size:23px;">Select Websites to Compare</h2>
          <p class="hero-subtitle" style="margin-bottom:0;">
            Choose Indian marketplaces, 10–30 min quick-commerce apps, electronics chains, or fashion stores.
          </p>
        </div>
        <div style="display:flex;gap:6px;flex-wrap:wrap;">
          <button id="btn-sites-all" class="btn btn-secondary btn-sm" type="button">All (${sites.length})</button>
          <button id="btn-sites-popular" class="btn btn-secondary btn-sm" type="button">Popular</button>
          <button id="btn-sites-qcom" class="btn btn-secondary btn-sm" type="button">Quick Commerce</button>
          <button id="btn-sites-elec" class="btn btn-secondary btn-sm" type="button">Electronics</button>
          <button id="btn-toggle-add-site" class="btn btn-ghost btn-sm" type="button">+ Custom Store</button>
        </div>
      </div>

      ${grouped
        .map(
          ({ cat, items }) => `
        <div style="margin-bottom:14px;">
          <div class="small muted" style="font-weight:700;text-transform:uppercase;letter-spacing:0.05em;margin-bottom:8px;">
            ${escapeHtml(cat)}
          </div>
          <div class="store-select-grid" style="margin:0;">
            ${items
              .map((site) => {
                const active = selectedSet.has(site.id);
                return `
                <div class="store-tile ${active ? "active" : ""}" data-site-id="${escapeHtml(
                  site.id
                )}" role="checkbox" aria-checked="${active}" tabindex="0">
                  <div style="display:flex;align-items:center;gap:10px;min-width:0;">
                    <span class="site-dot" style="background:${escapeHtml(site.color)}"></span>
                    <div style="min-width:0;">
                      <div style="font-weight:700;font-size:13px;">${escapeHtml(site.name)}</div>
                      <div class="small muted">${escapeHtml(site.domain)}</div>
                    </div>
                  </div>
                  <span style="font-weight:800;color:${active ? "var(--primary)" : "var(--text-subtle)"};">
                    ${active ? "✓" : "+"}
                  </span>
                </div>
              `;
              })
              .join("")}
          </div>
        </div>
      `
        )
        .join("")}

      ${
        showAddSiteForm
          ? `
        <form id="custom-site-form" style="margin-bottom:18px;padding:12px;border:1px solid var(--border);border-radius:var(--radius-sm);background:var(--surface-alt);display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
          <input id="custom-site-name" class="input" style="max-width:220px;" type="text" placeholder="Store Name (e.g. Purple)" required />
          <input id="custom-site-domain" class="input" style="max-width:240px;" type="text" placeholder="Domain (purplle.com)" required />
          <button class="btn btn-primary btn-sm" type="submit">Add Store</button>
          <button id="btn-cancel-site" class="btn btn-ghost btn-sm" type="button">Cancel</button>
        </form>
      `
          : ""
      }

      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-top:8px;">
        <span class="small muted">${selectedSites.length} website(s) selected</span>
        <button id="btn-run-compare-page2" class="btn btn-primary btn-lg" type="button" ${
          !products.length || isComparing ? "disabled" : ""
        }>
          ${isComparing ? "Finding Best Deals..." : "Compare Deals & Dealers →"}
        </button>
      </div>
    </div>
  `;

  container.querySelector("#btn-back-search").addEventListener("click", handlers.onBackToSearch);
  container.querySelector("#btn-run-compare-page2").addEventListener("click", handlers.onRunCompare);

  container.querySelectorAll(".store-tile").forEach((card) => {
    const toggle = () => handlers.onToggleSite(card.dataset.siteId);
    card.addEventListener("click", toggle);
    card.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        toggle();
      }
    });
  });

  container.querySelector("#btn-sites-all").addEventListener("click", () => {
    handlers.onSetSites(sites.map((s) => s.id));
  });
  container.querySelector("#btn-sites-popular").addEventListener("click", () => {
    handlers.onSetSites(POPULAR_IDS.filter((id) => sites.some((s) => s.id === id)));
  });
  container.querySelector("#btn-sites-qcom").addEventListener("click", () => {
    handlers.onSetSites(sites.filter((s) => s.category === "Quick Commerce").map((s) => s.id));
  });
  container.querySelector("#btn-sites-elec").addEventListener("click", () => {
    handlers.onSetSites(sites.filter((s) => s.category === "Electronics").map((s) => s.id));
  });
  container.querySelector("#btn-toggle-add-site").addEventListener("click", handlers.onToggleAddSiteForm);

  if (showAddSiteForm) {
    container.querySelector("#btn-cancel-site").addEventListener("click", handlers.onToggleAddSiteForm);
    container.querySelector("#custom-site-form").addEventListener("submit", (e) => {
      e.preventDefault();
      const name = container.querySelector("#custom-site-name").value.trim();
      const domain = container.querySelector("#custom-site-domain").value.trim();
      if (name && domain) handlers.onAddCustomSite({ name, domain });
    });
  }
}
