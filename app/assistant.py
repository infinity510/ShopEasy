"""Grounded ShopEasy AI Shopping Assistant with Free LLM integration (Gemini, Groq, Ollama, Built-in)."""

from __future__ import annotations

import re
from typing import Any, Optional

import httpx

from app.config import CURRENCY_SYMBOL
from app.db import Database
from app.models import ChatMessage, ComparisonResponse

_GEMINI_INTERACTIONS_URL = "https://generativelanguage.googleapis.com/v1/interactions"
_GEMINI_DEFAULT_MODEL = "gemini-3.5-flash-lite"
_GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
_GROQ_DEFAULT_MODEL = "llama-3.3-70b-versatile"
_OPENROUTER_CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"
_OPENROUTER_DEFAULT_MODEL = "openrouter/free"


def _build_context_summary(comparison: Optional[ComparisonResponse]) -> str:
    """Summarize the user's active comparison succinctly to ground LLM answers."""
    if comparison is None:
        return (
            "No comparison has been run yet. "
            "ShopEasy compares products across 21 Indian sites (Flipkart, Amazon.in, Milkbasket, DMart Ready, Country Delight, Zepto, Blinkit, "
            "Swiggy Instamart, BigBasket, Croma, Reliance Digital, Vijay Sales, Tata CLiQ, JioMart, "
            "Meesho, Snapdeal, Myntra, Ajio, Nykaa, Purplle, FirstCry) by effective landed cost, Bayesian reviews, "
            "seller trust, and PIN-code deliverability."
        )

    lines = [
        f"Delivery location: {comparison.resolved_location_label or 'All India'}",
        f"Scoring weights: {round(comparison.weights.cost_weight * 100)}% Cost / {round(comparison.weights.review_weight * 100)}% Review & Trust",
        f"Selected websites: {', '.join(comparison.selected_sites)}",
    ]

    for prod in comparison.products[:4]:
        lines.append(f"\nProduct query: {prod.query.name} (qty {prod.query.quantity})")
        if prod.best_overall:
            b = prod.best_overall
            eta = "Same-day (15-30m)" if b.location_adjusted_delivery_days == 0 else f"{b.location_adjusted_delivery_days}d"
            lines.append(
                f"  Best Overall: {b.offer.site_name} / {b.offer.dealer_name} | "
                f"Landed Cost: ₹{b.effective_unit_cost:,.0f} (MRP ₹{b.offer.mrp:,.0f}) | "
                f"Product {b.offer.product_rating}★ ({b.offer.product_review_count:,} reviews) | "
                f"Seller {b.offer.dealer_rating}★ | Delivery: {eta} | Score: {b.total_score}/100"
            )
        if prod.lowest_cost and (not prod.best_overall or prod.lowest_cost.offer.id != prod.best_overall.offer.id):
            c = prod.lowest_cost
            lines.append(
                f"  Cheapest: {c.offer.site_name} / {c.offer.dealer_name} at ₹{c.effective_unit_cost:,.0f} "
                f"({c.offer.product_rating}★, seller {c.offer.dealer_rating}★)"
            )
        if prod.highest_trusted and (
            not prod.best_overall or prod.highest_trusted.offer.id != prod.best_overall.offer.id
        ):
            t = prod.highest_trusted
            lines.append(
                f"  Highest Trust: {t.offer.site_name} / {t.offer.dealer_name} at ₹{t.effective_unit_cost:,.0f} "
                f"({t.offer.product_rating}★, seller {t.offer.dealer_rating}★)"
            )

        eligible = [o for o in prod.offers if not o.filtered_out][:6]
        for o in eligible:
            eta = "Same-day" if o.location_adjusted_delivery_days == 0 else f"{o.location_adjusted_delivery_days}d"
            lines.append(
                f"  - #{o.rank} {o.offer.site_name} | {o.offer.dealer_name} ({o.offer.fulfillment_badge}) | "
                f"₹{o.effective_unit_cost:,.0f} | {o.offer.product_rating}★ ({o.offer.product_review_count}) | "
                f"Seller {o.offer.dealer_rating}★ | {eta} | {o.offer.return_days}d return | Score {o.total_score}"
            )

        undeliv = [o for o in prod.offers if not o.is_deliverable]
        if undeliv:
            sites_blocked = sorted({o.offer.site_name for o in undeliv})
            lines.append(f"  Non-deliverable to this PIN: {', '.join(sites_blocked)}")

    if comparison.basket_strategies and len(comparison.products) > 1:
        top_strat = comparison.basket_strategies[0]
        lines.append(
            f"\nRecommended Basket Plan: {top_strat.strategy_name} = ₹{top_strat.total_cost:,.0f} "
            f"(saves ₹{top_strat.total_savings_vs_mrp:,.0f} vs MRP)"
        )

    return "\n".join(lines)


