"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Shell from "../../components/Shell";
import { api, money } from "../../lib/api";
import { useI18n } from "../../lib/i18n";

export default function RequestsPage() {
  const router = useRouter();
  const { t } = useI18n();
  const [requests, setRequests] = useState([]);
  const [services, setServices] = useState(null);
  const [improvements, setImprovements] = useState([]);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const [requestData, serviceData, improvementData] = await Promise.all([
        api("/api/owner-requests"),
        api("/api/services"),
        api("/api/improvements"),
      ]);
      setRequests(requestData);
      setServices(serviceData);
      setImprovements(improvementData);
      setError("");
    } catch (err) {
      if (err.status === 401) router.push("/login");
      else setError(err.message);
    }
  }, [router]);

  useEffect(() => {
    load();
  }, [load]);

  async function resolve(reference, approve) {
    try {
      await api(`/api/owner-requests/${reference}/resolve`, {
        method: "POST",
        body: JSON.stringify({ approve, note: approve ? "approved in dashboard" : "rejected in dashboard" }),
      });
      await load();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <Shell>
      <h1>{t("req.title")}</h1>
      <p className="subtitle">{t("req.subtitle")}</p>

      {requests.length === 0 && <p className="muted">{t("req.empty")}</p>}
      {requests.map((request) => (
        <div className="card" key={request.id} style={{ marginBottom: 12 }}>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <strong>{request.service}</strong>
            <span className={`badge ${request.status === "pending" ? "warn" : request.status === "completed" ? "good" : "bad"}`}>{request.status}</span>
          </div>
          <p className="muted mono">{request.reference} · {request.requested_by}</p>
          <p><strong>{t("req.reason")}</strong> {request.reason}</p>
          <p><strong>{t("req.requiredAction")}</strong> {request.required_action}</p>
          <p><strong>{t("req.alternatives")}</strong> {(request.alternatives || []).join(" · ") || t("req.none")}</p>
          <p><strong>{t("req.expectedBenefit")}</strong> {request.expected_benefit}</p>
          <p className="muted">{t("req.estimatedCost")} {money(request.estimated_cost_cents)}</p>
          {request.status === "pending" && (
            <div className="row">
              <button className="primary" onClick={() => resolve(request.reference, true)}>{t("common.approve")}</button>
              <button className="danger" onClick={() => resolve(request.reference, false)}>{t("common.reject")}</button>
            </div>
          )}
        </div>
      ))}

      <h2>{t("req.serviceCoverage")}</h2>
      {services && (
        <table>
          <thead><tr><th>{t("req.service")}</th><th>{t("common.status")}</th></tr></thead>
          <tbody>
            {Object.entries(services.coverage).map(([name, ready]) => (
              <tr key={name}>
                <td>{name}</td>
                <td><span className={`badge ${ready ? "good" : "bad"}`}>{ready ? t("req.covered") : t("req.missing")}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {services && services.requirements.length > 0 && (
        <>
          <h2>{t("req.serviceRequirements")}</h2>
          <table>
            <thead><tr><th>#</th><th>{t("req.service")}</th><th>{t("req.category")}</th><th>{t("req.cost")}</th><th>{t("common.status")}</th></tr></thead>
            <tbody>
              {services.requirements.map((item) => (
                <tr key={item.id}>
                  <td>{item.id}</td>
                  <td>{item.name}<div className="muted">{item.why_needed}</div></td>
                  <td>{item.category}</td>
                  <td>{money(item.estimated_cost_cents)}</td>
                  <td><span className="badge">{item.status}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}

      <h2>{t("req.improvements")}</h2>
      {improvements.length === 0 && <p className="muted">{t("req.noProposals")}</p>}
      {improvements.length > 0 && (
        <table>
          <thead><tr><th>#</th><th>{t("req.proposal")}</th><th>{t("req.area")}</th><th>{t("common.status")}</th></tr></thead>
          <tbody>
            {improvements.map((item) => (
              <tr key={item.id}>
                <td>{item.id}</td>
                <td>{item.title}<div className="muted">{item.proposal}</div></td>
                <td>{item.area}</td>
                <td><span className="badge">{item.status}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {error && <p className="error">{error}</p>}
    </Shell>
  );
}
