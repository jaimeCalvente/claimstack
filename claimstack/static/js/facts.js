// A fact with its check, and the reviewer's three actions on it.

import { claimApi, post } from "./api.js";
import { h, toast } from "./dom.js";

export const NEEDS = new Set(["quote_not_found", "value_mismatch", "visual"]);
const TRUSTED = new Set(["verified", "confirmed", "corrected"]);
const NUMERIC = /^(quantity|unit_price|tax|overhead_profit|rcv|depreciation|acv|amount|line_item_total|recoverable_depreciation|non_recoverable_depreciation|deductible|net_claim|coverage_[a-d]|deductible_all_peril|deductible_wind_hail_amount)$/;
const NAMES = { rcv: "RCV", acv: "ACV", overhead_profit: "O&P", unit_price: "Unit price", cause_of_loss: "Cause of loss",
  date_of_loss: "Date of loss", paid_on: "Paid on", check_number: "Check number", deductible_wind_hail_pct:
  "Wind or hail deductible, %", deductible_wind_hail_amount: "Wind or hail deductible", deductible_all_peril:
  "All other perils deductible", taken_at: "Taken", damage_type: "Damage", text: "Finding",
  coverage_a: "Coverage A", coverage_b: "Coverage B", coverage_c: "Coverage C", coverage_d: "Coverage D",
  is_damage: "Damage found" };
const WHY = { quote_not_found: "The quoted words are not on the page", value_mismatch:
  "The value does not match its quote", visual: "Scan: confirm against the image" };

export function fieldName(field) {
  const last = field.split(".").pop();
  if (NAMES[last]) return NAMES[last];
  const words = last.replaceAll("_", " ");
  return words[0].toUpperCase() + words.slice(1);
}

export function tone(fact) {
  if (NEEDS.has(fact.check)) return "w";
  if (TRUSTED.has(fact.check)) return "";
  if (fact.check === "rejected") return "b";
  return "n";
}

function decide(claim, fact, onDone) {
  const value = h("input", { type: "text", value: fact.value, "aria-label": `Correct value for ${fieldName(fact.field)}` });
  const reason = h("input", { type: "text", placeholder: "Reason for rejecting", "aria-label": "Reason for rejecting" });
  const act = (action, body) => async (event) => {
    event.stopPropagation();
    try {
      await post(claimApi(claim, "facts", action), { fact_id: fact.id, ...body() });
      toast(action === "confirm" ? "Confirmed" : action === "correct" ? "Corrected" : "Rejected");
      onDone();
    } catch (error) {
      toast(error.message);
    }
  };
  return h("div", { class: "decide" },
    h("button", { class: "btn small ok", type: "button", onclick: act("confirm", () => ({})) }, "Confirm"),
    value,
    h("button", { class: "btn small", type: "button", onclick: act("correct", () => ({ value: value.value })) },
      "Correct"),
    reason,
    h("button", { class: "btn small", type: "button",
      onclick: act("reject", () => ({ reason: reason.value || "Not what the page says" })) }, "Reject"));
}

export function factRow(claim, fact, { onSelect, onDone, showQuote = false } = {}) {
  const needs = NEEDS.has(fact.check);
  const numeric = NUMERIC.test(fact.field.split(".").pop());
  const row = h("div", { class: "fact", "data-fact": fact.id, tabindex: onSelect ? 0 : null,
    role: onSelect ? "button" : null },
    h("i", { class: `dot ${tone(fact)}`, title: fact.check.replaceAll("_", " ") }),
    h("div", {}, h("div", { class: "k" }, fieldName(fact.field)),
      h("div", { class: `v ${numeric ? "num" : ""}` }, fact.value)),
    h("span", { class: "p" }, fact.check === "inferred" ? "label" : `p.${fact.page}`),
    needs ? h("div", { class: "why" }, fact.note || WHY[fact.check]) : null,
    (needs || showQuote) && fact.quote ? h("div", { class: "q" }, `“${fact.quote}”`) : null,
    needs && onDone ? decide(claim, fact, onDone) : null);
  if (onSelect) {
    row.addEventListener("click", () => onSelect(fact));
    row.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target === row) onSelect(fact); });
  }
  return row;
}
