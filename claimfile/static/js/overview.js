// The claim overview board: where the money stands, the documents, and the package for the carrier.

import { claimApi, get, post } from "./api.js";
import { STATUS, claimHeader, claimTitle, docStatus, shortName, sourceLabel } from "./claim.js";
import { claimPath, docPath, h, icon, initials, money, toast } from "./dom.js";
import { openAssistant } from "./assistant.js";

const narrow = () => window.matchMedia("(max-width: 520px)").matches;

function needPill(overview) {
  const { documents_to_review: docs, facts_to_review: facts } = overview.counts;
  if (!docs) {
    return h("span", { class: "need done" }, icon("check"), "All facts checked");
  }
  const plural = docs === 1 ? "document needs" : "documents need";
  const detail = `${facts} fact${facts === 1 ? "" : "s"} in ${docs} document${docs === 1 ? "" : "s"}`;
  return h("a", { class: "need", href: claimPath(overview.claim_number, "review"), title: detail },
    icon("alert"), `${docs} ${plural} you`, h("span", { class: "sr" }, `: ${detail}`));
}

function draftButton(overview) {
  const n = overview.claim_number;
  if (overview.sections.length) {
    return h("a", { class: "btn primary", href: claimPath(n, "package") }, "Open the package");
  }
  if (overview.status !== "reconciled") {
    const why = overview.status === "blocked" ? "The package is blocked until the totals agree"
      : "Drafting opens once every fact in the review queue is settled";
    return h("button", { class: "btn primary", type: "button", disabled: true, title: why }, "Draft the package");
  }
  return h("button", {
    class: "btn primary", type: "button",
    onclick: async (event) => {
      event.target.disabled = true;
      try {
        await post(claimApi(n, "drafts"));
        window.location.href = claimPath(n, "package");
      } catch (error) {
        toast(error.message);
        event.target.disabled = false;
      }
    },
  }, "Draft the package");
}

function waterfall(overview, recon, documents) {
  const r = recon;
  const rcv = Number(r.rcv || 0);
  if (!rcv) return h("p", { class: "empty" }, "No estimate totals yet.");
  const BAR_MAX = narrow() ? 112 : 170;
  const scale = (v) => Math.max(3, Math.round((Number(v || 0) / rcv) * BAR_MAX));
  const depreciation = Number(r.recoverable || 0) + Number(r.non_recoverable || 0);
  const known = r.deductible !== null && r.still_owed !== null;
  const acvH = scale(r.acv);
  const dueH = known ? scale(r.amount_due) : 0;
  const paidH = scale(r.paid);
  const owed = Math.max(0, Number(r.still_owed || 0));
  const src = (key) => (r.sources[key] || [])[0];
  const pkg = `${claimPath(overview.claim_number, "package")}#reconciliation`;
  const columns = [
    { value: money(rcv, false), height: BAR_MAX, cls: "", label: "Replacement cost", short: "RCV",
      source: src("rcv") },
    { value: `−${money(depreciation, false)}`, height: scale(depreciation), lift: acvH, cls: "neg",
      label: "Depreciation", short: "Deprec.", source: src("recoverable") },
    { value: money(r.acv, false), height: acvH, cls: "", label: "Actual cash value", short: "ACV",
      source: src("acv") },
    { value: known ? `−${money(r.deductible, false)}` : "?", height: known ? scale(r.deductible) : 0,
      lift: dueH, cls: "neg", label: known ? `Deductible, ${r.deductible_basis.split(" ")[0]}` : "Deductible",
      short: "Deduct.", source: src("deductible"), missing: "No declarations" },
    { value: money(r.paid, false), height: paidH, cls: "teal", label: "Paid so far", short: "Paid",
      source: src("paid"), missing: "No payments" },
    { value: known ? money(owed, false) : "?", height: known ? scale(owed) : 0, lift: paidH, cls: "out",
      label: "Still owed", short: "Owed", calc: known },
  ];
  const bars = columns.map((c) => h("div", { class: "col" },
    h("span", { class: "val num" }, c.value),
    h("div", { class: `bar ${c.cls}`, style: { height: `${c.height}px`, marginBottom: `${c.lift || 0}px` } })));
  const labels = columns.map((c) => {
    let link;
    const two = (long, short) => [h("span", { class: "long" }, long), h("span", { class: "short" }, short)];
    if (c.calc) link = h("a", { href: pkg }, two("Calculated", "Calc."));
    else if (c.source) link = h("a", { href: docPath(overview.claim_number, c.source.document_id, c.source.fact_id) },
      two(sourceLabel(c.source, documents), `p.${c.source.page}`));
    else link = h("span", {}, c.missing || "Not known");
    return h("div", {}, h("b", {}, h("span", { class: "long" }, c.label), h("span", { class: "short" }, c.short)),
      link);
  });
  return [h("div", { class: "fall", role: "img", "aria-label": waterfallText(columns) }, bars),
    h("div", { class: "labels" }, labels)];
}

