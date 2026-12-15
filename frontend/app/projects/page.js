"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Shell from "../../components/Shell";
import { api, money } from "../../lib/api";
import { useI18n } from "../../lib/i18n";

export default function ProjectsPage() {
  const router = useRouter();
  const { t } = useI18n();
  const [projects, setProjects] = useState([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(null);

  const load = useCallback(async () => {
    try {
      setProjects(await api("/api/projects"));
      setError("");
    } catch (err) {
      if (err.status === 401) router.push("/login");
      else setError(err.message);
    }
  }, [router]);

  useEffect(() => {
    load();
  }, [load]);

  async function act(id, action) {
    setBusy(id);
    setError("");
    try {
      await api(`/api/commands`, {
        method: "POST",
        body: JSON.stringify({
          text: action === "approve" ? `/project_approve ${id}` : `/project_stop ${id}`,
        }),
      });
      await load();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(null);
    }
  }

  return (
    <Shell>
      <h1>{t("proj.title")}</h1>
      <p className="subtitle">{t("proj.subtitle")}</p>
      {projects.length === 0 && <p className="muted">{t("proj.empty")}</p>}
      {projects.length > 0 && (
        <table>
          <thead>
            <tr>
              <th>#</th>
              <th>{t("proj.name")}</th>
              <th>{t("common.status")}</th>
              <th>{t("proj.budget")}</th>
              <th>{t("proj.spent")}</th>
              <th>{t("proj.revenue")}</th>
              <th>{t("common.actions")}</th>
            </tr>
          </thead>
          <tbody>
            {projects.map((project) => (
              <tr key={project.id}>
                <td>{project.id}</td>
                <td>
                  {project.name}
                  <div className="muted mono">{project.slug}</div>
                </td>
                <td>
                  <span className={`badge ${project.status === "live" ? "good" : project.status === "stopped" ? "bad" : "warn"}`}>
                    {project.status}
                  </span>
                  {project.stop_reason && <div className="muted">{project.stop_reason}</div>}
                </td>
                <td>{money(project.budget_cents)}</td>
                <td>{money(project.spent_cents)}</td>
                <td>{money(project.revenue_cents)}</td>
                <td>
                  <div className="row">
                    {project.status === "proposed" && (
                      <button className="primary" disabled={busy === project.id} onClick={() => act(project.id, "approve")}>
                        {t("common.approve")}
                      </button>
                    )}
                    {project.status !== "stopped" && (
                      <button className="danger" disabled={busy === project.id} onClick={() => act(project.id, "stop")}>
                        {t("proj.stop")}
                      </button>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {error && <p className="error">{error}</p>}
    </Shell>
  );
}
