"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { api, setToken } from "../../lib/api";

export default function LoginPage() {
  const router = useRouter();
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const data = await api("/api/auth/owner/login", {
        method: "POST",
        body: JSON.stringify({ password }),
      });
      setToken(data.access_token);
      router.push("/");
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main style={{ maxWidth: 420, margin: "12vh auto", padding: 24 }}>
      <h1>AUTONOMOUS AI EMPIRE</h1>
      <p className="subtitle">دخول المالك / Owner sign in</p>
      <form className="stack" onSubmit={submit}>
        <label>
          كلمة المرور / Password
          <input
            type="password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            autoComplete="current-password"
            required
          />
        </label>
        <button className="primary" disabled={busy}>
          {busy ? "..." : "دخول / Sign in"}
        </button>
        {error && <p className="error">{error}</p>}
      </form>
      <p className="muted" style={{ marginTop: 18 }}>
        كلمة المرور تأتي من <span className="mono">OWNER_PASSWORD</span> في ملف .env.
      </p>
    </main>
  );
}
