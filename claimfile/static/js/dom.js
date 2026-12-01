// Small helpers for building the page safely: text always goes in as text, never as HTML.

const SVG = "http://www.w3.org/2000/svg";

export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "class") el.className = value;
    else if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (key === "style") Object.assign(el.style, value);
    else el.setAttribute(key, value === true ? "" : String(value));
  }
  append(el, children);
  return el;
}

export function append(el, children) {
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return el;
}

const PATHS = {
  logo: ["M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z", "M14 2v6h6M9 15l2 2 4-4"],
  overview: [["rect", 3, 3, 7, 9], ["rect", 14, 3, 7, 5], ["rect", 14, 12, 7, 9], ["rect", 3, 16, 7, 5]],
  documents: ["M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z", "M14 2v6h6"],
  assistant: ["M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"],
  search: [["circle", 11, 11, 7], "m20 20-3.5-3.5"],
  alert: [["circle", 12, 12, 10], "M12 8v4M12 16h.01"],
  check: ["M20 6 9 17l-5-5"],
  dotc: [["circle", 12, 12, 4]],
  x: ["M18 6 6 18M6 6l12 12"],
  download: ["M12 3v12m0 0 4-4m-4 4-4-4M4 19h16"],
  send: ["M5 12h14m-6-6 6 6-6 6"],
};

export function icon(name, label) {
  const svg = document.createElementNS(SVG, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  if (label) {
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", label);
  } else {
    svg.setAttribute("aria-hidden", "true");
  }
  for (const part of PATHS[name]) {
    let shape;
    if (typeof part === "string") {
      shape = document.createElementNS(SVG, "path");
      shape.setAttribute("d", part);
    } else if (part[0] === "rect") {
      shape = document.createElementNS(SVG, "rect");
      const [, x, y, w, hgt] = part;
      Object.entries({ x, y, width: w, height: hgt, rx: 1.5 }).forEach(([k, v]) => shape.setAttribute(k, v));
    } else {
      shape = document.createElementNS(SVG, "circle");
      const [, cx, cy, r] = part;
      Object.entries({ cx, cy, r }).forEach(([k, v]) => shape.setAttribute(k, v));
    }
    svg.append(shape);
  }
  return svg;
}

export function money(value, cents = true) {
  if (value === null || value === undefined || value === "") return "n/a";
  const n = Number(value);
  const text = Math.abs(n).toLocaleString("en-US", {
    minimumFractionDigits: cents ? 2 : 0,
    maximumFractionDigits: cents ? 2 : 0,
  });
  return `${n < 0 ? "−" : ""}$${text}`;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export function longDate(iso) {
  if (!iso) return "";
  const [year, month, day] = iso.slice(0, 10).split("-").map(Number);
  return `${day} ${MONTHS[month - 1]} ${year}`;
}

export function initials(name) {
  return (name || "?").split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0].toUpperCase()).join("");
}

export function toast(text) {
  const el = h("div", { class: "toast", role: "status" }, text);
  document.body.append(el);
  setTimeout(() => el.remove(), 3200);
}

export function claimPath(claim, ...rest) {
  return ["/claims", encodeURIComponent(claim), ...rest].join("/");
}

export function docPath(claim, docId, factId) {
  const base = `${claimPath(claim, "documents")}/${encodeURIComponent(docId)}`;
  return factId ? `${base}?fact=${encodeURIComponent(factId)}` : base;
}
