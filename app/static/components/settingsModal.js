import { apiFetch, escapeHtml, renderSiteMonogram, showToast } from "../utils.js";

export async function openSavedListsModal(modalRoot, handlers) {
  modalRoot.innerHTML = `<div class="modal-backdrop"><div class="modal-dialog"><p>Loading saved lists...</p></div></div>`;
  try {
    const [listsData, histData] = await Promise.all([
      apiFetch("/api/lists"),
      apiFetch("/api/history"),
    ]);

    modalRoot.innerHTML = `
      <div class="modal-backdrop" id="saved-modal-backdrop">
        <div class="modal-dialog" role="dialog" aria-modal="true" aria-label="Saved Lists and History">
          <div class="modal-header">
            <h2 class="modal-title">Saved Shopping Lists &amp; Comparison History</h2>
            <button id="btn-close-saved" class="btn btn-ghost btn-sm" type="button">Close ✕</button>
          </div>

          <h3 style="margin:0 0 8px;font-size:14px;">Saved Lists</h3>
          <div style="display:flex;flex-direction:column;gap:8px;margin-bottom:16px;">
            ${
              listsData.lists.length
                ? listsData.lists
                    .map(
                      (item) => `
                <div class="queue-item">
                  <div>
                    <div class="queue-item-name">${escapeHtml(item.name)}</div>
                    <div class="queue-item-meta">
                      ${item.products.length} product(s) · ${item.selected_sites.length} site(s)
                      ${item.location && (item.location.city || item.location.pincode) ? ` · ${escapeHtml(item.location.city || item.location.pincode)}` : ""}
                    </div>
                  </div>
                  <div style="display:flex;gap:6px;">
                    <button class="btn btn-primary btn-sm btn-load-list" data-id="${escapeHtml(
                      item.id
                    )}" type="button">Load &amp; Compare</button>
                    <button class="btn btn-danger-ghost btn-del-list" data-id="${escapeHtml(
                      item.id
                    )}" type="button">Delete</button>
                  </div>
                </div>
              `
                    )
                    .join("")
                : `<p class="small muted">No saved lists yet. Use "Save List" in Step 1 to save a basket.</p>`
            }
          </div>

          <div class="divider"></div>
          <h3 style="margin:0 0 8px;font-size:14px;">Recent Comparisons</h3>
          <div style="display:flex;flex-direction:column;gap:8px;">
            ${
              histData.history.length
                ? histData.history
                    .map(
                      (h) => `
                <div class="queue-item">
                  <div>
                    <div class="queue-item-name">${escapeHtml(h.summary)}</div>
                    <div class="queue-item-meta">${escapeHtml(
                      new Date(h.created_at).toLocaleString()
                    )}</div>
                  </div>
                  <button class="btn btn-secondary btn-sm btn-load-history" data-id="${escapeHtml(
                    h.id
                  )}" type="button">Open</button>
                </div>
              `
                    )
                    .join("")
                : `<p class="small muted">No recent comparison runs yet.</p>`
            }
          </div>
        </div>
      </div>
    `;

    const close = () => {
      modalRoot.innerHTML = "";
    };
    modalRoot.querySelector("#btn-close-saved").addEventListener("click", close);
    modalRoot.querySelector("#saved-modal-backdrop").addEventListener("click", (e) => {
      if (e.target.id === "saved-modal-backdrop") close();
    });

    modalRoot.querySelectorAll(".btn-load-list").forEach((btn) => {
      btn.addEventListener("click", () => {
        const found = listsData.lists.find((l) => l.id === btn.dataset.id);
        if (found) {
          close();
          handlers.onLoadSavedList(found);
        }
      });
    });

    modalRoot.querySelectorAll(".btn-del-list").forEach((btn) => {
      btn.addEventListener("click", async () => {
        await apiFetch(`/api/lists/${btn.dataset.id}`, { method: "DELETE" });
        openSavedListsModal(modalRoot, handlers);
      });
    });

    modalRoot.querySelectorAll(".btn-load-history").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const payload = await apiFetch(`/api/history/${btn.dataset.id}`);
        close();
        handlers.onLoadHistory(payload);
      });
    });
  } catch (err) {
    modalRoot.innerHTML = "";
    showToast(err.message, "danger");
  }
}

