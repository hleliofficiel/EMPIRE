"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { api, money } from "../../lib/api";

export default function StorePage() {
  const [products, setProducts] = useState([]);
  const [error, setError] = useState("");

  useEffect(() => {
    api("/api/store/products")
      .then(setProducts)
      .catch((err) => setError(err.message));
  }, []);

  return (
    <main style={{ maxWidth: 960, margin: "0 auto", padding: "40px 20px" }}>
      <h1>المتجر / Store</h1>
      <p className="subtitle">
        منتجات رقمية منظمة. الشراء عبر بوابة العميل. / Digital products. Buy through the customer portal.
      </p>
      {products.length === 0 && !error && <p className="muted">لا توجد منتجات معروضة بعد. / No products on sale yet.</p>}
      <div className="grid">
        {products.map((product) => (
          <div className="card" key={product.id}>
            <div className="label">{product.name}</div>
            <div className="value">{money(product.price_cents, product.currency)}</div>
            <p className="muted">{product.description}</p>
            {product.delivery_url && <p><a href={product.delivery_url}>صفحة المنتج / Product page</a></p>}
            <Link className="button" href="/portal">شراء / Buy</Link>
          </div>
        ))}
      </div>
      {error && <p className="error">{error}</p>}
    </main>
  );
}
