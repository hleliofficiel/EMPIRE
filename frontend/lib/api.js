"use client";

const TOKEN_KEY = "empire_owner_token";
const CUSTOMER_KEY = "empire_customer_token";

export function getToken() {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_KEY);
}

export function setToken(token) {
  window.localStorage.setItem(TOKEN_KEY, token);
}

export function clearToken() {
  window.localStorage.removeItem(TOKEN_KEY);
}

export function getCustomerToken() {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(CUSTOMER_KEY);
}

export function setCustomerToken(token) {
  window.localStorage.setItem(CUSTOMER_KEY, token);
}

export async function api(path, options = {}, token = null) {
  const auth = token || getToken();
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (auth) headers.Authorization = `Bearer ${auth}`;
  const response = await fetch(path, { ...options, headers, cache: "no-store" });
  const text = await response.text();
  let body = null;
  try {
    body = text ? JSON.parse(text) : null;
  } catch {
    body = { raw: text };
  }
  if (!response.ok) {
    const error = new Error((body && body.detail) || `HTTP ${response.status}`);
    error.status = response.status;
    error.body = body;
    throw error;
  }
  return body;
}

export function money(cents, currency = "USD") {
  if (cents === null || cents === undefined) return "-";
  return `${(cents / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ${currency}`;
}