def _system_prompt(context_summary: str) -> str:
    return (
        "You are ShopEasy AI, a concise, helpful Indian shopping assistant. "
        "Answer the user's question clearly in 2–5 short sentences or bullet points using ONLY the comparison data below when referencing prices, dealers, ratings, or delivery. "
        "Never invent fake prices or unverified listings. If something isn't in the comparison context, state that clearly and suggest how they can refine their search.\n\n"
        f"CURRENT COMPARISON CONTEXT:\n{context_summary}"
    )


async def _ask_gemini_free(
    api_key: str,
    user_message: str,
    history: list[ChatMessage],
    system_prompt: str,
    http_client: Optional[httpx.AsyncClient],
) -> str:
    transcript = "\n".join(
        f"{'User' if m.role == 'user' else 'Assistant'}: {m.content}" for m in history[-6:]
    )
    prompt_text = f"{transcript}\nUser: {user_message}".strip() if transcript else user_message
    payload = {
        "model": _GEMINI_DEFAULT_MODEL,
        "input": prompt_text,
        "system_instruction": system_prompt,
        "store": False,
    }
    owns_client = http_client is None
    client = http_client or httpx.AsyncClient(timeout=15.0)
    try:
        resp = await client.post(
            _GEMINI_INTERACTIONS_URL,
            headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
            json=payload,
        )
        resp.raise_for_status()
        data = resp.json()
        steps = data.get("steps", [])
        for step in reversed(steps):
            if step.get("type") == "model_output":
                texts = [
                    c.get("text", "")
                    for c in step.get("content", [])
                    if isinstance(c, dict) and c.get("type") == "text"
                ]
                combined = "\n".join(t for t in texts if t).strip()
                if combined:
                    return combined
        outputs = data.get("outputs", [])
        for out in outputs:
            if isinstance(out, dict) and out.get("text"):
                return str(out["text"]).strip()
        raise ValueError("Empty response from Gemini Interactions API")
    finally:
        if owns_client:
            await client.aclose()


async def _ask_openai_compatible(
    url: str,
    api_key: str,
    model: str,
    user_message: str,
    history: list[ChatMessage],
    system_prompt: str,
    http_client: Optional[httpx.AsyncClient],
    extra_headers: Optional[dict[str, str]] = None,
) -> str:
    messages = [{"role": "system", "content": system_prompt}]
    for m in history[-6:]:
        messages.append({"role": m.role, "content": m.content})
    messages.append({"role": "user", "content": user_message})

    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    if extra_headers:
        headers.update(extra_headers)

    owns_client = http_client is None
    client = http_client or httpx.AsyncClient(timeout=15.0)
    try:
        resp = await client.post(
            url,
            headers=headers,
            json={"model": model, "messages": messages, "temperature": 0.2},
        )
        resp.raise_for_status()
        data = resp.json()
        choices = data.get("choices", [])
        if choices and choices[0].get("message", {}).get("content"):
            return str(choices[0]["message"]["content"]).strip()
        raise ValueError(f"Empty response from {url}")
    finally:
        if owns_client:
            await client.aclose()


