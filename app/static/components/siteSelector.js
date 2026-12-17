import { escapeHtml } from "../utils.js";

export function renderSiteSelector(container, state, handlers) {
  const { sites, selectedSites, showAddSiteForm } = state;
  const selectedSet = new Set(selectedSites);

  container.innerHTML = `
    <div class="panel-header">
      <h2 class="panel-title"><span class="step-num">2</span> Target Websites</h2>
      <div style="display:flex;gap:4px;">
        <button id="btn-sites-all" class="btn btn-ghost btn-sm" type="button">All</button>
        <button id="btn-sites-top4" class="btn btn-ghost btn-sm" type="button">Top 4</button>
        <button id="btn-toggle-add-site" class="btn btn-ghost btn-sm" type="button">+ Site</button>
      </div>
    </div>

    <div class="sites-grid">
      ${sites
        .map((site) => {
          const active = selectedSet.has(site.id);
          return `
          <div class="site-card ${active ? "active" : ""}" data-site-id="${escapeHtml(
            site.id
          )}" role="checkbox" aria-checked="${active}" tabindex="0">
            <div class="site-label">
              <span class="site-dot" style="background:${escapeHtml(site.color)}"></span>
              <span>${escapeHtml(site.name)}</span>
            </div>
            <span class="small">${active ? "✓" : ""}</span>
          </div>
        `;
        })
        .join("")}
    </div>

    ${
      showAddSiteForm
        ? `
      <form id="custom-site-form" style="margin-top:10px;padding-top:10px;border-top:1px solid var(--border);display:flex;flex-direction:column;gap:8px;">
        <div class="form-grid-2">
          <input id="custom-site-name" class="input" type="text" placeholder="Store Name (e.g. Nykaa)" required />
          <input id="custom-site-domain" class="input" type="text" placeholder="Domain (nykaa.com)" required />
        </div>
        <div style="display:flex;gap:6px;justify-content:flex-end;">
          <button id="btn-cancel-site" class="btn btn-ghost btn-sm" type="button">Cancel</button>
          <button class="btn btn-primary btn-sm" type="submit">Add Website</button>
        </div>
      </form>
    `
        : ""
    }
  `;

  container.querySelectorAll(".site-card").forEach((card) => {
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
  container.querySelector("#btn-sites-top4").addEventListener("click", () => {
    handlers.onSetSites(["flipkart", "amazon_in", "croma", "reliance_digital"]);
  });
  container.querySelector("#btn-toggle-add-site").addEventListener("click", () => {
    handlers.onToggleAddSiteForm();
  });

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
