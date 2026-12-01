// The claims list, the search page and the assistant page.

import { claimApi, get, post } from "./api.js";
import { claimHeader, statusChip } from "./claim.js";
import { claimPath, docPath, h, longDate, money } from "./dom.js";
import { renderChat } from "./assistant.js";

export async function renderClaims(view) {
  const claims = await get("/api/claims");
  document.title = "Claims";
  const rows = claims.map((c) => h("a", { class: "row", href: claimPath(c.claim_number) },
    h("div", {}, h("b", {}, c.insured || c.claim_number),
      h("small", {}, `${c.claim_number}, ${c.property_address || "address not read yet"}`)),
    h("small", { class: "hide-sm" }, c.date_of_loss ? longDate(c.date_of_loss) : ""),
    h("span", {}, statusChip(c.status)),
    h("span", { class: "owe num" }, c.still_owed === null ? "Not known" : money(c.still_owed))));
  view.replaceChildren(
    h("div", { class: "head" }, h("div", {}, h("h1", {}, "Claims"),
      h("p", { class: "meta" }, h("span", {}, `${claims.length} open claims`)))),
    h("section", { class: "card list", "aria-labelledby": "claims-h" },
      h("div", { class: "ch" }, h("h2", { id: "claims-h" }, "Open claims"), h("span", {}, "Still owed is worked out in code")),
      h("div", { class: "row headrow" }, h("span", {}, "Insured"), h("span", {}, "Date of loss"), h("span", {}, "Status"),
        h("span", { class: "owe" }, "Still owed")),
      rows.length ? rows : h("p", { class: "empty" }, "No claims yet.")));
}

export async function renderSearch(view, claim) {
  const overview = await get(claimApi(claim));
  document.title = `Search, ${claim}`;
  const input = h("input", { type: "search", id: "q", placeholder: "Search the claim file and reference material",
    "aria-label": "Search words" });
  const results = h("div", { "aria-live": "polite" });
  const form = h("form", { class: "searchbar", role: "search", onsubmit: async (e) => {
    e.preventDefault();
    if (input.value.trim().length < 2) return;
    const hits = await post(claimApi(claim, "search"), { query: input.value });
    results.replaceChildren(...(hits.length ? hits.map((hit) => h("article", { class: "hit" },
      hit.reference ? h("b", {}, `${hit.title}, page ${hit.page}`)
        : h("a", { href: docPath(claim, hit.document_id) }, `${hit.file}, page ${hit.page}`),
      hit.reference ? h("span", { class: "chip" }, "Reference") : null,
      h("pre", {}, hit.text))) : [h("p", { class: "empty" }, "Nothing matches those words.")]));
  } }, input, h("button", { class: "btn primary", type: "submit" }, "Search"));
  view.replaceChildren(...claimHeader(overview, "search"),
    h("section", { class: "card", "aria-labelledby": "search-h" },
      h("div", { class: "ch" }, h("h2", { id: "search-h" }, "Search"), h("span", {}, "Keyword search, SQLite FTS5")),
      form, results));
  input.focus();
}

export async function renderAssistantPage(view, claim) {
  const overview = await get(claimApi(claim));
  document.title = `Assistant, ${claim}`;
  const holder = h("section", { class: "card chatpage" });
  view.replaceChildren(...claimHeader(overview, "assistant"), holder);
  await renderChat(holder, claim);
}
