// The JSON API. Every write sends the reviewer's name, which the server records in the audit log.

let me = null;

async function request(method, url, body) {
  const options = { method, headers: { Accept: "application/json" } };
  if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const response = await fetch(url, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = typeof data.detail === "string" ? data.detail : "The request was refused";
    throw new Error(detail);
  }
  return data;
}

export const get = (url) => request("GET", url);

export async function reviewer() {
  if (!me) me = await get("/api/me");
  return me;
}

export async function post(url, body = {}) {
  const who = await reviewer();
  return request("POST", url, { reviewer: who.reviewer, ...body });
}

export function claimApi(claim, ...rest) {
  return ["/api/claims", encodeURIComponent(claim), ...rest].join("/");
}