async def _ask_ollama_local(
    ollama_url: str,
    model_name: str,
    user_message: str,
    history: list[ChatMessage],
    system_prompt: str,
    http_client: Optional[httpx.AsyncClient],
) -> tuple[str, str]:
    base = ollama_url.rstrip("/")
    owns_client = http_client is None
    client = http_client or httpx.AsyncClient(timeout=8.0)
    try:
        chosen_model = model_name
        if not chosen_model:
            tags_resp = await client.get(f"{base}/api/tags")
            tags_resp.raise_for_status()
            models = tags_resp.json().get("models", [])
            if not models:
                raise ValueError("No local Ollama models found")
            chosen_model = str(models[0].get("name", "")).strip()

        messages = [{"role": "system", "content": system_prompt}]
        for m in history[-6:]:
            messages.append({"role": m.role, "content": m.content})
        messages.append({"role": "user", "content": user_message})

        chat_resp = await client.post(
            f"{base}/api/chat",
            json={"model": chosen_model, "messages": messages, "stream": False},
        )
        chat_resp.raise_for_status()
        content = chat_resp.json().get("message", {}).get("content", "").strip()
        if not content:
            raise ValueError("Empty Ollama response")
        return content, chosen_model
    finally:
        if owns_client:
            await client.aclose()


