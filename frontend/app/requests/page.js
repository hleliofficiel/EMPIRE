"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Shell from "../../components/Shell";
import { api, money } from "../../lib/api";

export default function RequestsPage() {
  const router = useRouter();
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
      <h1>طلبات المالك / Owner requests</h1>
      <p className="subtitle">الوكلاء يطلبون تدخلك فقط عند الحاجة إلى هوية أو حساب دفع أو موافقة قانونية.</p>

      {requests.length === 0 && <p className="muted">لا توجد طلبات. / No requests.</p>}
      {requests.map((request) => (
        <div className="card" key={request.id} style={{ marginBottom: 12 }}>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <strong>{request.service}</strong>
            <span className={`badge ${request.status === "pending" ? "warn" : request.status === "completed" ? "good" : "bad"}`}>{request.status}</span>
          </div>
          <p className="muted mono">{request.reference} · {request.requested_by}</p>
          <p><strong>السبب / Reason:</strong> {request.reason}</p>
          <p><strong>المطلوب / Required action:</strong> {request.required_action}</p>
          <p><strong>البدائل / Alternatives:</strong> {(request.alternatives || []).join(" · ") || "none"}</p>
          <p><strong>الفائدة المتوقعة / Expected benefit:</strong> {request.expected_benefit}</p>
          <p className="muted">تكلفة تقديرية / Estimated cost: {money(request.estimated_cost_cents)}</p>
          {request.status === "pending" && (
            <div className="row">
              <button className="primary" onClick={() => resolve(request.reference, true)}>تم / Approve</button>
              <button className="danger" onClick={() => resolve(request.reference, false)}>رفض / Reject</button>
            </div>
          )}
        </div>
      ))}

      <h2>تغطية الخدمات / Service coverage</h2>
      {services && (
        <table>
          <thead><tr><th>الخدمة / Service</th><th>الحالة / Status</th></tr></thead>
          <tbody>
            {Object.entries(services.coverage).map(([name, ready]) => (
              <tr key={name}>
                <td>{name}</td>
                <td><span className={`badge ${ready ? "good" : "bad"}`}>{ready ? "مغطى / covered" : "ناقص / missing"}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {services && services.requirements.length > 0 && (
        <>
          <h2>متطلبات الخدمات / Service requirements</h2>
          <table>
            <thead><tr><th>#</th><th>الخدمة / Service</th><th>الفئة / Category</th><th>التكلفة / Cost</th><th>الحالة / Status</th></tr></thead>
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

      <h2>التحسين الذاتي / Self-improvement</h2>
      {improvements.length === 0 && <p className="muted">لا توجد مقترحات بعد. / No proposals yet.</p>}
      {improvements.length > 0 && (
        <table>
          <thead><tr><th>#</th><th>المقترح / Proposal</th><th>المجال / Area</th><th>الحالة / Status</th></tr></thead>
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
