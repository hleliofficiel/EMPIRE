"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { api, money } from "../../lib/api";
import { LanguageSwitcher, useI18n } from "../../lib/i18n";

export default function StorePage() {
  const { t } = useI18n();
  const [products, setProducts] = useState([]);
  const [error, setError] = useState("");

  useEffect(() => {
    api("/api/store/products")
      .then(setProducts)
      .catch((err) => setError(err.message));
  }, []);

  return (
    <main style={{ maxWidth: 960, margin: "0 auto", padding: "40px 20px" }}>
      <div style={{ maxWidth: 220 }}>
        <LanguageSwitcher />
      </div>
      <h1>{t("store.title")}</h1>
      <p className="subtitle">{t("store.subtitle")}</p>
      {products.length === 0 && !error && <p className="muted">{t("store.empty")}</p>}
      <div className="grid">
        {products.map((product) => (
          <div className="card" key={product.id}>
            <div className="label">{product.name}</div>
            <div className="value">{money(product.price_cents, product.currency)}</div>
            <p className="muted">{product.description}</p>
            {product.delivery_url && (
              <p>
                <a href={product.delivery_url}>{t("store.productPage")}</a>
              </p>
            )}
            <Link className="button" href="/portal">
              {t("store.buy")}
            </Link>
          </div>
        ))}
      </div>
      {error && <p className="error">{error}</p>}
    </main>
  );
}
