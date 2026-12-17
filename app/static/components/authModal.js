import { apiFetch, escapeHtml, showToast } from "../utils.js";

const GOOGLE_ICON_SVG = `
<svg width="16" height="16" viewBox="0 0 48 48" aria-hidden="true">
  <path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z"/>
  <path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z"/>
  <path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z"/>
  <path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z"/>
</svg>`;

export function renderAuthHeader(container, state, handlers) {
  const { auth } = state;
  const user = auth?.user;

  if (user && user.is_authenticated) {
    const initials = (user.name || user.email || "U").charAt(0).toUpperCase();
    const guestTotal = auth.guest_item_counts?.total || 0;
    container.innerHTML = `
      ${
        guestTotal > 0
          ? `<button id="btn-import-guest" class="btn btn-secondary btn-sm" type="button" title="Move local guest lists and custom quotes into your Google account">
              Import Guest Data (${guestTotal})
            </button>`
          : ""
      }
      <div class="auth-user-pill" title="Signed in as ${escapeHtml(user.email)} — data saved per Google account">
        ${
          user.picture_url
            ? `<img class="auth-avatar" src="${escapeHtml(user.picture_url)}" alt="" />`
            : `<span class="auth-avatar">${escapeHtml(initials)}</span>`
        }
        <span><strong>${escapeHtml(user.name)}</strong></span>
        <span class="pill pill-success">Synced</span>
      </div>
      <button id="btn-logout" class="btn btn-ghost btn-sm" type="button">Sign out</button>
    `;

    container.querySelector("#btn-logout").addEventListener("click", handlers.onLogout);
    const importBtn = container.querySelector("#btn-import-guest");
    if (importBtn) {
      importBtn.addEventListener("click", handlers.onImportGuest);
    }
    return;
  }

  container.innerHTML = `
    <span class="pill pill-neutral" title="Data stored under local Guest profile">Guest Mode</span>
    <button id="btn-google-signin" class="google-btn" type="button">
      ${GOOGLE_ICON_SVG}
      <span>Sign in with Google</span>
    </button>
  `;

  container.querySelector("#btn-google-signin").addEventListener("click", () => {
    if (auth?.google_oauth_configured) {
      window.location.href = "/api/auth/google/login";
      return;
    }
    openGoogleAuthModal(document.getElementById("modal-root"), state, handlers);
  });
}

export function openGoogleAuthModal(modalRoot, state, handlers) {
  const { auth } = state;

  modalRoot.innerHTML = `
    <div class="modal-backdrop" id="google-auth-backdrop">
      <div class="modal-dialog" role="dialog" aria-modal="true" aria-label="Sign in with Google">
        <div class="modal-header">
          <div style="display:flex;align-items:center;gap:10px;">
            ${GOOGLE_ICON_SVG}
            <div>
              <h2 class="modal-title">Sign in with Google</h2>
              <p class="small muted" style="margin:2px 0 0;">
                Sync your saved shopping lists, PIN code, and custom quotes to your Google account.
              </p>
            </div>
          </div>
          <button id="btn-close-auth-modal" class="btn btn-ghost btn-sm" type="button">Close ✕</button>
        </div>

        ${
          auth?.google_gis_configured
            ? `
          <div class="alert alert-info">
            Click below to sign in securely with your Google Account:
          </div>
          <div id="gis-button-container" style="margin:12px 0;"></div>
        `
            : `
          <div class="alert alert-info">
            <strong>Google Sign-In is currently unavailable on this site.</strong>
            Your saved lists, PIN code, and custom quotes are automatically stored in this browser without needing an account.
          </div>
        `
        }

        <div style="display:flex;justify-content:flex-end;margin-top:12px;">
          <button id="btn-cancel-auth" class="btn btn-secondary" type="button">Continue as Guest</button>
        </div>
      </div>
    </div>
  `;

  const close = () => {
    modalRoot.innerHTML = "";
  };
  modalRoot.querySelector("#btn-close-auth-modal").addEventListener("click", close);
  modalRoot.querySelector("#btn-cancel-auth").addEventListener("click", close);
  modalRoot.querySelector("#google-auth-backdrop").addEventListener("click", (e) => {
    if (e.target.id === "google-auth-backdrop") close();
  });

  if (auth?.google_gis_configured && auth.google_client_id) {
    _mountGoogleIdentityButton(
      modalRoot.querySelector("#gis-button-container"),
      auth.google_client_id,
      async (credential) => {
        try {
          await apiFetch("/api/auth/google/id-token", {
            method: "POST",
            body: JSON.stringify({ credential }),
          });
          close();
          showToast("Signed in with Google!", "success");
          handlers.onAuthChanged();
        } catch (err) {
          showToast(err.message, "danger");
        }
      }
    );
  }
}

function _mountGoogleIdentityButton(target, clientId, onCredential) {
  if (!target) return;
  const initGis = () => {
    if (!window.google || !window.google.accounts || !window.google.accounts.id) return;
    window.google.accounts.id.initialize({
      client_id: clientId,
      callback: (resp) => {
        if (resp && resp.credential) onCredential(resp.credential);
      },
    });
    window.google.accounts.id.renderButton(target, {
      theme: "outline",
      size: "large",
      width: 280,
    });
  };

  if (window.google?.accounts?.id) {
    initGis();
    return;
  }
  if (!document.getElementById("gis-client-script")) {
    const script = document.createElement("script");
    script.id = "gis-client-script";
    script.src = "https://accounts.google.com/gsi/client";
    script.async = true;
    script.defer = true;
    script.onload = initGis;
    script.onerror = () => {
      target.innerHTML = `<p class="small muted">Could not load Google Sign-In (offline or blocked). You can continue browsing as Guest.</p>`;
    };
    document.head.appendChild(script);
  }
}
