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
        <div class="modal-dialog" role="dialog" aria-modal="true" aria-label="Settings and Custom Quotes">
          <div class="modal-header">
            <h2 class="modal-title">Settings &amp; Live Data Connectors</h2>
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

            <div>
              <label class="field-label" for="set-serpapi">
                Optional Live Shopping API Key (SerpAPI Google Shopping)
              </label>
              <input id="set-serpapi" class="input" type="password" placeholder="${
                s.has_serpapi_key
                  ? `Saved (${escapeHtml(s.serpapi_key_masked)}) — enter new key to replace`
                  : "Enter SerpAPI key to fetch live merchant listings"
              }" />
              <p class="small muted" style="margin:4px 0 0;">
                Stored locally in SQLite. Without a key, ShopEasy uses the built-in multi-dealer catalog, public URL metadata, and your custom dealer quotes.
              </p>
            </div>

            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
              ${
                s.has_serpapi_key
                  ? `<button id="btn-clear-serp" class="btn btn-danger-ghost" type="button">Remove SerpAPI Key</button>`
                  : `<span></span>`
              }
            </div>

            <div class="divider"></div>
            <h3 style="margin:0;font-size:14px;">Free AI Chatbot LLM (Optional)</h3>
            <p class="small muted" style="margin:0;">
              Works out-of-the-box with the Built-in Assistant, or connect a free-tier <strong>Google Gemini</strong> key, <strong>Groq</strong> key, or local <strong>Ollama</strong> model.
            </p>
            <div class="form-grid-3">
              <div>
                <label class="field-label" for="set-gemini-key">Gemini Free API Key</label>
                <input id="set-gemini-key" class="input" type="password" placeholder="${
                  s.has_gemini_key ? `Saved (${escapeHtml(s.gemini_key_masked)})` : "AIza..."
                }" />
              </div>
              <div>
                <label class="field-label" for="set-groq-key">Groq Free API Key</label>
                <input id="set-groq-key" class="input" type="password" placeholder="${
                  s.has_groq_key ? `Saved (${escapeHtml(s.groq_key_masked)})` : "gsk_..."
                }" />
              </div>
              <div>
                <label class="field-label" for="set-ollama-model">Local Ollama Model</label>
                <input id="set-ollama-model" class="input" type="text" value="${escapeHtml(
                  s.ollama_model || ""
                )}" placeholder="e.g. llama3.2 (optional)" />
              </div>
            </div>
            ${
              s.has_gemini_key || s.has_groq_key || s.ollama_model
                ? `<button id="btn-clear-llm" class="btn btn-danger-ghost" type="button" style="align-self:flex-start;">Clear LLM Keys</button>`
                : ""
            }

            <div class="divider"></div>
            <h3 style="margin:0;font-size:14px;">Google Sign-In (OAuth 2.0 Credentials)</h3>
            <p class="small muted" style="margin:0;">
              Callback URL: <code>${escapeHtml(window.location.origin)}/api/auth/google/callback</code>
            </p>
            <div class="form-grid-2">
              <div>
                <label class="field-label" for="set-google-client-id">Google Client ID</label>
                <input id="set-google-client-id" class="input" type="text" value="${escapeHtml(
                  s.google_client_id || ""
                )}" placeholder="xxxx.apps.googleusercontent.com" />
              </div>
              <div>
                <label class="field-label" for="set-google-client-secret">Google Client Secret</label>
                <input id="set-google-client-secret" class="input" type="password" placeholder="${
                  s.google_oauth_configured
                    ? `Saved (${escapeHtml(s.google_client_secret_masked)})`
                    : "GOCSPX-..."
                }" />
              </div>
            </div>

            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
              ${
                s.google_gis_configured
                  ? `<button id="btn-clear-google" class="btn btn-danger-ghost" type="button">Clear Google OAuth</button>`
                  : `<span></span>`
              }
              <button class="btn btn-primary" type="submit">Save Settings</button>
            </div>
          </form>

          <div class="divider"></div>
          <h3 style="margin:0 0 8px;font-size:14px;">Saved Custom Dealer Quotes (${offersRes.offers.length})</h3>
          <div style="display:flex;flex-direction:column;gap:6px;max-height:200px;overflow-y:auto;">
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
                : `<p class="small muted">No custom dealer quotes saved yet.</p>`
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

    const clearBtn = modalRoot.querySelector("#btn-clear-serp");
    if (clearBtn) {
      clearBtn.addEventListener("click", async () => {
        await apiFetch("/api/settings", {
          method: "POST",
          body: JSON.stringify({ clear_serpapi_key: true }),
        });
        showToast("API key removed.", "info");
        handlers.onSettingsUpdated();
        openSettingsModal(modalRoot, handlers);
      });
    }

    const clearLlmBtn = modalRoot.querySelector("#btn-clear-llm");
    if (clearLlmBtn) {
      clearLlmBtn.addEventListener("click", async () => {
        await apiFetch("/api/settings", {
          method: "POST",
          body: JSON.stringify({ clear_llm_keys: true }),
        });
        showToast("LLM keys cleared.", "info");
        handlers.onSettingsUpdated();
        openSettingsModal(modalRoot, handlers);
      });
    }

    const clearGoogleBtn = modalRoot.querySelector("#btn-clear-google");
    if (clearGoogleBtn) {
      clearGoogleBtn.addEventListener("click", async () => {
        await apiFetch("/api/settings", {
          method: "POST",
          body: JSON.stringify({ clear_google_oauth: true }),
        });
        showToast("Google OAuth credentials removed.", "info");
        handlers.onSettingsUpdated();
        openSettingsModal(modalRoot, handlers);
      });
    }

    modalRoot.querySelector("#settings-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const currency = modalRoot.querySelector("#set-currency").value;
      const serpapi_key = modalRoot.querySelector("#set-serpapi").value.trim();
      const google_client_id = modalRoot.querySelector("#set-google-client-id").value.trim();
      const google_client_secret = modalRoot.querySelector("#set-google-client-secret").value.trim();
      const gemini_api_key = modalRoot.querySelector("#set-gemini-key").value.trim();
      const groq_api_key = modalRoot.querySelector("#set-groq-key").value.trim();
      const ollama_model = modalRoot.querySelector("#set-ollama-model").value.trim();
      const payload = { currency, ollama_model };
      if (serpapi_key) payload.serpapi_key = serpapi_key;
      if (google_client_id) payload.google_client_id = google_client_id;
      if (google_client_secret) payload.google_client_secret = google_client_secret;
      if (gemini_api_key) payload.gemini_api_key = gemini_api_key;
      if (groq_api_key) payload.groq_api_key = groq_api_key;
      await apiFetch("/api/settings", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      showToast("Settings saved.", "success");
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