def _built_in_answer(question: str, comparison: Optional[ComparisonResponse]) -> str:
    """Fast, accurate rule-grounded assistant when no external LLM key or Ollama is running."""
    q = question.lower().strip()

    if any(w in q for w in ("hello", "hi ", "hey", "how are you", "help", "what can you do")):
        return (
            "Hi! I'm your **ShopEasy Shopping Assistant**. You can ask me:\n"
            "• Which store or dealer is best overall, cheapest, or highest rated\n"
            "• Why a particular dealer won or how scores are calculated\n"
            "• Whether items deliver to your PIN code (and how fast)\n"
            "• To compare two websites like Amazon vs Flipkart or Zepto vs Blinkit"
        )

    if any(w in q for w in ("how", "score", "bayesian", "calculate", "rank", "formula")):
        return (
            "**How ShopEasy ranks dealers:**\n"
            "1. **Effective Landed Cost** = Listed price + Shipping + any remote surcharge − Bank/card discount.\n"
            "2. **Bayesian Review Score** smooths ratings by review volume so a 5.0★ seller with 2 reviews doesn't beat a 4.6★ seller with 10,000+ reviews.\n"
            "3. **Dealer Trust & Policy** factors in seller rating, Official/Prime/Flipkart Assured badge, return days, warranty, and delivery ETA."
        )

    if any(w in q for w in ("site", "store", "zepto", "blinkit", "flipkart", "amazon")) and comparison is None:
        return (
            "ShopEasy compares **21 Indian sites** out of the box—**Flipkart, Amazon.in, Zepto, Blinkit, Swiggy Instamart, BigBasket, "
            "Milkbasket, DMart Ready, Country Delight, Croma, Reliance Digital, Vijay Sales, Tata CLiQ, JioMart, Meesho, Snapdeal, "
            "Myntra, Ajio, Nykaa, Purplle, and FirstCry**—plus custom stores you add."
        )

    if comparison is None or not comparison.products:
        return (
            "Search for a product first so I can compare live prices, seller ratings, "
            "reviews, and delivery times for your PIN code!"
        )

    # Check if user mentions a specific product among multi-product comparison
    prod = comparison.products[0]
    for p in comparison.products:
        if any(tok in q for tok in re.findall(r"[a-z0-9]+", p.query.name.lower()) if len(tok) >= 3):
            prod = p
            break

    best = prod.best_overall
    cheap = prod.lowest_cost
    trust = prod.highest_trusted
    loc = comparison.resolved_location_label or "your location"

    if any(w in q for w in ("deliver", "pincode", "pin", "location", "fast", "eta", "when", "time", "shipping")):
        deliv = [o for o in prod.offers if not o.filtered_out and o.is_deliverable]
        undeliv = [o for o in prod.offers if not o.is_deliverable]
        if not deliv:
            return f"None of the currently selected stores deliver **{prod.query.name}** to **{loc}**."
        fastest = min(deliv, key=lambda o: o.location_adjusted_delivery_days)
        eta_str = (
            "Same-day (15–30 min)"
            if fastest.location_adjusted_delivery_days == 0
            else f"{fastest.location_adjusted_delivery_days} day(s)"
        )
        msg = (
            f"For **{loc}**, **{len(deliv)}** dealer option(s) can deliver **{prod.query.name}**. "
            f"Fastest is **{fastest.offer.site_name} ({fastest.offer.dealer_name})** in **{eta_str}** at "
            f"**{CURRENCY_SYMBOL}{fastest.effective_unit_cost:,.0f}**."
        )
        if undeliv:
            blocked_sites = ", ".join(sorted({o.offer.site_name for o in undeliv}))
            msg += f" Not deliverable from: {blocked_sites}."
        return msg

    if any(w in q for w in ("cheap", "lowest", "price", "cost", "save", "discount", "budget")):
        if not cheap:
            return f"No eligible offers are available for **{prod.query.name}** under your current filters."
        c = cheap.offer
        msg = (
            f"The lowest landed cost for **{prod.query.name}** is **{CURRENCY_SYMBOL}{cheap.effective_unit_cost:,.0f}** "
            f"from **{c.site_name} ({c.dealer_name})** ({c.product_rating}★ · {c.product_review_count:,} reviews)."
        )
        if best and best.offer.id != c.id:
            diff = best.effective_unit_cost - cheap.effective_unit_cost
            msg += (
                f" However, our #1 Balanced pick is **{best.offer.site_name} ({best.offer.dealer_name})** at "
                f"**{CURRENCY_SYMBOL}{best.effective_unit_cost:,.0f}** (+{CURRENCY_SYMBOL}{diff:,.0f}) for stronger seller trust & reviews."
            )
        return msg

    if any(w in q for w in ("review", "rating", "trust", "safe", "authentic", "genuine", "warranty")):
        if not trust:
            return f"No eligible offers are available for **{prod.query.name}** under your current filters."
        t = trust.offer
        return (
            f"Highest rated & most trusted option for **{prod.query.name}** is **{t.site_name} · {t.dealer_name}** "
            f"({t.fulfillment_badge}) at **{CURRENCY_SYMBOL}{trust.effective_unit_cost:,.0f}** — "
            f"Product **{t.product_rating}★** ({t.product_review_count:,} reviews), Seller **{t.dealer_rating}★**, "
            f"**{t.return_days}-day return**, and **{t.warranty_months}m warranty**."
        )

    # Compare mentioned websites (e.g. "flipkart vs amazon")
    mentioned_sites = [s for s in prod.site_summaries if s.site_name.lower() in q or s.site_id.replace("_", " ") in q]
    if len(mentioned_sites) >= 2:
        parts = []
        for s in mentioned_sites[:3]:
            if s.min_effective_cost is not None:
                eta = "Same-day" if s.fastest_delivery_days == 0 else f"{s.fastest_delivery_days}d"
                parts.append(
                    f"• **{s.site_name}**: from **{CURRENCY_SYMBOL}{s.min_effective_cost:,.0f}** via {s.best_dealer_name} "
                    f"(Score {s.best_total_score}/100, {s.avg_dealer_rating}★ sellers, {eta})"
                )
            else:
                parts.append(f"• **{s.site_name}**: No deliverable/eligible listings")
        return f"Comparison for **{prod.query.name}** at {loc}:\n" + "\n".join(parts)

    if best:
        eta = (
            "Same-day (15–30 min)"
            if best.location_adjusted_delivery_days == 0
            else f"{best.location_adjusted_delivery_days}-day delivery"
        )
        return (
            f"Top recommendation for **{prod.query.name}** at **{loc}**:\n"
            f"🏆 **{best.offer.site_name} · {best.offer.dealer_name}** ({best.offer.fulfillment_badge}) — "
            f"**{CURRENCY_SYMBOL}{best.effective_unit_cost:,.0f}** (saves {CURRENCY_SYMBOL}{best.savings_vs_mrp:,.0f} off MRP), "
            f"**{best.offer.product_rating}★** ({best.offer.product_review_count:,} reviews), Seller **{best.offer.dealer_rating}★**, **{eta}**."
        )

    return f"No eligible offers matched **{prod.query.name}** at **{loc}**. Try widening your filters or adding more websites."


