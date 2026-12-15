"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Shell from "../components/Shell";
import { api, money } from "../lib/api";

function Card({ label, value, hint }) {
  return (
    <div className="card">
      <div className="label">{label}</div>
      <div className="value">{value}</div>
      {hint && <div className="hint">{hint}</div>}
    </div>
  );
}

export default function Dashboard() {
  const router = useRouter();
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setData(await api("/api/dashboard/summary"));
      setError("");
    } catch (err) {
      if (err.status === 401) router.push("/login");
      else setError(err.message);
    }
  }, [router]);

  useEffect(() => {
    load();
    const timer = setInterval(load, 30000);
    return () => clearInterval(timer);
  }, [load]);

  async function toggle(pause) {
    setBusy(true);
    try {
      await api(pause ? "/api/pause" : "/api/resume", { method: "POST" });
      await load();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  if (!data) {
    return (
      <Shell>
        <h1>لوحة التحكم</h1>
        <p className="subtitle">{error || "جارٍ التحميل… / Loading…"}</p>
      </Shell>
    );
  }

  const f = data.finance;
  const status = data.status;

  return (
    <Shell>
      <h1>لوحة التحكم</h1>
      <p className="subtitle">
        {data.status.company} — {status.paused ? "متوقف مؤقتاً / paused" : "يعمل / running"}
      </p>
      <div className="row" style={{ marginBottom: 18 }}>
        <button className="primary" disabled={busy} onClick={() => toggle(true)}>
          إيقاف مؤقت / Pause
        </button>
        <button disabled={busy} onClick={() => toggle(false)}>
          استئناف / Resume
        </button>
        <span className={`badge ${data.audit.ok ? "good" : "bad"}`}>
          سجل التدقيق / Audit: {data.audit.ok ? "سليم" : "مكسور"}
        </span>
      </div>

      <div className="grid">
        <Card label="صافي الربح / Net profit" value={money(f.net_profit_cents, f.currency)} />
        <Card label="الإيرادات المؤكدة / Confirmed revenue" value={money(f.gross_revenue_cents, f.currency)} />
        <Card label="المصروفات / Expenses" value={money(f.operating_expenses_cents + f.infrastructure_cents, f.currency)} />
        <Card label="تكلفة الذكاء الاصطناعي / AI cost" value={money(f.ai_costs_cents, f.currency)} />
        <Card label="النقد المتاح / Available cash" value={money(f.available_cash_cents, f.currency)} hint={`الاحتياطي / reserve ${money(f.reserved_cents, f.currency)}`} />
        <Card label="قابل للسحب / Distributable to owner" value={money(f.distributable_to_owner_cents, f.currency)} />
        <Card label="الوكلاء النشطون / Active agents" value={`${status.agents_active}/${status.agents_total}`} />
        <Card label="المشاريع الحية / Live projects" value={status.projects.live} hint={`${status.projects.total} إجمالي / total`} />
        <Card label="الفرص / Opportunities" value={status.opportunities.total} hint={`${status.opportunities.selected} مختارة / selected`} />
        <Card label="العملاء / Customers" value={data.counts.customers} />
        <Card label="المبيعات المدفوعة / Paid orders" value={data.counts.paid_orders} />
        <Card label="طلبات المالك / Owner requests" value={data.counts.owner_requests_pending} />
      </div>

      <h2>الوكلاء / Agents</h2>
      <table>
        <thead>
          <tr>
            <th>الوكيل / Agent</th>
            <th>الحالة / Status</th>
            <th>مكتمل / Done</th>
            <th>فشل / Failed</th>
            <th>الأداء / Score</th>
          </tr>
        </thead>
        <tbody>
          {data.agents.map((agent) => (
            <tr key={agent.slug}>
              <td>
                {agent.name} <span className="muted mono">{agent.slug}</span>
              </td>
              <td>
                <span className={`badge ${agent.status === "active" ? "good" : "warn"}`}>{agent.status}</span>
              </td>
              <td>{agent.tasks_completed}</td>
              <td>{agent.tasks_failed}</td>
              <td>{agent.performance_score}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <h2>آخر المهام / Recent tasks</h2>
      <table>
        <thead>
          <tr>
            <th>#</th>
            <th>المهمة / Task</th>
            <th>الوكيل / Agent</th>
            <th>الحالة / Status</th>
            <th>الأولوية / Priority</th>
          </tr>
        </thead>
        <tbody>
          {data.recent_tasks.map((task) => (
            <tr key={task.id}>
              <td>{task.id}</td>
              <td>{task.title}</td>
              <td>{task.agent}</td>
              <td>
                <span className={`badge ${task.status === "done" ? "good" : task.status === "failed" ? "bad" : "warn"}`}>
                  {task.status}
                </span>
              </td>
              <td>{task.priority}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <h2>آخر رسائل الوكلاء / Agent messages</h2>
      <table>
        <thead>
          <tr>
            <th>من / From</th>
            <th>إلى / To</th>
            <th>النوع / Kind</th>
            <th>النص / Content</th>
          </tr>
        </thead>
        <tbody>
          {data.recent_messages.map((message, index) => (
            <tr key={index}>
              <td>{message.sender}</td>
              <td>{message.recipient}</td>
              <td>{message.kind}</td>
              <td className="muted">{message.content}</td>
            </tr>
          ))}
        </tbody>
      </table>

      {error && <p className="error">{error}</p>}
    </Shell>
  );
}