function waterfallText(columns) {
  return columns.map((c) => `${c.label} ${c.value}`).join(", ");
}

// A reason that blocks the package, laid out to be read: the headline, then each figure that disagrees,
// then what to do. "Totals disagree ...: a from the lines, b on the summary; c ... . Check that ..."
function blockItem(text) {
  const colon = text.indexOf(": ");
  if (colon < 0) return h("li", {}, text);
  const head = text.slice(0, colon);
  let body = text.slice(colon + 2);
  let next = "";
  const stop = body.lastIndexOf(". ");
  if (stop > 0) { next = body.slice(stop + 2); body = body.slice(0, stop); }
  const parts = body.split("; ");
  if (parts.length < 2) return h("li", {}, text);
  return h("li", {}, h("b", {}, head),
    h("ul", { class: "block-details" }, parts.map((part) => h("li", {}, part))),
    next ? h("span", { class: "block-next" }, next.replace(/\.?$/, ".")) : null);
}

function owedPanel(recon) {
  const r = recon;
  if (r.still_owed === null || r.still_owed === undefined) {
    return h("div", { class: "owed" }, h("small", {}, "Still owed now"),
      h("span", { class: "big num" }, "Not known"),
      h("ul", { class: "blocks" }, r.blocks.map(blockItem)));
  }
  const matches = r.summary_matches;
  return h("div", { class: "owed" },
    h("small", {}, "Still owed now"),
    h("span", { class: "big num" }, money(r.still_owed)),
    h("span", { class: "plus" }, "plus ", h("b", { class: "num" }, money(r.recoverable)),
      " recoverable depreciation once repairs are done"),
    h("span", { class: `chk ${matches ? "" : "bad"}` }, icon(matches ? "check" : "alert"),
      matches ? "Totals match the estimate summary" : "Totals do not match the estimate summary"),
    r.blocks.length ? h("ul", { class: "blocks" }, r.blocks.map(blockItem)) : null);
}

const KIND_ORDER = ["estimate", "policy_declarations", "report", "payment_record", "photo", "correspondence", "other"];

function documentsCard(overview, documents) {
  const n = overview.claim_number;
  const sorted = [...documents].sort((a, b) => KIND_ORDER.indexOf(a.kind) - KIND_ORDER.indexOf(b.kind));
  const cards = sorted.map((doc) => {
    const [tone, status] = docStatus(doc);
    const file = encodeURIComponent(doc.file_name);
    const scan = (doc.checks || {}).visual;
    const width = doc.kind === "photo" ? 420 : 360;
    return h("a", { class: "dc", href: docPath(n, doc.id) },
      h("div", { class: `thumb ${doc.kind === "photo" ? "photo" : ""} ${scan ? "scan" : ""}` },
        h("img", { src: `${claimApi(n, "files", file)}/pages/${doc.first_page}.png?width=${width}`, alt: "",
          loading: "lazy" })),
      h("div", { class: "info" }, h("b", {}, shortName(doc)),
        h("small", {}, h("i", { class: `dot ${tone}` }), status)));
  });
  return h("section", { class: "card", "aria-labelledby": "docs-h" },
    h("div", { class: "ch" }, h("h2", { id: "docs-h" }, "Documents"),
      h("span", {}, `${documents.length} documents, ${overview.counts.facts} facts`)),
    h("div", { class: "docs" }, cards));
}

