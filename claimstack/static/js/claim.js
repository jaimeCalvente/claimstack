// Words for the claim's documents, states and figures, shared by the pages.

import { claimPath, h, longDate } from "./dom.js";

const PLACES = { roof: "Roof", front: "Front elevation", rear: "Rear elevation", left: "Left elevation",
  right: "Right elevation", interior: "Interior", all: "All sides" };
const NEEDS = ["quote_not_found", "value_mismatch", "visual"];
const TRUSTED = ["verified", "confirmed", "corrected"];

export const STATUS = {
  collecting: ["Collecting documents", ""],
  needs_review: ["Needs a reviewer", "warn"],
  blocked: ["Blocked", "bad"],
  reconciled: ["Reconciled", "teal"],
  drafting: ["Drafting", "warn"],
  in_review: ["Sections in review", "warn"],
  approved: ["Approved", "ok"],
  issued: ["Package issued", "ok"],
};

export function statusChip(status) {
  const [label, tone] = STATUS[status] || [status, ""];
  return h("span", { class: `chip ${tone}` }, label);
}

export function count(checks, names) {
  return names.reduce((sum, name) => sum + (checks[name] || 0), 0);
}

export function shortName(doc) {
  if (doc.kind === "estimate") return doc.file_name.endsWith(".csv") ? "Estimate lines (CSV)" : "Estimate report";
  if (doc.kind === "policy_declarations") return "Declarations page";
  if (doc.kind === "payment_record") {
    return doc.file_name.endsWith(".csv") ? "Payment ledger" : doc.title.split(" from ")[0].split(",")[0];
  }
  if (doc.kind === "photo" && doc.photo) {
    return `${PLACES[doc.photo.location] || "Photo"}, ${doc.photo.damage_type}`;
  }
  return doc.title.split(",")[0];
}

export function docStatus(doc) {
  const checks = doc.checks || {};
  const toCheck = count(checks, NEEDS);
  if (doc.kind === "photo" && doc.photo) {
    const lines = doc.photo.lines ? doc.photo.lines.split(",").length : 0;
    return lines ? ["", `Linked to ${lines} line${lines === 1 ? "" : "s"}`] : ["w", "Not on the estimate"];
  }
  if (toCheck) {
    const scan = checks.visual ? "Scan, " : "";
    return ["w", `${scan}${toCheck} fact${toCheck === 1 ? "" : "s"} to check`];
  }
  if (doc.kind === "payment_record" && doc.payments !== undefined) {
    return ["", `${doc.payments} payment${doc.payments === 1 ? "" : "s"}`];
  }
  const ok = count(checks, TRUSTED);
  return ok ? ["", `${ok} fact${ok === 1 ? "" : "s"} checked`] : ["n", doc.note || "Not read"];
}

export function sourceLabel(source, documents) {
  if (!source) return "Calculated";
  if (source.document_id === "reconciliation") return "Reconciliation";
  const doc = documents.find((d) => d.id === source.document_id);
  return `${doc ? shortName(doc).replace(" report", "").replace(" page", "") : source.document_id} p.${source.page}`;
}

export function claimTitle(overview) {
  const insured = overview.header.insured || overview.claim_number;
  const surname = insured.split(" ").slice(-1)[0];
  const cause = (overview.header.cause_of_loss || "").toLowerCase();
  return cause ? `${surname}, ${cause} damage` : surname;
}

export function metaLine(overview) {
  const hd = overview.header;
  const address = (hd.property_address || "").replace(/ \d{5}$/, "");
  return [overview.claim_number, address, hd.date_of_loss ? `Loss ${longDate(hd.date_of_loss)}` : "", hd.carrier]
    .filter(Boolean).map((t) => h("span", {}, t));
}

const TABS = [
  ["overview", "Overview", ""],
  ["documents", "Documents", "documents"],
  ["review", "Review queue", "review"],
  ["package", "Package", "package"],
  ["assistant", "Assistant", "assistant"],
  ["search", "Search", "search"],
];

export function claimHeader(overview, current, actions = []) {
  const n = overview.claim_number;
  const toReview = overview.counts.documents_to_review;
  const tabs = h("nav", { class: "tabs", "aria-label": "Claim pages" }, TABS.map(([key, label, path]) => h("a", {
    href: path ? claimPath(n, path) : claimPath(n),
    "aria-current": key === current ? "page" : null,
  }, label, key === "review" && toReview ? h("span", { class: "count" }, String(toReview)) : null)));
  return [
    h("div", { class: "crumbs" }, h("a", { href: "/" }, "Claims"), h("span", {}, "/"),
      h("span", { "aria-current": "page" }, n)),
    h("div", { class: "head" },
      h("div", {}, h("h1", {}, claimTitle(overview)), h("p", { class: "meta" }, metaLine(overview))),
      actions.length ? h("div", { class: "acts" }, actions) : null),
    tabs,
  ];
}
