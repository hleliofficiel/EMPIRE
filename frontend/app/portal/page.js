"use client";

import { useCallback, useEffect, useState } from "react";
import { api, getCustomerToken, money, setCustomerToken } from "../../lib/api";

export default function PortalPage() {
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
      setMessage("تم الدخول. / Signed in.");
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
      setMessage(`تم إنشاء الطلب ${order.reference}. الدفع بالبطاقة عبر مزود الدفع. / Order created.`);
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
      setMessage("تم إرسال سؤالك إلى الدعم. / Question sent to support.");
      await loadCustomerData();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <main style={{ maxWidth: 960, margin: "0 auto", padding: "40px 20px" }}>
      <h1>بوابة العميل / Customer portal</h1>
      <p className="subtitle">حسابك منفصل. الوكلاء لا يكشفون بيانات العملاء الآخرين.</p>

      {!loggedIn && (
        <form className="stack" onSubmit={submitAuth}>
          <div className="row">
            <button type="button" className={mode === "login" ? "primary" : ""} onClick={() => setMode("login")}>دخول / Log in</button>
            <button type="button" className={mode === "register" ? "primary" : ""} onClick={() => setMode("register")}>تسجيل / Register</button>
          </div>
          {mode === "register" && (
            <input placeholder="الاسم / Name" value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} />
          )}
          <input type="email" placeholder="البريد / Email" value={form.email} onChange={(event) => setForm({ ...form, email: event.target.value })} required />
          <input type="password" placeholder="كلمة المرور / Password (8+)" minLength={8} value={form.password} onChange={(event) => setForm({ ...form, password: event.target.value })} required />
          <button className="primary">{mode === "login" ? "دخول / Log in" : "تسجيل / Register"}</button>
        </form>
      )}

      {loggedIn && (
        <>
          <h2>المنتجات / Products</h2>
          <div className="grid">
            {products.map((product) => (
              <div className="card" key={product.id}>
                <div className="label">{product.name}</div>
                <div className="value">{money(product.price_cents, product.currency)}</div>
                <button className="primary" style={{ marginTop: 10 }} onClick={() => buy(product.id)}>شراء / Buy</button>
              </div>
            ))}
          </div>

          <h2>طلباتي / My orders</h2>
          <table>
            <thead><tr><th>المرجع / Reference</th><th>المبلغ / Amount</th><th>الحالة / Status</th><th></th></tr></thead>
            <tbody>
              {orders.map((order) => (
                <tr key={order.id}>
                  <td>{order.reference}<div className="muted">{order.description}</div></td>
                  <td>{money(order.amount_cents, order.currency)}</td>
                  <td><span className="badge">{order.status}</span></td>
                  <td>{order.status === "pending" && <button onClick={() => checkout(order.id)}>الدفع / Pay</button>}</td>
                </tr>
              ))}
            </tbody>
          </table>

          <h2>الدعم / Support</h2>
          <form className="stack" onSubmit={askSupport}>
            <textarea rows={3} placeholder="سؤالك / Your question" value={question} onChange={(event) => setQuestion(event.target.value)} required minLength={3} />
            <button className="primary">إرسال / Send</button>
          </form>
          <table style={{ marginTop: 12 }}>
            <thead><tr><th>السؤال / Question</th><th>الرد / Answer</th><th>الحالة / Status</th></tr></thead>
            <tbody>
              {tickets.map((ticket) => (
                <tr key={ticket.id}>
                  <td>{ticket.question}</td>
                  <td>{ticket.answer || <span className="muted">قيد المعالجة / pending</span>}</td>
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
