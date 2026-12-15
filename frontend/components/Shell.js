"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { clearToken } from "../lib/api";

const LINKS = [
  ["/", "نظرة عامة", "Overview"],
  ["/projects", "المشاريع", "Projects"],
  ["/finance", "المالية", "Finance"],
  ["/tasks", "المهام", "Tasks"],
  ["/requests", "طلبات المالك", "Owner requests"],
  ["/store", "المتجر", "Store"],
  ["/portal", "بوابة العميل", "Customer portal"],
];

export default function Shell({ children }) {
  const router = useRouter();

  function logout() {
    clearToken();
    router.push("/login");
  }

  return (
    <div className="layout">
      <aside className="sidebar">
        <div className="brand">
          AUTONOMOUS AI EMPIRE
          <small>منظمة رقمية ذاتية التشغيل</small>
        </div>
        <nav className="nav">
          {LINKS.map(([href, ar, en]) => (
            <Link key={href} href={href}>
              {ar}
              <span>{en}</span>
            </Link>
          ))}
        </nav>
        <div style={{ marginTop: 20 }}>
          <button onClick={logout}>خروج / Log out</button>
        </div>
      </aside>
      <main className="content">{children}</main>
    </div>
  );
}
