// The review queue: every fact that failed its check or comes from a scan, grouped by document, and the
// drafts the claim assistant saved for a reviewer.

import { claimApi, get } from "./api.js";
import { claimHeader, shortName } from "./claim.js";
import { docPath, h } from "./dom.js";
import { factRow } from "./facts.js";

export async function renderReview(view, claim) {
  const [overview, queue, drafts] = await Promise.all([get(claimApi(claim)), get(claimApi(claim, "review")),
    get(claimApi(claim, "assistant-drafts"))]);
  document.title = `Review queue, ${claim}`;
  const reload = () => renderReview(view, claim);
  const facts = queue.reduce((n, g) => n + g.facts.length, 0);

  const groups = queue.map(({ document: doc, facts: items }) => {
    const file = encodeURIComponent(doc.file_name);
    return h("div", { class: "qgroup" },
      h("a", { class: "thumb", href: docPath(claim, doc.id), "aria-label": `Open ${shortName(doc)}` },
        h("img", { src: `${claimApi(claim, "files", file)}/pages/${items[0].page}.png?width=360`, alt: "" })),
      h("div", {},
        h("h3", {}, shortName(doc)),
        h("p", { class: "meta" }, h("a", { href: docPath(claim, doc.id, items[0].id) }, "Open with the page"),
          `  ${items.length} fact${items.length === 1 ? "" : "s"}`),
        h("div", { class: "facts-list" }, items.map((f) => factRow(claim, f, { onDone: reload })))));
  });

  const queueCard = h("section", { class: "card", "aria-labelledby": "queue-h" },
    h("div", { class: "ch" }, h("h2", { id: "queue-h" }, "Facts waiting for you"),
      h("span", {}, facts ? `${facts} fact${facts === 1 ? "" : "s"} in ${queue.length} document`
        + (queue.length === 1 ? "" : "s") : "")),
    groups.length ? groups : h("p", { class: "empty" },
      "Nothing waits for a reviewer. Every fact passed its check or has been confirmed."));

  const draftCard = h("section", { class: "card", "aria-labelledby": "drafts-h" },
    h("div", { class: "ch" }, h("h2", { id: "drafts-h" }, "Drafts from the claim assistant"),
      h("span", {}, "Saved for review, never sent")),
    drafts.length ? drafts.map((d) => h("article", { class: "hit" },
      h("b", {}, d.title), " ",
      h("span", { class: "chip warn" }, "Waiting for review"),
      h("p", { class: "meta" }, `Asked by ${d.asked_by}, ${d.created_at.slice(0, 10)}`),
      h("pre", {}, d.body)))
      : h("p", { class: "empty" }, "The assistant has not saved any drafts for this claim."));

  view.replaceChildren(...claimHeader(overview, "review"), queueCard, draftCard);
}
