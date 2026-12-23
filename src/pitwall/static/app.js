// PitWall front end: POST /ask and render the answer. Every value from the API is inserted
// with textContent, never as HTML.
"use strict";

const form = document.getElementById("ask-form");
const input = document.getElementById("question");
const button = document.getElementById("ask-button");
const result = document.getElementById("result");
const template = document.getElementById("citation-template");

const REFUSAL_TEXT = {
  no_relevant_text: "Nothing in the regulations matched this question closely enough to answer it.",
  not_supported: "The passages found don't answer this, so PitWall won't guess.",
  unverified_citations:
    "The quotes behind this answer couldn't be verified against the regulation text, so it was withheld.",
  deleted_rule: "This was a rule, but the FIA has deleted it.",
};
const DOCUMENT_NAME = {
  general: "General Provisions",
  sporting: "Sporting Regulations",
  technical: "Technical Regulations",
  financial: "Financial Regulations for teams",
  "pu-financial": "Financial Regulations for engine makers",
  operational: "Operational Regulations",
};
const SLOW_AFTER_MS = 6000;

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function show(...nodes) {
  result.replaceChildren(...nodes);
}

function showLoading() {
  const card = el("div", "card");
  const row = el("div", "loading");
  const lights = el("span", "lights");
  lights.setAttribute("aria-hidden", "true");
  for (let i = 0; i < 5; i += 1) lights.append(el("span"));
  row.append(lights, el("span", "", "Searching the regulations…"));
  card.append(row);
  show(card);
  return setTimeout(() => {
    card.append(
      el(
        "p",
        "slow-note",
        "Still working. The free server sleeps when nobody has used it for a while, so the first question can take up to a minute.",
      ),
    );
  }, SLOW_AFTER_MS);
}

function showError(message) {
  const card = el("div", "card error");
  card.setAttribute("role", "alert");
  card.append(el("p", "", message));
  show(card);
}

function citationNode(citation) {
  const node = template.content.firstElementChild.cloneNode(true);
  node.querySelector(".article").textContent = `Art. ${citation.article_id}`;
  node.querySelector(".citation-title").textContent = citation.title || "";
  if (citation.applies_from) {
    const future = node.querySelector(".future");
    future.hidden = false;
    future.textContent = `Approved change from ${citation.applies_from}, not yet in force`;
  }
  node.querySelector(".quote").textContent = `“${citation.quote}”`;
  const doc = DOCUMENT_NAME[citation.document] || citation.document_title;
  node.querySelector(".source").textContent = `${doc}, page ${citation.page}`;
  return node;
}

function metaText(data) {
  const parts = [`Retrieval: ${data.retrieval_setup}`];
  if (data.cached) {
    parts.push("served from cache");
  } else if (data.latency_ms != null) {
    parts.push(`${(data.latency_ms / 1000).toFixed(1)} s`);
  }
  const usage = data.usage;
  if (usage) {
    parts.push(`${usage.model}`);
    parts.push(`${usage.input_tokens.toLocaleString()} tokens in, ${usage.output_tokens.toLocaleString()} out`);
    if (usage.cost_usd != null) {
      parts.push(`≈ $${usage.cost_usd.toFixed(4)} at paid rates (free tier: $0)`);
    }
  } else if (data.refused) {
    parts.push("no LLM call needed");
  }
  return parts.join(" · ");
}

function showAnswer(data) {
  const card = el("article", "card");
  const status = data.refused
    ? el("span", "status status-refused", "Not answered")
    : el("span", "status status-ok", "Answered from the regulations");
  card.append(status, el("p", "asked", data.question), el("p", "answer", data.answer));
  if (data.refused && REFUSAL_TEXT[data.refusal_reason]) {
    card.append(el("p", "reason", REFUSAL_TEXT[data.refusal_reason]));
  }
  if (data.citations.length) {
    const title = el("h2", "label citations-title", data.citations.length === 1 ? "Source" : "Sources");
    const list = el("ul", "citations");
    data.citations.forEach((c) => list.append(citationNode(c)));
    card.append(title, list);
  }
  card.append(el("p", "meta", metaText(data)));
  show(card);
}

async function ask(question) {
  button.disabled = true;
  result.setAttribute("aria-busy", "true");
  const slowTimer = showLoading();
  try {
    const response = await fetch("/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    });
    const data = await response.json().catch(() => ({}));
    if (response.ok) {
      showAnswer(data);
    } else if (response.status === 422) {
      showError("Please ask a question of at least 3 characters (and under 1,000).");
    } else if (typeof data.detail === "string" && response.status !== 502) {
      showError(data.detail);
    } else {
      showError("Something went wrong generating the answer. Please try again in a moment.");
    }
  } catch {
    showError("Couldn't reach the server. Check your connection and try again.");
  } finally {
    clearTimeout(slowTimer);
    button.disabled = false;
    result.setAttribute("aria-busy", "false");
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const question = input.value.trim();
  if (question.length < 3) {
    input.focus();
    return;
  }
  ask(question);
});

input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    form.requestSubmit();
  }
});

document.getElementById("examples").addEventListener("click", (event) => {
  const chip = event.target.closest(".chip");
  if (!chip) return;
  input.value = chip.firstChild.textContent.trim();
  form.requestSubmit();
});
