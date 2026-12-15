"use client";

import { useCallback, useEffect, useState } from "react";
import { api, getCustomerToken, money, setCustomerToken } from "../../lib/api";
import { LanguageSwitcher, useI18n } from "../../lib/i18n";

export default function PortalPage() {
  const { t } = useI18n();
  const [mode, setMode] = useState("login");
  const [form, setForm] = useState({ email: "", name: "", password: "" });
  const [orders, setOrders] = useState([]);
  const [products, setProducts] = useState([]);
  const [tickets, setTickets] = useState([]);
  const [question, setQuestion] = useState("");
  const [loggedIn, setLoggedIn] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const loadCustomerData = useCallback(async () => {
    const token = getCustomerToken();
    if (!token) return;
    try {
      const [orderData, ticketData] = await Promise.all([
        api("/api/portal/orders", {}, token),
        api("/api/portal/support", {}, token),
      ]);
      setOrders(orderData);
      setTickets(ticketData);
      setLoggedIn(true);
    } catch (err) {
      if (err.status === 401) {
        setCustomerToken("");
        setLoggedIn(false);
      } else setError(err.message);
    }
  }, []);

  useEffect(() => {
    api("/api/store/products").then(setProducts).catch((err) => setError(err.message));
    loadCustomerData();
  }, [loadCustomerData]);

  async function submitAuth(event) {
    event.preventDefault();
    setError("");
    setMessage("");
    try {
      const path = mode === "login" ? "/api/auth/customers/login" : "/api/auth/customers/register";
      const body = mode === "login" ? { email: form.email, password: form.password } : form;
      const data = await api(path, { method: "POST", body: JSON.stringify(body) });
      setCustomerToken(data.access_token);
      setForm({ email: "", name: "", password: "" });
      await loadCustomerData();
      setMessage(t("portal.signedIn"));
    } catch (err) {
      setError(err.message);
    }
  }

  async function buy(productId) {
    setError("");
    setMessage("");
    try {
      const token = getCustomerToken();
      const order = await api("/api/portal/orders", {
        method: "POST",
        body: JSON.stringify({ product_id: productId }),
      }, token);
      setMessage(t("portal.orderCreated", { ref: order.reference }));
      await loadCustomerData();
    } catch (err) {
      setError(err.message);
    }
  }

  async function checkout(orderId) {
    setError("");
    try {
      const token = getCustomerToken();
      const link = await api(`/api/portal/orders/${orderId}/checkout`, {
        method: "POST",
        body: JSON.stringify({ base_url: window.location.origin }),
      }, token);
      window.location.href = link.checkout_url;
    } catch (err) {
      setError(err.message);
    }
  }

  async function askSupport(event) {
    event.preventDefault();
    setError("");
    setMessage("");
    try {
      const token = getCustomerToken();
      await api("/api/portal/support", { method: "POST", body: JSON.stringify({ question }) }, token);
      setQuestion("");
      setMessage(t("portal.questionSent"));
      await loadCustomerData();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <main style={{ maxWidth: 960, margin: "0 auto", padding: "40px 20px" }}>
      <div style={{ maxWidth: 220 }}>
        <LanguageSwitcher />
      </div>
      <h1>{t("portal.title")}</h1>
      <p className="subtitle">{t("portal.subtitle")}</p>

      {!loggedIn && (
        <form className="stack" onSubmit={submitAuth}>
          <div className="row">
            <button type="button" className={mode === "login" ? "primary" : ""} onClick={() => setMode("login")}>{t("portal.login")}</button>
            <button type="button" className={mode === "register" ? "primary" : ""} onClick={() => setMode("register")}>{t("portal.register")}</button>
          </div>
          {mode === "register" && (
            <input placeholder={t("portal.name")} value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} />
          )}
          <input type="email" placeholder={t("portal.email")} value={form.email} onChange={(event) => setForm({ ...form, email: event.target.value })} required />
          <input type="password" placeholder={t("portal.password")} minLength={8} value={form.password} onChange={(event) => setForm({ ...form, password: event.target.value })} required />
          <button className="primary">{mode === "login" ? t("portal.login") : t("portal.register")}</button>
        </form>
      )}

      {loggedIn && (
        <>
          <h2>{t("portal.products")}</h2>
          <div className="grid">
            {products.map((product) => (
              <div className="card" key={product.id}>
                <div className="label">{product.name}</div>
                <div className="value">{money(product.price_cents, product.currency)}</div>
                <button className="primary" style={{ marginTop: 10 }} onClick={() => buy(product.id)}>{t("store.buy")}</button>
              </div>
            ))}
          </div>

          <h2>{t("portal.myOrders")}</h2>
          <table>
            <thead><tr><th>{t("portal.reference")}</th><th>{t("common.amount")}</th><th>{t("common.status")}</th><th></th></tr></thead>
            <tbody>
              {orders.map((order) => (
                <tr key={order.id}>
                  <td>{order.reference}<div className="muted">{order.description}</div></td>
                  <td>{money(order.amount_cents, order.currency)}</td>
                  <td><span className="badge">{order.status}</span></td>
                  <td>{order.status === "pending" && <button onClick={() => checkout(order.id)}>{t("portal.pay")}</button>}</td>
                </tr>
              ))}
            </tbody>
          </table>

          <h2>{t("portal.support")}</h2>
          <form className="stack" onSubmit={askSupport}>
            <textarea rows={3} placeholder={t("portal.question")} value={question} onChange={(event) => setQuestion(event.target.value)} required minLength={3} />
            <button className="primary">{t("portal.send")}</button>
          </form>
          <table style={{ marginTop: 12 }}>
            <thead><tr><th>{t("portal.question")}</th><th>{t("portal.answer")}</th><th>{t("common.status")}</th></tr></thead>
            <tbody>
              {tickets.map((ticket) => (
                <tr key={ticket.id}>
                  <td>{ticket.question}</td>
                  <td>{ticket.answer || <span className="muted">{t("portal.pending")}</span>}</td>
                  <td><span className="badge">{ticket.status}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}

      {message && <p className="success">{message}</p>}
      {error && <p className="error">{error}</p>}
    </main>
  );
}
