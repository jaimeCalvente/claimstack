// The document view: each page with the quoted words highlighted, next to the facts read from it.

import { claimApi, get } from "./api.js";
import { claimHeader, docStatus, shortName } from "./claim.js";
import { docPath, h } from "./dom.js";
import { NEEDS, factRow } from "./facts.js";

function groupKey(field) {
  const parts = field.split(".");
  if (parts.length === 3) return `${parts[0]}.${parts[1]}`;
  if (parts[0] === "summary") return "summary";
  return "header";
}

function groupTitle(key, facts) {
  if (key === "header") return "Read from the document";
  if (key === "summary") return "Summary page";
  const [kind, n] = key.split(".");
  const description = facts.find((f) => f.field.endsWith(".description"));
  if (kind === "line") return `Line ${n}${description ? `, ${description.value}` : ""}`;
  if (kind === "finding") return `Finding ${n}`;
  if (kind === "payment") return `Payment ${n}`;
  return key;
}

function pageImage(claim, doc, number, boxes) {
  const file = encodeURIComponent(doc.file_name);
  const box = h("div", { class: "pagebox", id: `page-${number}` },
    h("img", { src: `${claimApi(claim, "files", file)}/pages/${number}.png?width=1100`,
      alt: `${shortName(doc)}, page ${number}` }),
    h("span", { class: "pn" }, `Page ${number}`));
  for (const b of boxes) {
    box.append(h("span", { class: `hl ${b.tone}`, "data-for": b.facts.join(" "),
      style: { left: `${b.x}%`, top: `${b.y}%`, width: `${b.w}%`, height: `${b.h}%` } }));
  }
  return box;
}

function withChecks(doc) {
  const checks = {};
  for (const f of doc.facts) checks[f.check] = (checks[f.check] || 0) + 1;
  return { ...doc, checks };
}

