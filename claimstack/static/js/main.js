// Picks the page from the address and fills in the rail. Every page is a full page load; the
// server returns the same shell for each address.

import { reviewer } from "./api.js";
import { claimPath, h, icon } from "./dom.js";
import { renderDocument, renderDocumentList } from "./documents.js";
import { renderOverview } from "./overview.js";
import { renderPackage } from "./package.js";
import { renderAssistantPage, renderClaims, renderSearch } from "./pages.js";
import { renderReview } from "./review.js";

function route(path) {
  const parts = path.split("/").filter(Boolean).map(decodeURIComponent);
  if (parts[0] !== "claims" || !parts[1]) return { page: "claims" };
  const claim = parts[1];
  if (!parts[2]) return { page: "overview", claim };
  if (parts[2] === "documents") {
    const docId = path.split("/documents/")[1];
    return docId ? { page: "document", claim, docId: decodeURIComponent(docId) } : { page: "documents", claim };
  }
  return { page: parts[2], claim };
}

function rail(current) {
  const logo = document.querySelector(".logo");
  logo.replaceChildren(icon("logo"));
  const nav = { overview: "overview", documents: "documents", document: "documents", assistant: "assistant",
    search: "search", review: "overview", package: "overview" };
  for (const link of document.querySelectorAll(".rail [data-nav]")) {
    const key = link.dataset.nav;
    link.replaceChildren(icon(key));
    if (current.claim) {
      link.href = key === "overview" ? claimPath(current.claim) : claimPath(current.claim, key);
    } else {
      link.setAttribute("aria-disabled", "true");
    }
    if (nav[current.page] === key) {
      link.classList.add("on");
      link.setAttribute("aria-current", "page");
    }
  }
  reviewer().then((me) => {
    const av = document.querySelector(".av.me");
    av.textContent = me.initials;
    av.title = me.reviewer;
    av.setAttribute("aria-label", `Reviewer: ${me.reviewer}`);
  });
}

async function main() {
  const view = document.getElementById("view");
  const current = route(window.location.pathname);
  rail(current);
  const pages = {
    claims: () => renderClaims(view),
    overview: () => renderOverview(view, current.claim),
    documents: () => renderDocumentList(view, current.claim),
    document: () => renderDocument(view, current.claim, current.docId),
    review: () => renderReview(view, current.claim),
    package: () => renderPackage(view, current.claim),
    assistant: () => renderAssistantPage(view, current.claim),
    search: () => renderSearch(view, current.claim),
  };
  try {
    await (pages[current.page] || pages.claims)();
  } catch (error) {
    view.replaceChildren(h("div", { class: "head" }, h("h1", {}, "Something went wrong")),
      h("p", { class: "note" }, error.message), h("p", {}, h("a", { href: "/" }, "Back to the claims")));
  }
}

main();
