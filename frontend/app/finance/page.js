"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Shell from "../../components/Shell";
import { api, money } from "../../lib/api";

export default function FinancePage() {
  const router = useRouter();
  const [budget, setBudget] = useState(null);
  const [profit, setProfit] = useState(null);
  const [policies, setPolicies] = useState([]);
  const [withdrawals, setWithdrawals] = useState(null);
  const [revenue, setRevenue] = useState(null);
  const [split, setSplit] = useState({ owner_pct: 40, reserve_pct: 20, reinvest_pct: 30, innovation_pct: 10 });
  const [amount, setAmount] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const [budgetData, profitData, policiesData, withdrawalsData, revenueData] = await Promise.all([
        api("/api/finance/budget"),
        api("/api/finance/profit"),
        api("/api/finance/policy"),
        api("/api/finance/withdrawals"),
        api("/api/finance/revenue"),
      ]);
      setBudget(budgetData);
      setProfit(profitData);
      setPolicies(policiesData);
      setWithdrawals(withdrawalsData);
      setRevenue(revenueData);
      setError("");
    } catch (err) {
      if (err.status === 401) router.push("/login");
      else setError(err.message);
    }
  }, [router]);

  useEffect(() => {
    load();
  }, [load]);

  async function propose(event) {
    event.preventDefault();
    setError("");
    setMessage("");
    try {
      const body = {
        owner_pct: Number(split.owner_pct),
        reserve_pct: Number(split.reserve_pct),
        reinvest_pct: Number(split.reinvest_pct),
        innovation_pct: Number(split.innovation_pct),
      };
      await api("/api/finance/policy", { method: "POST", body: JSON.stringify(body) });
      setMessage("تم إنشاء اقتراح سياسة. وافق عليه لتفعيله. / Proposal created. Approve it to activate.");
      await load();
    } catch (err) {
      setError(err.message);
    }
  }

  async function approvePolicy(id) {
    setError("");
    try {
      await api("/api/finance/policy/approve", {
        method: "POST",
        body: JSON.stringify({ policy_id: id }),
      });
      await load();
    } catch (err) {
      setError(err.message);
    }
  }

  async function requestWithdrawal(event) {
    event.preventDefault();
    setError("");
    setMessage("");
    try {
      const cents = Math.round(Number(amount) * 100);
      await api("/api/finance/withdrawals", {
        method: "POST",
        body: JSON.stringify({ amount_cents: cents, note: "owner request" }),
      });
      setAmount("");
      setMessage("تم تسجيل طلب السحب. حوّل المبلغ من حساب الشركة ثم أكّده. / Recorded. Transfer the money, then confirm.");
      await load();
    } catch (err) {
      setError(err.message);
    }
  }

  async function confirmWithdrawal(id) {
    try {
      await api(`/api/finance/withdrawals/${id}/confirm`, { method: "POST" });
      await load();
    } catch (err) {
      setError(err.message);
    }
  }

  async function settle(paymentId) {
    try {
      await api(`/api/finance/payments/${paymentId}/settle`, { method: "POST" });
      await load();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <Shell>
      <h1>المالية / Finance</h1>
      <p className="subtitle">لا يُعد الدفع إيراداً قبل تأكيده من مزود الدفع. / A payment is revenue only after provider confirmation.</p>

      {profit && (
        <div className="grid">
          <div className="card"><div className="label">إجمالي الإيراد / Gross revenue</div><div className="value">{money(profit.gross_revenue_cents)}</div></div>
          <div className="card"><div className="label">الاستردادات / Refunds</div><div className="value">{money(profit.refunds_cents)}</div></div>
          <div className="card"><div className="label">رسوم الدفع / Fees</div><div className="value">{money(profit.fees_cents)}</div></div>
          <div className="card"><div className="label">صافي الربح / Net profit</div><div className="value">{money(profit.net_profit_cents)}</div></div>
          <div className="card"><div className="label">قابل للسحب / Distributable</div><div className="value">{money(profit.distributable_to_owner_cents)}</div></div>
        </div>
      )}

      {budget && (
        <>
          <h2>الميزانية / Budget</h2>
          <p>
            النقد المتاح <strong>{money(budget.available_cash_cents)}</strong> · الاحتياطي {money(budget.reserved_cents)} · حد الإنفاق التلقائي {money(budget.auto_spend_limit_cents)} ({budget.auto_spend_enabled ? "مفعل" : "معطل"}).
          </p>
          <p className="muted">ميزانية الذكاء الاصطناعي المتبقية هذا الشهر: {money(budget.ai_budget_remaining_cents)}</p>
        </>
      )}

      <h2>سياسة توزيع الأرباح / Profit policy</h2>
      <form className="row" onSubmit={propose} style={{ marginBottom: 12 }}>
        {["owner_pct", "reserve_pct", "reinvest_pct", "innovation_pct"].map((key) => (
          <label key={key} style={{ width: 130 }}>
            <span className="muted">{key}</span>
            <input
              type="number"
              min="0"
              max="100"
              value={split[key]}
              onChange={(event) => setSplit({ ...split, [key]: event.target.value })}
            />
          </label>
        ))}
        <button className="primary">اقترح / Propose</button>
      </form>
      <table>
        <thead>
          <tr><th>#</th><th>المالك / Owner</th><th>الاحتياطي / Reserve</th><th>إعادة الاستثمار / Reinvest</th><th>الابتكار / Innovation</th><th>الحالة / Status</th><th></th></tr>
        </thead>
        <tbody>
          {policies.map((policy) => (
            <tr key={policy.id}>
              <td>{policy.id}</td>
              <td>{policy.owner_pct}%</td>
              <td>{policy.reserve_pct}%</td>
              <td>{policy.reinvest_pct}%</td>
              <td>{policy.innovation_pct}%</td>
              <td><span className={`badge ${policy.active ? "good" : "warn"}`}>{policy.active ? "نشطة" : "مقترحة"}</span></td>
              <td>{!policy.active && <button onClick={() => approvePolicy(policy.id)}>موافقة / Approve</button>}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <h2>السحب / Withdrawals</h2>
      {withdrawals && (
        <p>
          متاح للسحب: <strong>{money(withdrawals.distributable_to_owner_cents)}</strong> · مدفوع: {money(withdrawals.paid_cents)}
        </p>
      )}
      <form className="row" onSubmit={requestWithdrawal} style={{ marginBottom: 12 }}>
        <label style={{ width: 200 }}>
          <span className="muted">المبلغ / Amount</span>
          <input type="number" step="0.01" min="0.01" value={amount} onChange={(event) => setAmount(event.target.value)} required />
        </label>
        <button className="primary">طلب سحب / Request</button>
      </form>
      <p className="muted">النظام لا يحوّل الأموال بنفسه. أنت تحوّل من حساب الشركة ثم تؤكد.</p>
      <table>
        <thead><tr><th>#</th><th>المبلغ / Amount</th><th>الحالة / Status</th><th></th></tr></thead>
        <tbody>
          {(withdrawals?.items || []).map((item) => (
            <tr key={item.id}>
              <td>{item.id}</td>
              <td>{money(item.amount_cents)}</td>
              <td><span className="badge">{item.status}</span></td>
              <td>{item.status !== "paid" && <button onClick={() => confirmWithdrawal(item.id)}>تأكيد الدفع / Confirm paid</button>}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <h2>المدفوعات / Payments</h2>
      <table>
        <thead><tr><th>#</th><th>المزود / Provider</th><th>المبلغ / Amount</th><th>الرسوم / Fee</th><th>الحالة / Status</th><th></th></tr></thead>
        <tbody>
          {(revenue?.payments || []).map((payment) => (
            <tr key={payment.id}>
              <td>{payment.id}</td>
              <td>{payment.provider}</td>
              <td>{money(payment.amount_cents, payment.currency)}</td>
              <td>{money(payment.fee_cents, payment.currency)}</td>
              <td><span className="badge">{payment.status}</span></td>
              <td>{payment.status === "confirmed" && <button onClick={() => settle(payment.id)}>تسوية بنكية / Settle</button>}</td>
            </tr>
          ))}
        </tbody>
      </table>

      {message && <p className="success">{message}</p>}
      {error && <p className="error">{error}</p>}
    </Shell>
  );
}
