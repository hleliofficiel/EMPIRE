"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { clearToken } from "../lib/api";
import { LanguageSwitcher, useI18n } from "../lib/i18n";

const LINKS = [
  ["/", "overview"],
  ["/projects", "projects"],
  ["/finance", "finance"],
  ["/tasks", "tasks"],
  ["/requests", "requests"],
  ["/store", "store"],
  ["/portal", "portal"],
];

export default function Shell({ children }) {
  const router = useRouter();
  const { t } = useI18n();

  function logout() {
    clearToken();
    router.push("/login");
  }

  return (
    <div className="layout">
      <aside className="sidebar">
        <div className="brand">
          AUTONOMOUS AI EMPIRE
          <small>{t("brand.sub")}</small>
        </div>
        <nav className="nav">
          {LINKS.map(([href, key]) => (
            <Link key={href} href={href}>
              {t(`nav.${key}`)}
            </Link>
          ))}
        </nav>
        <div style={{ marginTop: 20 }}>
          <LanguageSwitcher />
        </div>
        <div style={{ marginTop: 12 }}>
          <button onClick={logout} style={{ width: "100%" }}>
            {t("common.logout")}
          </button>
        </div>
      </aside>
      <main className="content">{children}</main>
    </div>
  );
}