export async function renderDocument(view, claim, docId) {
  const [overview, doc, marks] = await Promise.all([get(claimApi(claim)),
    get(`${claimApi(claim, "documents")}/${encodeURIComponent(docId)}`),
    get(`${claimApi(claim, "highlights")}/${encodeURIComponent(docId)}`)]);
  document.title = `${shortName(doc)}, ${claim}`;
  const wanted = new URLSearchParams(window.location.search).get("fact");
  const reload = () => renderDocument(view, claim, docId);

  const tones = Object.fromEntries(doc.facts.map((f) => [f.id, NEEDS.has(f.check) ? "w" : ""]));
  // Many facts share one quote (every column of an estimate row), so draw each box once.
  const boxesByPage = {};
  const seen = new Map();
  for (const [factId, mark] of Object.entries(marks)) {
    for (const b of mark.boxes) {
      const key = `${mark.page}:${b.x}:${b.y}:${b.w}:${b.h}`;
      if (seen.has(key)) {
        const box = seen.get(key);
        box.facts.push(factId);
        if (tones[factId]) box.tone = tones[factId];
        continue;
      }
      const box = { ...b, facts: [factId], tone: tones[factId] || "" };
      seen.set(key, box);
      (boxesByPage[mark.page] ||= []).push(box);
    }
  }

  const pages = h("div", { class: "pages" });
  const scanned = doc.pages.some((p) => !p.has_text_layer) && doc.media_type === "application/pdf";
  if (scanned) {
    pages.append(h("p", { class: "note" }, "Scanned page: there is no text layer, so quotes cannot be checked or "
      + "highlighted here. Compare each value with the image before you confirm it."));
  }
  if (doc.media_type === "text/csv") {
    pages.append(h("div", { class: "pagebox" }, h("pre", { class: "hit" }, doc.pages[0].text)));
  } else {
    for (const page of doc.pages) pages.append(pageImage(claim, doc, page.number, boxesByPage[page.number] || []));
  }

  function select(fact) {
    view.querySelectorAll(".fact.on, .hl.on").forEach((el) => el.classList.remove("on"));
    view.querySelectorAll(`[data-fact="${CSS.escape(fact.id)}"]`).forEach((el) => el.classList.add("on"));
    const marked = view.querySelectorAll(`.hl[data-for~="${CSS.escape(fact.id)}"]`);
    marked.forEach((el) => el.classList.add("on"));
    const target = marked[0] || view.querySelector(`#page-${fact.page}`);
    if (target) target.scrollIntoView({ behavior: "smooth", block: "center" });
    const row = panel.querySelector(`.fact[data-fact="${CSS.escape(fact.id)}"]`);
    if (row && panel.scrollHeight > panel.clientHeight) {
      const details = row.closest("details");
      if (details) details.open = true;
      panel.scrollTop = row.offsetTop - panel.offsetTop - 80;
    }
  }

  const groups = new Map();
  const ordered = [...doc.facts.filter((f) => NEEDS.has(f.check)), ...doc.facts.filter((f) => !NEEDS.has(f.check))];
  for (const fact of ordered) {
    const key = groupKey(fact.field);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(fact);
  }
  const panel = h("section", { class: "card facts", "aria-labelledby": "facts-h" },
    h("div", { class: "ch" }, h("h2", { id: "facts-h" }, "Facts"), h("span", {}, docStatus(withChecks(doc))[1])));
  for (const [key, facts] of groups) {
    const rows = facts.map((f) => factRow(claim, f, { onSelect: select, onDone: reload }));
    const title = groupTitle(key, facts);
    if (key.startsWith("line.")) {
      const open = facts.some((f) => NEEDS.has(f.check) || f.id === wanted);
      panel.append(h("details", { class: "fgroup", open }, h("summary", {}, title), rows));
    } else {
      panel.append(h("div", { class: "fgroup" }, h("h3", {}, title), rows));
    }
  }
  if (!doc.facts.length) panel.append(h("p", { class: "empty" }, doc.note || "No facts were read from this file."));

  view.replaceChildren(...claimHeader(overview, "documents"),
    h("div", { class: "head" }, h("div", {}, h("h1", {}, shortName(doc)),
      h("p", { class: "meta" }, h("span", {}, doc.file_name),
        h("span", {}, doc.first_page === doc.last_page ? `Page ${doc.first_page}`
          : `Pages ${doc.first_page} to ${doc.last_page}`),
        h("span", {}, doc.kind.replaceAll("_", " "))))),
    h("div", { class: "docview" }, pages, panel));
  if (wanted) {
    const fact = doc.facts.find((f) => f.id === wanted);
    if (fact) setTimeout(() => select(fact), 300);
  }
}

export async function renderDocumentList(view, claim) {
  const [overview, documents] = await Promise.all([get(claimApi(claim)), get(claimApi(claim, "documents"))]);
  document.title = `Documents, ${claim}`;
  const rows = documents.map((doc) => {
    const [tone, status] = docStatus(doc);
    return h("a", { class: "row", href: docPath(claim, doc.id) },
      h("div", {}, h("b", {}, shortName(doc)), h("small", {}, doc.title)),
      h("small", { class: "hide-sm" }, `${doc.file_name}, pages ${doc.first_page} to ${doc.last_page}`),
      h("small", { class: "hide-sm" }, doc.kind.replaceAll("_", " ")),
      h("small", {}, h("i", { class: `dot ${tone}` }), " ", status));
  });
  view.replaceChildren(...claimHeader(overview, "documents"),
    h("section", { class: "card list", "aria-labelledby": "doclist-h" },
      h("div", { class: "ch" }, h("h2", { id: "doclist-h" }, "Documents"),
        h("span", {}, `${documents.length} documents from ${overview.counts.files} files`)),
      h("div", { class: "row headrow" }, h("span", {}, "Document"), h("span", {}, "File"), h("span", {}, "Kind"),
        h("span", {}, "Checks")), rows));
}
