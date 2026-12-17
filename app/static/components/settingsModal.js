import { apiFetch, escapeHtml, showToast } from "../utils.js";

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

export async function openSettingsModal(modalRoot, handlers) {
  modalRoot.innerHTML = `<div class="modal-backdrop"><div class="modal-dialog"><p>Loading settings...</p></div></div>`;
  try {
    const [settingsRes, offersRes] = await Promise.all([
      apiFetch("/api/settings"),
      apiFetch("/api/offers/custom"),
    ]);
    const s = settingsRes.settings;

    modalRoot.innerHTML = `
      <div class="modal-backdrop" id="settings-modal-backdrop">
        <div class="modal-dialog" role="dialog" aria-modal="true" aria-label="Preferences and Custom Quotes">
          <div class="modal-header">
            <h2 class="modal-title">Preferences &amp; My Quotes</h2>
            <button id="btn-close-settings" class="btn btn-ghost btn-sm" type="button">Close ✕</button>
          </div>

          <form id="settings-form" style="display:flex;flex-direction:column;gap:12px;">
            <div>
              <label class="field-label" for="set-currency">Display Currency</label>
              <select id="set-currency" class="select">
                <option value="INR" ${s.currency === "INR" ? "selected" : ""}>INR (₹)</option>
                <option value="USD" ${s.currency === "USD" ? "selected" : ""}>USD ($)</option>
                <option value="EUR" ${s.currency === "EUR" ? "selected" : ""}>EUR (€)</option>
              </select>
            </div>

            <div style="display:flex;justify-content:flex-end;">
              <button class="btn btn-primary" type="submit">Save Preferences</button>
            </div>
          </form>

          <div class="divider"></div>
          <h3 style="margin:0 0 8px;font-size:14px;">Saved Custom Seller Quotes (${offersRes.offers.length})</h3>
          <div style="display:flex;flex-direction:column;gap:6px;max-height:220px;overflow-y:auto;">
            ${
              offersRes.offers.length
                ? offersRes.offers
                    .map(
                      ({ query_pattern, offer }) => `
                <div class="queue-item">
                  <div class="small">
                    <strong>${escapeHtml(offer.product_title)}</strong>
                    <div class="muted">${escapeHtml(offer.site_name)} · ${escapeHtml(
                        offer.dealer_name
                      )} · ₹${offer.listed_price} (query: "${escapeHtml(query_pattern)}")</div>
                  </div>
                  <button class="btn btn-danger-ghost btn-del-saved-offer" data-id="${escapeHtml(
                    offer.id
                  )}" type="button">Delete</button>
                </div>
              `
                    )
                    .join("")
                : `<p class="small muted">No custom seller quotes added yet. Use "+ Add Quote" on the deals page to add one.</p>`
            }
          </div>
        </div>
      </div>
    `;

    const close = () => {
      modalRoot.innerHTML = "";
    };
    modalRoot.querySelector("#btn-close-settings").addEventListener("click", close);
    modalRoot.querySelector("#settings-modal-backdrop").addEventListener("click", (e) => {
      if (e.target.id === "settings-modal-backdrop") close();
    });

    modalRoot.querySelector("#settings-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const currency = modalRoot.querySelector("#set-currency").value;
      await apiFetch("/api/settings", {
        method: "POST",
        body: JSON.stringify({ currency }),
      });
      showToast("Preferences saved.", "success");
      close();
      handlers.onSettingsUpdated();
    });

    modalRoot.querySelectorAll(".btn-del-saved-offer").forEach((btn) => {
      btn.addEventListener("click", async () => {
        await apiFetch(`/api/offers/custom/${btn.dataset.id}`, { method: "DELETE" });
        openSettingsModal(modalRoot, handlers);
        handlers.onSettingsUpdated();
      });
    });
  } catch (err) {
    modalRoot.innerHTML = "";
    showToast(err.message, "danger");
  }
}
