"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Shell from "../components/Shell";
import { api, money } from "../lib/api";
import { useI18n } from "../lib/i18n";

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
  const { t } = useI18n();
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
        <h1>{t("dash.title")}</h1>
        <p className="subtitle">{error || t("common.loading")}</p>
      </Shell>
    );
  }

  const f = data.finance;
  const status = data.status;

  return (
    <Shell>
      <h1>{t("dash.title")}</h1>
      <p className="subtitle">
        {data.status.company} — {status.paused ? t("dash.paused") : t("dash.running")}
      </p>
      <div className="row" style={{ marginBottom: 18 }}>
        <button className="primary" disabled={busy} onClick={() => toggle(true)}>
          {t("dash.pause")}
        </button>
        <button disabled={busy} onClick={() => toggle(false)}>
          {t("dash.resume")}
        </button>
        <span className={`badge ${data.audit.ok ? "good" : "bad"}`}>
          {t("dash.audit")}: {data.audit.ok ? t("dash.auditOk") : t("dash.auditBroken")}
        </span>
      </div>

      <div className="grid">
        <Card label={t("dash.netProfit")} value={money(f.net_profit_cents, f.currency)} />
        <Card label={t("dash.confirmedRevenue")} value={money(f.gross_revenue_cents, f.currency)} />
        <Card label={t("dash.expenses")} value={money(f.operating_expenses_cents + f.infrastructure_cents, f.currency)} />
        <Card label={t("dash.aiCost")} value={money(f.ai_costs_cents, f.currency)} />
        <Card label={t("dash.availableCash")} value={money(f.available_cash_cents, f.currency)} hint={`${t("dash.reserve")} ${money(f.reserved_cents, f.currency)}`} />
        <Card label={t("dash.distributable")} value={money(f.distributable_to_owner_cents, f.currency)} />
        <Card label={t("dash.activeAgents")} value={`${status.agents_active}/${status.agents_total}`} />
        <Card label={t("dash.liveProjects")} value={status.projects.live} hint={`${status.projects.total} ${t("dash.total")}`} />
        <Card label={t("dash.opportunities")} value={status.opportunities.total} hint={`${status.opportunities.selected} ${t("dash.selected")}`} />
        <Card label={t("dash.customers")} value={data.counts.customers} />
        <Card label={t("dash.paidOrders")} value={data.counts.paid_orders} />
        <Card label={t("dash.ownerRequests")} value={data.counts.owner_requests_pending} />
      </div>

      <h2>{t("dash.agents")}</h2>
      <table>
        <thead>
          <tr>
            <th>{t("common.agent")}</th>
            <th>{t("common.status")}</th>
            <th>{t("dash.done")}</th>
            <th>{t("dash.failed")}</th>
            <th>{t("dash.score")}</th>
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

      <h2>{t("dash.recentTasks")}</h2>
      <table>
        <thead>
          <tr>
            <th>#</th>
            <th>{t("common.task")}</th>
            <th>{t("common.agent")}</th>
            <th>{t("common.status")}</th>
            <th>{t("dash.priority")}</th>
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

      <h2>{t("dash.agentMessages")}</h2>
      <table>
        <thead>
          <tr>
            <th>{t("dash.from")}</th>
            <th>{t("dash.to")}</th>
            <th>{t("dash.kind")}</th>
            <th>{t("dash.content")}</th>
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