const POPULAR_SITE_IDS = [
  "flipkart",
  "amazon_in",
  "milkbasket",
  "dmart_ready",
  "zepto",
  "blinkit",
  "bigbasket",
  "swiggy_instamart",
  "jiomart",
  "croma",
  "myntra",
  "ajio",
  "nykaa",
];

export async function openSettingsModal(modalRoot, state, handlers) {
  modalRoot.innerHTML = `<div class="modal-backdrop"><div class="modal-dialog"><p>Loading preferences...</p></div></div>`;
  try {
    const [prefRes, sitesRes] = await Promise.all([
      apiFetch("/api/preferences"),
      apiFetch("/api/sites"),
    ]);
    const prefs = prefRes.preferences || {};
    const allSites = sitesRes.sites || state.sites || [];
    const savedLoc = prefs.location || {};

    let draftLoc = {
      pincode: savedLoc.pincode || "",
      city: savedLoc.city || "",
    };
    let draftLocLabel =
      draftLoc.city && draftLoc.pincode
        ? `${draftLoc.city} (${draftLoc.pincode})`
        : draftLoc.pincode || draftLoc.city || "All India";
    let draftSites = new Set(Array.isArray(prefs.default_sites) ? prefs.default_sites : []);
    let draftPriority = prefs.priority_preset || "balanced";
    let draftBankDiscount = prefs.apply_bank_discount !== false;
    const isAuthenticated = Boolean(state.auth?.user?.is_authenticated);

    const renderBody = () => {
      const autoMode = draftSites.size === 0;
      const initialLocValue = draftLoc.pincode || draftLoc.city || "";
      modalRoot.innerHTML = `
        <div class="modal-backdrop" id="settings-modal-backdrop">
          <div class="modal-dialog wide" role="dialog" aria-modal="true" aria-label="Shopping Preferences">
            <div class="modal-header">
              <div>
                <h2 class="modal-title">Shopping Preferences</h2>
                <p class="small muted" style="margin:2px 0 0;">
                  Set your default delivery location &amp; preferred stores—used automatically whenever you don't enter them on Page 1.
                </p>
              </div>
              <button id="btn-close-settings" class="btn btn-ghost btn-sm" type="button">Close ✕</button>
            </div>

            <div style="display:flex;flex-direction:column;gap:14px;">
              <!-- 1. Default Location -->
              <div class="pref-card">
                <div class="step-block-label" style="margin-bottom:8px;">
                  <span>Default Delivery PIN Code or City</span>
                  <span id="pref-loc-pill" class="pill ${
                    draftLoc.pincode || draftLoc.city ? "pill-success" : "pill-neutral"
                  }">${escapeHtml(draftLocLabel)}</span>
                </div>
                <div class="pincode-row">
                  <input
                    id="pref-location-input"
                    class="input"
                    type="text"
                    placeholder="Enter 6-digit PIN or city name (e.g. Bengaluru, 560043)"
                    value="${escapeHtml(initialLocValue)}"
                  />
                  <button id="btn-pref-detect" class="btn btn-secondary btn-sm" type="button">Detect</button>
                  <button id="btn-pref-clear" class="btn btn-ghost btn-sm" type="button">Clear</button>
                </div>
                <div id="pref-loc-note" class="small muted" style="margin-top:6px;">
                  Typos like "Banglore" or "Mubai" automatically match the closest Indian city.
                </div>
              </div>

              <!-- 2. Default Websites / Stores -->
              <div class="pref-card">
                <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:10px;">
                  <div>
                    <div style="font-weight:700;font-size:13px;">Default Shopping Websites</div>
                    <div class="small muted">
                      ${
                        autoMode
                          ? "Auto: Includes all Indian stores that deliver to your PIN/city."
                          : `${draftSites.size} preferred store(s) selected as your default list.`
                      }
                    </div>
                  </div>
                  <div style="display:flex;gap:6px;flex-wrap:wrap;">
                    <button id="btn-pref-sites-auto" class="btn btn-sm ${
                      autoMode ? "btn-primary" : "btn-secondary"
                    }" type="button">Auto (All Delivering)</button>
                    <button id="btn-pref-sites-popular" class="btn btn-secondary btn-sm" type="button">Popular</button>
                    <button id="btn-pref-sites-all" class="btn btn-secondary btn-sm" type="button">Select All</button>
                  </div>
                </div>

                <div class="pref-sites-grid">
                  ${allSites
                    .map((site) => {
                      const active = draftSites.has(site.id);
                      return `
                        <button
                          class="pref-site-chip ${active ? "active" : ""}"
                          type="button"
                          data-pref-site="${escapeHtml(site.id)}"
                        >
                          ${renderSiteMonogram(site.id, site.name, allSites, true)}
                          <span style="flex:1;text-align:left;font-weight:600;font-size:12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">
                            ${escapeHtml(site.name)}
                          </span>
                          <span style="font-weight:800;color:${active ? "var(--primary)" : "var(--text-subtle)"};">
                            ${active ? "✓" : "+"}
                          </span>
                        </button>
                      `;
                    })
                    .join("")}
                </div>
              </div>

              <!-- 3. Ranking & Offer Defaults -->
              <div class="pref-card">
                <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;">
                  <div>
                    <div style="font-weight:700;font-size:13px;margin-bottom:6px;">Default Deal Ranking Priority</div>
                    <div class="selectable-chips">
                      ${[
                        { id: "balanced", label: "Balanced (Review + Cost)" },
                        { id: "budget", label: "Lowest Cost" },
                        { id: "trust", label: "Best Reviews" },
                      ]
                        .map(
                          (opt) => `
                        <button
                          class="select-pill pref-priority-pill ${draftPriority === opt.id ? "active" : ""}"
                          type="button"
                          data-priority="${opt.id}"
                        >${escapeHtml(opt.label)}</button>
                      `
                        )
                        .join("")}
                    </div>
                  </div>
                  <label class="toggle-row" style="font-size:13px;">
                    <span>Auto-apply bank/card discounts</span>
                    <input id="chk-pref-bank" type="checkbox" ${draftBankDiscount ? "checked" : ""} />
                  </label>
                </div>
              </div>
            </div>

            <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-top:16px;">
              <span class="small muted">
                ${
                  isAuthenticated
                    ? `Saved to your Google account (${escapeHtml(state.auth.user.email)})`
                    : "Saved automatically in your browser profile"
                }
              </span>
              <div style="display:flex;gap:8px;">
                <button id="btn-cancel-settings" class="btn btn-ghost" type="button">Cancel</button>
                <button id="btn-save-preferences" class="btn btn-primary" type="button">Save Preferences</button>
              </div>
            </div>
          </div>
        </div>
      `;

      const close = () => {
        modalRoot.innerHTML = "";
      };
      modalRoot.querySelector("#btn-close-settings").addEventListener("click", close);
      modalRoot.querySelector("#btn-cancel-settings").addEventListener("click", close);
      modalRoot.querySelector("#settings-modal-backdrop").addEventListener("click", (e) => {
        if (e.target.id === "settings-modal-backdrop") close();
      });

      const locInput = modalRoot.querySelector("#pref-location-input");
      const locPill = modalRoot.querySelector("#pref-loc-pill");
      const locNote = modalRoot.querySelector("#pref-loc-note");
      let locResolveTimer = null;
      let lastResolvedQuery = (locInput.value || "").trim();

      const resolveDraftLocation = async (rawVal) => {
        const q = (rawVal || "").trim();
        if (!q) {
          draftLoc = { pincode: "", city: "" };
          draftLocLabel = "All India";
          lastResolvedQuery = "";
          locPill.textContent = "All India";
          locPill.className = "pill pill-neutral";
          locNote.textContent = "Typos like \"Banglore\" or \"Mubai\" automatically match the closest Indian city.";
          return;
        }
        try {
          const res = await apiFetch(`/api/location/resolve?q=${encodeURIComponent(q)}`);
          if ((locInput.value || "").trim() !== q) return;
          draftLoc = { pincode: res.pincode || "", city: res.city || "" };
          draftLocLabel = res.label || q;
          lastResolvedQuery = q;
          locPill.textContent = draftLocLabel;
          locPill.className = `pill ${res.is_specified ? "pill-success" : "pill-neutral"}`;
          locNote.textContent = res.corrected_from
            ? `Matched closest city: "${res.corrected_from}" → ${res.city}`
            : "Saved as your default delivery PIN/city.";
        } catch {
          // Ignore transient lookup error while typing
        }
      };

      locInput.addEventListener("input", () => {
        const val = locInput.value.trim();
        clearTimeout(locResolveTimer);
        if (!val) {
          resolveDraftLocation("");
          return;
        }
        if (/^\d{6}$/.test(val)) {
          resolveDraftLocation(val);
        } else {
          locResolveTimer = setTimeout(() => resolveDraftLocation(val), 320);
        }
      });

      modalRoot.querySelector("#btn-pref-detect").addEventListener("click", async () => {
        locNote.textContent = "Detecting your location...";
        try {
          const data = await apiFetch("/api/location/detect?mode=ip");
          if (data.detected) {
            draftLoc = { pincode: data.pincode || "", city: data.city || "" };
            draftLocLabel = data.label || `${data.city} (${data.pincode})`;
            locInput.value = data.pincode || data.city || "";
            locPill.textContent = draftLocLabel;
            locPill.className = "pill pill-success";
            locNote.textContent = "Location auto-detected.";
          } else {
            locNote.textContent = data.message || "Enter a 6-digit PIN code or city name.";
          }
        } catch {
          locNote.textContent = "Enter a 6-digit PIN code or city name.";
        }
      });

      modalRoot.querySelector("#btn-pref-clear").addEventListener("click", () => {
        clearTimeout(locResolveTimer);
        locInput.value = "";
        resolveDraftLocation("");
      });

      modalRoot.querySelector("#btn-pref-sites-auto").addEventListener("click", () => {
        draftSites.clear();
        renderBody();
      });
      modalRoot.querySelector("#btn-pref-sites-popular").addEventListener("click", () => {
        draftSites = new Set(POPULAR_SITE_IDS.filter((id) => allSites.some((s) => s.id === id)));
        renderBody();
      });
      modalRoot.querySelector("#btn-pref-sites-all").addEventListener("click", () => {
        draftSites = new Set(allSites.map((s) => s.id));
        renderBody();
      });

      modalRoot.querySelectorAll("[data-pref-site]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const sid = btn.dataset.prefSite;
          if (draftSites.has(sid)) draftSites.delete(sid);
          else draftSites.add(sid);
          renderBody();
        });
      });

      modalRoot.querySelectorAll("[data-priority]").forEach((btn) => {
        btn.addEventListener("click", () => {
          draftPriority = btn.dataset.priority;
          renderBody();
        });
      });

      modalRoot.querySelector("#chk-pref-bank").addEventListener("change", (e) => {
        draftBankDiscount = e.target.checked;
      });

      modalRoot.querySelector("#btn-save-preferences").addEventListener("click", async () => {
        clearTimeout(locResolveTimer);
        const rawTyped = locInput.value.trim();
        if (rawTyped && (rawTyped !== lastResolvedQuery || !(draftLoc.pincode || draftLoc.city))) {
          await resolveDraftLocation(rawTyped);
        }
        try {
          const res = await apiFetch("/api/preferences", {
            method: "POST",
            body: JSON.stringify({
              location: rawTyped ? { pincode: draftLoc.pincode, city: draftLoc.city } : { pincode: "", city: "" },
              default_sites: Array.from(draftSites),
              priority_preset: draftPriority,
              apply_bank_discount: draftBankDiscount,
            }),
          });
          showToast("Shopping preferences saved!", "success");
          close();
          if (handlers && handlers.onSettingsUpdated) {
            await handlers.onSettingsUpdated(res.preferences);
          }
        } catch (err) {
          showToast(err.message, "danger");
        }
      });
    };

    renderBody();
  } catch (err) {
    modalRoot.innerHTML = "";
    showToast(err.message, "danger");
  }
}