async def run_free_llm_completion(
    db: Database,
    user_prompt: str,
    system_prompt: str,
    history: list[ChatMessage] | tuple[ChatMessage, ...] = (),
    http_client: Optional[httpx.AsyncClient] = None,
) -> Optional[dict[str, str]]:
    """Call configured free LLM (Gemini Free -> Groq Free -> Local Ollama); returns None if all unavailable."""
    llm_cfg = db.get_llm_config()
    hist_list = list(history)

    if llm_cfg["gemini_api_key"]:
        try:
            reply = await _ask_gemini_free(
                llm_cfg["gemini_api_key"], user_prompt, hist_list, system_prompt, http_client
            )
            return {
                "reply": reply,
                "provider": "gemini_free",
                "provider_label": f"Gemini Free ({_GEMINI_DEFAULT_MODEL})",
            }
        except Exception:
            pass

    if llm_cfg["groq_api_key"]:
        try:
            reply = await _ask_openai_compatible(
                _GROQ_CHAT_URL,
                llm_cfg["groq_api_key"],
                _GROQ_DEFAULT_MODEL,
                user_prompt,
                hist_list,
                system_prompt,
                http_client,
            )
            return {
                "reply": reply,
                "provider": "groq_free",
                "provider_label": f"Groq Free ({_GROQ_DEFAULT_MODEL})",
            }
        except Exception:
            pass

    if llm_cfg.get("openrouter_api_key"):
        try:
            reply = await _ask_openai_compatible(
                _OPENROUTER_CHAT_URL,
                llm_cfg["openrouter_api_key"],
                _OPENROUTER_DEFAULT_MODEL,
                user_prompt,
                hist_list,
                system_prompt,
                http_client,
                extra_headers={"HTTP-Referer": "https://shopeasy.local", "X-Title": "ShopEasy"},
            )
            return {
                "reply": reply,
                "provider": "openrouter_free",
                "provider_label": f"OpenRouter Free ({_OPENROUTER_DEFAULT_MODEL})",
            }
        except Exception:
            pass

    try:
        reply, used_model = await _ask_ollama_local(
            llm_cfg["ollama_url"],
            llm_cfg["ollama_model"],
            user_prompt,
            hist_list,
            system_prompt,
            http_client,
        )
        return {
            "reply": reply,
            "provider": "ollama_local",
            "provider_label": f"Ollama Local ({used_model})",
        }
    except Exception:
        return None


async def answer_chat_query(
    db: Database,
    message: str,
    comparison: Optional[ComparisonResponse],
    history: list[ChatMessage],
    http_client: Optional[httpx.AsyncClient] = None,
) -> dict[str, Any]:
    """Route chat question to configured free LLM (Gemini Free -> Groq Free -> Local Ollama) or built-in assistant."""
    context_summary = _build_context_summary(comparison)
    sys_prompt = _system_prompt(context_summary)
    llm_res = await run_free_llm_completion(db, message, sys_prompt, history, http_client=http_client)
    if llm_res:
        return llm_res

    return {
        "reply": _built_in_answer(message, comparison),
        "provider": "builtin",
        "provider_label": "ShopEasy Built-in Assistant",
    }