const SECTION_HINTS = {
  damage_summary: "Damage by room, each with its replacement cost",
  reconciliation: "Worked out in code from checked facts",
  cover_letter: "Draft ready, every figure linked to a page",
  photo_log: "Photos tied to estimate lines",
  missing_documents: "Documents the carrier still needs",
};
const ORDER = ["damage_summary", "reconciliation", "cover_letter", "photo_log", "missing_documents"];
const TITLES = { damage_summary: "Damage summary by room", reconciliation: "Reconciliation table",
  cover_letter: "Cover letter", photo_log: "Photo log", missing_documents: "Missing documents" };

function packageCard(overview, documents) {
  const n = overview.claim_number;
  const byKind = Object.fromEntries(overview.sections.map((s) => [s.kind, s]));
  const photos = documents.filter((d) => d.kind === "photo");
  const lines = new Set(photos.flatMap((d) => (d.photo && d.photo.lines ? d.photo.lines.split(",") : [])));
  const hints = { ...SECTION_HINTS, photo_log: `${photos.length} photos tied to ${lines.size} estimate lines` };
  if (overview.reconciliation && (overview.reconciliation.blocks || []).length === 0) {
    const missing = documents.length && !documents.some((d) => d.kind === "policy_declarations");
    hints.missing_documents = missing ? "Policy declarations needed" : "Nothing missing from the claim file";
  }
  const waiting = overview.status === "blocked" ? "Blocked until the totals agree"
    : overview.status === "needs_review" ? "Waits for the review queue" : "Ready to draft";
  const rows = ORDER.map((kind) => {
    const s = byKind[kind];
    let ic = "n"; let glyph = "dotc"; let right; let sub;
    if (!s) {
      right = h("span", { class: "state n" }, "Not started");
      sub = waiting;
    } else if (s.state === "approved") {
      ic = "ok"; glyph = "check";
      right = h("span", { class: "who" }, h("span", { class: "av", title: s.approved_by }, initials(s.approved_by)));
      sub = `Approved by ${s.approved_by}`;
    } else if (s.state === "rejected") {
      ic = "b"; glyph = "x";
      right = h("span", { class: "state b" }, "Stopped by the guard");
      sub = "A figure or a citation failed its check";
    } else if (s.state === "changes_requested") {
      ic = "w"; glyph = "alert";
      right = h("span", { class: "state" }, "Changes asked for");
      sub = "Waiting for a new draft";
    } else {
      ic = "w"; glyph = "alert";
      right = h("span", { class: "state" }, "In review");
      sub = hints[kind];
    }
    return h(s ? "a" : "div", { class: "sec", href: s ? `${claimPath(n, "package")}#${kind}` : null },
      h("span", { class: `ic ${ic}` }, icon(glyph)), h("b", {}, TITLES[kind]), right, h("small", {}, sub));
  });
  return h("section", { class: "card", "aria-labelledby": "pkg-h" },
    h("div", { class: "ch" }, h("h2", { id: "pkg-h" }, "Package for the carrier"),
      h("span", {}, "Nothing is sent without approval")), rows);
}

export async function renderOverview(view, claim) {
  const [overview, recon, documents] = await Promise.all([
    get(claimApi(claim)), get(claimApi(claim, "reconciliation")), get(claimApi(claim, "documents"))]);
  document.title = `${claimTitle(overview)}, ${claim}`;
  const [statusLabel] = STATUS[overview.status] || [overview.status];
  // The same breadcrumb, header and tabs as every other claim page, with the overview's actions.
  const head = claimHeader(overview, "overview", [needPill(overview),
    h("button", { class: "btn", type: "button", onclick: () => openAssistant(claim) }, "Ask about this claim"),
    draftButton(overview)].filter(Boolean));
  head[1].querySelector(".meta").append(h("span", { class: "sr" }, `Status: ${statusLabel}`));
  const moneyCard = h("section", { class: "card money", "aria-labelledby": "money-h" },
    h("div", {},
      h("h2", { id: "money-h" }, "Where the money stands"),
      h("p", { class: "sub" },
        "Every figure comes from a checked fact. Calculated in code, matched to the estimate's summary page."),
      waterfall(overview, recon, documents)),
    owedPanel(recon));
  view.replaceChildren(...head, moneyCard,
    h("div", { class: "grid" }, documentsCard(overview, documents), packageCard(overview, documents)));
}
