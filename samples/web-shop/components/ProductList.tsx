// React view of the catalog.
import { useEffect, useState } from "react";

type Product = { id: string; name: string; price: number };

const PriceTag = ({ price }: { price: number }) => <span className="price">{price.toFixed(2)}</span>;

export function ProductList({ query }: { query: string }) {
  const [products, setProducts] = useState<Product[]>([]);

  useEffect(() => {
    fetch(`/products?q=${query}`)
      .then((r) => r.json())
      .then(setProducts);
  }, [query]);

  return (
    <ul>
      {products.map((p) => (
        <li key={p.id}>
          {p.name} <PriceTag price={p.price} />
        </li>
      ))}
    </ul>
  );
}
