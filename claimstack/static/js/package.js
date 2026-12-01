// The package for the carrier: each section with its sources and the drafting guard's result, the
// reviewer's approval, edits that go through the guard again, and the PDF once everything is approved.

import { claimApi, get, post } from "./api.js";
import { claimHeader, statusChip } from "./claim.js";
import { docPath, h, icon, toast } from "./dom.js";

const STATES = { in_review: ["In review", "warn"], approved: ["Approved", "ok"], rejected: ["Stopped by the guard", "bad"],
  changes_requested: ["Changes asked for", "warn"] };

function sourceChips(claim, sources) {
  if (!sources.length) return null;
  return h("span", { class: "src" }, sources.map((s) => {
    if (s.document_id === "reconciliation") return h("span", {}, "reconciliation");
    if (s.document_id === "document_index") return h("span", {}, "document index");
    return h("a", { href: docPath(claim, s.document_id) }, `${s.document_id.split("#")[0]} p.${s.page}`);
  }));
}

function guardBox(section) {
  if (!section.problems.length) {
    return h("div", { class: "guard ok" }, icon("check"), h("div", {},
      "Passed the drafting guard: every figure comes from the claim file and every statement cites a page."));
  }
  return h("div", { class: "guard bad", role: "alert" }, icon("alert"), h("div", {},
    "Stopped by the drafting guard. It cannot be approved until these are fixed:",
    h("ul", {}, section.problems.map((p) => h("li", {}, p)))));
}

function editor(claim, row, onDone) {
  const section = row.section;
  const fields = section.paragraphs.map((p) => p.map((s) => h("textarea", { "aria-label": "Sentence" }, s.template)));
  return h("form", { class: "edit", onsubmit: async (e) => {
    e.preventDefault();
    try {
      await post(claimApi(claim, "sections", section.kind, "edit"),
        { paragraphs: fields.map((p) => p.map((t) => t.value)) });
      toast("Saved; the guard checked it again");
      onDone();
    } catch (error) {
      toast(error.message);
    }
  } },
  h("p", { class: "hint" }, "Change the words, not the figures: keep placeholders such as {{amount_outstanding}} "
    + "so code fills in the numbers. Each sentence keeps its sources."),
  fields.flat(), h("button", { class: "btn small primary", type: "submit" }, "Save and check again"));
}

function sectionView(claim, row, onDone) {
  const section = row.section;
  const [label, tone] = STATES[row.state] || [row.state, ""];
  // The sentence the guard objected to is marked, so the reviewer sees exactly what to fix.
  const flagged = (s) => section.problems.some((problem) => problem.includes(`"${s.template}"`));
  const prose = h("div", { class: "prose" }, section.paragraphs.map((p) => h("p", {},
    p.map((s) => [flagged(s) ? h("mark", { class: "flagged" }, s.text) : s.text, sourceChips(claim, s.sources),
      " "]))));
  const body = h("div", {}, prose);
  const note = h("input", { type: "text", placeholder: "What should change?", "aria-label": "What should change" });
  const approve = h("button", { class: "btn small primary", type: "button", disabled: row.state === "rejected"
    || row.state === "approved", onclick: async () => {
    try {
      await post(claimApi(claim, "sections", section.kind, "approve"));
      onDone();
    } catch (error) { toast(error.message); }
  } }, row.state === "approved" ? "Approved" : "Approve");
  const actions = [approve];
  if (section.kind !== "reconciliation") {
    actions.unshift(h("button", { class: "btn small", type: "button", onclick: () => {
      body.replaceChildren(editor(claim, row, onDone));
    } }, "Edit"));
  }
  return h("section", { class: "section", id: section.kind, "aria-labelledby": `${section.kind}-h` },
    h("header", {}, h("h2", { id: `${section.kind}-h` }, section.title),
      h("span", { class: `chip ${tone}` }, label),
      row.reviewer ? h("span", { class: "meta" }, `by ${row.reviewer}`) : null,
      row.note ? h("span", { class: "meta" }, `Asked: ${row.note}`) : null,
      h("div", { class: "acts" }, actions)),
    body,
    guardBox(section),
    section.kind !== "reconciliation" && row.state !== "approved" ? h("form", { class: "reqbox", onsubmit: async (e) => {
      e.preventDefault();
      try {
        await post(claimApi(claim, "sections", section.kind, "request-changes"), { note: note.value });
        onDone();
      } catch (error) { toast(error.message); }
    } }, note, h("button", { class: "btn small", type: "submit" }, "Ask for changes")) : null);
}

export async function renderPackage(view, claim) {
  const [overview, rows] = await Promise.all([get(claimApi(claim)), get(claimApi(claim, "sections"))]);
  document.title = `Package, ${claim}`;
  const reload = () => renderPackage(view, claim);
  const approved = rows.length && rows.every((r) => r.state === "approved");

  const draft = h("button", { class: "btn", type: "button", disabled: !["reconciled", "drafting", "in_review"]
    .includes(overview.status), onclick: async (e) => {
    e.target.disabled = true;
    try {
      await post(claimApi(claim, "drafts"));
      toast("Drafted; the guard checked every section");
      reload();
    } catch (error) {
      toast(error.message);
      e.target.disabled = false;
    }
  } }, rows.length ? "Draft again" : "Draft the package");
  const issue = overview.status === "issued"
    ? h("a", { class: "btn primary", href: claimApi(claim, "package.pdf") }, icon("download"), "Download the PDF")
    : h("button", { class: "btn primary", type: "button", disabled: !approved,
      title: approved ? null : "Every section must be approved first", onclick: async () => {
        try {
          await post(claimApi(claim, "package"));
          toast("Package issued");
          reload();
        } catch (error) { toast(error.message); }
      } }, "Issue the package");

  const card = h("section", { class: "card", "aria-labelledby": "sections-h" },
    h("div", { class: "ch" }, h("h2", { id: "sections-h" }, "Package for the carrier"),
      h("span", {}, "Nothing is sent without approval")),
    rows.length ? rows.map((r) => sectionView(claim, r, reload)) : h("p", { class: "empty" },
      overview.status === "needs_review" ? "Drafting opens once every fact in the review queue is settled."
        : overview.status === "blocked" ? "The package is blocked: " + overview.reconciliation.blocks.join("; ")
          : "Nothing drafted yet."));

  view.replaceChildren(...claimHeader(overview, "package", [statusChip(overview.status), draft, issue]), card);
  if (window.location.hash) {
    const target = document.getElementById(window.location.hash.slice(1));
    if (target) target.scrollIntoView({ block: "start" });
  }
}
