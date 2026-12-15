"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Shell from "../../components/Shell";
import { api } from "../../lib/api";

const AGENTS = ["ceo", "research", "strategy", "developer", "product", "marketing", "sales", "support", "finance", "risk"];

export default function TasksPage() {
  const router = useRouter();
  const [tasks, setTasks] = useState([]);
  const [form, setForm] = useState({ title: "", assigned_to: "research", kind: "research_topic", description: "", priority: 5 });
  const [filter, setFilter] = useState("");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  const load = useCallback(async () => {
    try {
      const query = filter ? `?status_filter=${filter}` : "";
      setTasks(await api(`/api/tasks${query}`));
      setError("");
    } catch (err) {
      if (err.status === 401) router.push("/login");
      else setError(err.message);
    }
  }, [router, filter]);

  useEffect(() => {
    load();
  }, [load]);

  async function submit(event) {
    event.preventDefault();
    setError("");
    setMessage("");
    try {
      await api("/api/tasks", {
        method: "POST",
        body: JSON.stringify({ ...form, priority: Number(form.priority) }),
      });
      setForm({ ...form, title: "", description: "" });
      setMessage("تمت إضافة المهمة إلى الطابور. / Task queued.");
      await load();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <Shell>
      <h1>المهام / Tasks</h1>
      <p className="subtitle">طابور المهام مع الأولوية وإعادة المحاولة. / Priority queue with retries.</p>

      <form className="stack" onSubmit={submit}>
        <input placeholder="عنوان المهمة / Task title" value={form.title} onChange={(event) => setForm({ ...form, title: event.target.value })} required minLength={3} />
        <select value={form.assigned_to} onChange={(event) => setForm({ ...form, assigned_to: event.target.value })}>
          {AGENTS.map((agent) => <option key={agent} value={agent}>{agent}</option>)}
        </select>
        <input placeholder="نوع المهمة / Kind" value={form.kind} onChange={(event) => setForm({ ...form, kind: event.target.value })} />
        <textarea placeholder="وصف / Description" rows={3} value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} />
        <input type="number" min="1" max="9" value={form.priority} onChange={(event) => setForm({ ...form, priority: event.target.value })} />
        <button className="primary">إضافة / Add task</button>
      </form>

      <div className="row" style={{ margin: "20px 0 10px" }}>
        <select style={{ maxWidth: 220 }} value={filter} onChange={(event) => setFilter(event.target.value)}>
          <option value="">كل الحالات / All</option>
          {["queued", "running", "blocked", "done", "failed"].map((status) => <option key={status} value={status}>{status}</option>)}
        </select>
        <button onClick={load}>تحديث / Refresh</button>
      </div>

      <table>
        <thead><tr><th>#</th><th>المهمة / Task</th><th>الوكيل / Agent</th><th>الحالة / Status</th><th>المحاولات / Attempts</th><th>الخطأ / Error</th></tr></thead>
        <tbody>
          {tasks.map((task) => (
            <tr key={task.id}>
              <td>{task.id}</td>
              <td>{task.title}<div className="muted mono">{task.kind}</div></td>
              <td>{task.assigned_to}</td>
              <td><span className={`badge ${task.status === "done" ? "good" : task.status === "failed" ? "bad" : "warn"}`}>{task.status}</span></td>
              <td>{task.attempts}/{task.max_attempts}</td>
              <td className="muted">{task.error}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {message && <p className="success">{message}</p>}
      {error && <p className="error">{error}</p>}
    </Shell>
  );
}
