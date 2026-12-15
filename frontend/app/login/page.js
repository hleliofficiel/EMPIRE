"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { api, setToken } from "../../lib/api";
import { LanguageSwitcher, useI18n } from "../../lib/i18n";

export default function LoginPage() {
  const router = useRouter();
  const { t } = useI18n();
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
      <p className="subtitle">{t("login.title")}</p>
      <form className="stack" onSubmit={submit}>
        <label>
          {t("login.password")}
          <input
            type="password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            autoComplete="current-password"
            required
          />
        </label>
        <button className="primary" disabled={busy}>
          {busy ? "..." : t("login.signin")}
        </button>
        {error && <p className="error">{error}</p>}
      </form>
      <p className="muted" style={{ marginTop: 18 }}>
        {t("login.hintBefore")} <span className="mono">OWNER_PASSWORD</span> {t("login.hintAfter")}
      </p>
      <div style={{ marginTop: 8 }}>
        <LanguageSwitcher />
      </div>
    </main>
  );
}
