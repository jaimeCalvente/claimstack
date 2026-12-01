// The claim assistant: questions answered from the claim file with page citations. It can save a draft
// for the review queue, never send one.

import { claimApi, get, post } from "./api.js";
import { claimPath, docPath, h, icon } from "./dom.js";

function sources(claim, part) {
  if (!part.sources.length) return null;
  return h("span", { class: "src" }, part.sources.map((s) => (s.document_id === "reconciliation"
    ? h("a", { href: `${claimPath(claim, "package")}#reconciliation` }, "reconciliation")
    : h("a", { href: docPath(claim, s.document_id) }, `${s.document_id.split("#")[0]} p.${s.page}`))));
}

function replyView(claim, reply) {
  const body = h("div", { class: "msg bot" });
  if (reply.error) body.append(h("p", { class: "err" }, reply.error));
  for (const part of reply.parts) body.append(h("p", {}, part.text, sources(claim, part)));
  if (!reply.parts.length && !reply.error) body.append(h("p", {}, "No answer that could be checked."));
  if (reply.removed.length) {
    body.append(h("p", { class: "removed" },
      `${reply.removed.length} sentence${reply.removed.length === 1 ? " was" : "s were"} left out: `
      + "a figure without a source, or a citation to a page that does not exist."));
  }
  const looked = [...new Set(reply.tools_used.map((t) => t.split("__").pop().replaceAll("_", " ")))];
  const meta = [];
  if (looked.length) meta.push(`Looked up: ${looked.join(", ")}.`);
  if (reply.drafts_saved) meta.push("Saved a draft to the review queue; nothing was sent.");
  if (meta.length) body.append(h("p", { class: "meta" }, meta.join(" ")));
  if (reply.drafts_saved) {
    body.append(h("p", { class: "meta" }, h("a", { href: claimPath(claim, "review") }, "Open the review queue")));
  }
  return body;
}

export async function renderChat(container, claim, { onClose } = {}) {
  const log = h("div", { class: "log", "aria-live": "polite" },
    h("div", { class: "msg bot" }, h("p", {},
      "Ask about this claim. Answers cite the page each fact comes from, and anything for the carrier is "
      + "saved for a reviewer, never sent.")));
  const input = h("textarea", { id: "ask-input", rows: 2, placeholder: "Ask about this claim",
    "aria-label": "Your question" });
  const button = h("button", { class: "btn primary", type: "submit" }, "Ask");
  const suggestions = h("div", { class: "suggest" });

  async function ask(question) {
    if (!question.trim()) return;
    log.append(h("div", { class: "msg me" }, question));
    input.value = "";
    button.disabled = true;
    const waiting = h("div", { class: "msg bot" }, h("p", { class: "meta" }, "Looking it up"));
    log.append(waiting);
    log.scrollTop = log.scrollHeight;
    try {
      const reply = await post(claimApi(claim, "assistant"), { question });
      waiting.replaceWith(replyView(claim, reply));
    } catch (error) {
      waiting.replaceWith(h("div", { class: "msg bot" }, h("p", { class: "err" }, error.message)));
    }
    button.disabled = false;
    log.scrollTop = log.scrollHeight;
  }

  const form = h("form", { class: "ask", onsubmit: (e) => { e.preventDefault(); ask(input.value); } },
    h("label", { class: "sr", for: "ask-input" }, "Your question"), input, button);
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); ask(input.value); }
  });
  const header = h("div", { class: "ch" }, h("h2", { id: "chat-h" }, "Claim assistant"),
    onClose ? h("button", { class: "btn quiet small", type: "button", onclick: onClose,
      "aria-label": "Close the assistant" }, icon("x")) : h("span", {}, "Read-only access to the claim file"));
  container.replaceChildren(h("section", { class: "chat", "aria-labelledby": "chat-h" },
    header, log, suggestions, form));
  try {
    const { questions, offline } = await get(claimApi(claim, "assistant", "suggestions"));
    if (questions.length) {
      suggestions.append(...questions.map((q) => h("button", { type: "button", onclick: () => ask(q) }, q)));
    }
    if (offline) input.placeholder = "Offline demo: pick a suggested question";
  } catch {
    // suggestions are optional
  }
  return input;
}

export async function openAssistant(claim) {
  const drawer = document.getElementById("drawer");
  const opener = document.activeElement;
  const close = () => {
    drawer.hidden = true;
    drawer.replaceChildren();
    document.removeEventListener("keydown", onKey);
    if (opener) opener.focus();
  };
  const onKey = (e) => { if (e.key === "Escape") close(); };
  drawer.hidden = false;
  drawer.setAttribute("role", "dialog");
  drawer.setAttribute("aria-modal", "true");
  drawer.setAttribute("aria-labelledby", "chat-h");
  document.addEventListener("keydown", onKey);
  const input = await renderChat(drawer, claim, { onClose: close });
  input.focus();
}
