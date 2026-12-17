import { apiFetch, escapeHtml } from "../utils.js";

const QUICK_PROMPTS = [
  "Which option is best overall?",
  "What is the cheapest deal?",
  "Does it deliver to my PIN?",
  "How are scores calculated?",
];

function _formatMessageHtml(text) {
  const safe = escapeHtml(text || "");
  return safe.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
}

export function renderChatWidget(container, state, handlers) {
  const { chat, settings } = state;

  const llmBadgeText = settings?.has_gemini_key
    ? "Gemini Free LLM"
    : settings?.has_groq_key
    ? "Groq Free LLM"
    : settings?.ollama_model
    ? `Ollama (${settings.ollama_model})`
    : chat.lastProviderLabel || "Built-in Assistant";

  if (!chat.open) {
    container.innerHTML = `
      <button id="btn-open-chat" class="chat-fab" type="button" aria-label="Open ShopEasy Assistant">
        <span>💬</span>
        <span>Ask ShopEasy AI</span>
      </button>
    `;
    container.querySelector("#btn-open-chat").addEventListener("click", handlers.onToggleChat);
    return;
  }

  container.innerHTML = `
    <div class="chat-window" role="dialog" aria-label="ShopEasy AI Assistant">
      <div class="chat-header">
        <div>
          <div style="font-weight:700;font-size:14px;">ShopEasy AI</div>
          <div class="small muted">${escapeHtml(llmBadgeText)}</div>
        </div>
        <div style="display:flex;align-items:center;gap:4px;">
          <button id="btn-chat-setup-llm" class="btn btn-ghost btn-sm" type="button" title="Configure Free Gemini, Groq, or Ollama LLM">
            Free LLM ⚙
          </button>
          <button id="btn-close-chat" class="btn btn-ghost btn-sm" type="button" aria-label="Close chat">✕</button>
        </div>
      </div>

      <div class="chat-messages" id="chat-messages-scroll">
        ${chat.messages
          .map(
            (msg) => `
          <div class="chat-bubble ${msg.role === "user" ? "user" : "assistant"}">
            ${_formatMessageHtml(msg.content)}
          </div>
        `
          )
          .join("")}
        ${chat.loading ? `<div class="chat-bubble assistant muted">Thinking...</div>` : ""}
      </div>

      <div class="chat-quick-row">
        ${QUICK_PROMPTS.map(
          (q) =>
            `<button class="chip-btn chat-quick-btn" type="button" data-q="${escapeHtml(
              q
            )}">${escapeHtml(q)}</button>`
        ).join("")}
      </div>

      <form id="chat-form" class="chat-input-form" autocomplete="off">
        <input id="chat-input" class="input" style="padding:8px 10px;font-size:13px;" type="text" placeholder="Ask about prices, sellers, or delivery..." ${
          chat.loading ? "disabled" : ""
        } />
        <button class="btn btn-primary btn-sm" type="submit" ${chat.loading ? "disabled" : ""}>Send</button>
      </form>
    </div>
  `;

  const scrollBox = container.querySelector("#chat-messages-scroll");
  scrollBox.scrollTop = scrollBox.scrollHeight;

  container.querySelector("#btn-close-chat").addEventListener("click", handlers.onToggleChat);
  container.querySelector("#btn-chat-setup-llm").addEventListener("click", handlers.onOpenLlmSettings);

  container.querySelectorAll(".chat-quick-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      _sendPrompt(btn.dataset.q, state, handlers);
    });
  });

  container.querySelector("#chat-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const input = container.querySelector("#chat-input");
    const text = input.value.trim();
    if (!text || chat.loading) return;
    _sendPrompt(text, state, handlers);
  });
}

async function _sendPrompt(text, state, handlers) {
  const historySnapshot = state.chat.messages.slice(-6).map((m) => ({
    role: m.role,
    content: m.content,
  }));

  handlers.onAppendMessage({ role: "user", content: text });
  handlers.onSetLoading(true);

  try {
    const res = await apiFetch("/api/chat", {
      method: "POST",
      body: JSON.stringify({
        message: text,
        comparison_id: state.comparison?.comparison_id || null,
        history: historySnapshot,
      }),
    });
    handlers.onReceiveReply(res.reply, res.provider_label);
  } catch (err) {
    handlers.onReceiveReply(`Could not get response: ${err.message}`, "Built-in Assistant");
  } finally {
    handlers.onSetLoading(false);
  }
}
