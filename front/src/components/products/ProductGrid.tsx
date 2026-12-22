import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { FiChevronLeft, FiChevronRight } from "react-icons/fi";
import type { Product } from "../../types/product";
import ProductCard from "./ui/ProductCard";

const PAGE_SIZE = 10;
const control = "grid place-items-center size-10 rounded-full font-semibold text-sm transition-colors";
const idle = "bg-white text-[#B83232] hover:bg-red-100";

export default function ProductGrid({ products }: { products: Product[] }) {
  const [params] = useSearchParams();
  const [liked, setLiked] = useState<Record<string, boolean>>({});
  const pages = Math.ceil(products.length / PAGE_SIZE);
  const requested = Number(params.get("page"));
  const page = Number.isSafeInteger(requested) && requested > 0 && requested <= pages ? requested : 1;
  const start = (page - 1) * PAGE_SIZE;
  const visible = products.slice(start, start + PAGE_SIZE);

  useEffect(() => {
    window.scrollTo(0, 0);
  }, [page]);

  return (
    <>
      <p className="text-sm text-gray-600 mb-4" aria-live="polite">
        Showing {start + 1}–{start + visible.length} of {products.length}
      </p>
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3 md:gap-5">
        {visible.map(product => (
          <ProductCard
            key={product.id}
            product={product}
            liked={!!liked[product.id]}
            onToggleLike={() => setLiked(prev => ({ ...prev, [product.id]: !prev[product.id] }))}
          />
        ))}
      </div>
      {pages > 1 && (
        <nav aria-label="Product pages" className="flex flex-wrap justify-center gap-2 mt-10">
          {page > 1 && (
            <Link aria-label="Previous page" to={`?page=${page - 1}`} className={`${control} ${idle}`}>
              <FiChevronLeft />
            </Link>
          )}
          {Array.from({ length: pages }, (_, index) => {
            const n = index + 1;
            return (
              <Link key={n} to={`?page=${n}`} aria-label={`Page ${n}`}
                aria-current={page === n ? "page" : undefined}
                className={`${control} ${page === n ? "bg-[#B83232] text-white" : idle}`}>
                {n}
              </Link>
            );
          })}
          {page < pages && (
            <Link aria-label="Next page" to={`?page=${page + 1}`} className={`${control} ${idle}`}>
              <FiChevronRight />
            </Link>
          )}
        </nav>
      )}
    </>
  );
}
