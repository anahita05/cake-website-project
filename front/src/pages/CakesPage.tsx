import Footer from "../components/footer/Footer";
import ProductGrid from "../components/products/ProductGrid";
import { useApiProducts } from "../hooks/useApiProducts";
import { Link } from "react-router-dom";

export default function CakesPage() {
  const { products, isLoading, error, refetch } = useApiProducts("cakes");

  return (
    <>
      <main className="max-w-6xl mx-auto px-4 pt-8 pb-14 min-h-[65vh]">
        <nav aria-label="Breadcrumb" className="text-sm text-gray-600">
          <Link to="/" className="hover:text-[#B83232]">Home</Link>
          <span className="mx-2" aria-hidden="true">/</span>
          <span aria-current="page">Cakes</span>
        </nav>
        <h1 className="font-serif text-3xl md:text-4xl font-bold text-gray-900 mt-4 mb-6">
          Our Cakes
        </h1>
        {isLoading ? (
          <div role="status" aria-label="Loading cakes" className="h-80 rounded-2xl bg-white/60 animate-pulse" />
        ) : error || !products.length ? (
          <div role="status" className="rounded-2xl bg-white text-center py-12">
            <p>{error || "No cakes available right now."}</p>
            <button onClick={refetch} className="mt-4 rounded-full bg-[#B83232] text-white px-6 py-2">
              {error ? "Try Again" : "Refresh"}
            </button>
          </div>
        ) : (
          <ProductGrid products={products} />
        )}
      </main>
      <Footer />
    </>
  );
}
