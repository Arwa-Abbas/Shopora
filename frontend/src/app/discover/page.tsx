"use client";

import { useEffect, useMemo, useState, type FormEvent } from "react";

import { SaveButton } from "@/components/save-button";

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

type ProductImage = { thumb_url: string | null; large_url: string | null; hi_res_url: string | null };
type Product = {
  parent_asin: string; title: string; main_category: string | null; store: string | null;
  historical_price: number | null; average_rating: number | null; rating_number: number | null;
  source: string; images: ProductImage[];
};
type ProductDetail = Product & { description: string | null; features: string[]; categories: string[]; details: Record<string, unknown> };
type Review = { id: string; rating: number; title: string | null; body: string | null; helpful_vote: number; verified_purchase: boolean | null; review_timestamp: string | null };
type CatalogPage = { items: Product[]; total: number; page: number; page_size: number; total_pages: number; query: string; sort: string };
type FilterOption = { value: string; count: number };
type CatalogFilters = { categories: FilterOption[]; stores: FilterOption[]; price_min: number | null; price_max: number | null; rating_min: number | null; rating_max: number | null };
type SearchState = { query: string; category: string; store: string; minPrice: string; maxPrice: string; minRating: string; sort: string; page: number };

const initialSearch: SearchState = { query: "", category: "", store: "", minPrice: "", maxPrice: "", minRating: "", sort: "relevance", page: 1 };

function Icon({ name }: { name: "search" | "filter" | "close" | "arrow" | "bag" | "star" }) {
  const paths = {
    search: <><circle cx="11" cy="11" r="6"/><path d="m16 16 4 4"/></>,
    filter: <path d="M4 6h16M7 12h10M10 18h4"/>,
    close: <path d="m6 6 12 12M18 6 6 18"/>,
    arrow: <path d="M5 12h14m-5-5 5 5-5 5"/>,
    bag: <><path d="M5 8h14l-1 12H6Z"/><path d="M9 8a3 3 0 0 1 6 0"/></>,
    star: <path d="m12 3 2.7 5.5 6.1.9-4.4 4.3 1 6.1-5.4-2.9-5.4 2.9 1-6.1-4.4-4.3 6.1-.9Z"/>,
  };
  return <svg className="catalog-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name]}</svg>;
}

function imageUrl(product: Product) {
  const image = product.images[0];
  return image?.large_url ?? image?.hi_res_url ?? image?.thumb_url ?? null;
}

function formatPrice(value: number | null) {
  return value == null ? "Not recorded" : new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(value);
}

function formatRating(value: number | null) { return value == null ? "Unrated" : Number(value).toFixed(1); }

export default function DiscoverPage() {
  const [draft, setDraft] = useState("");
  const [search, setSearch] = useState<SearchState>(initialSearch);
  const [catalog, setCatalog] = useState<CatalogPage | null>(null);
  const [filters, setFilters] = useState<CatalogFilters | null>(null);
  const [loading, setLoading] = useState(true);
  const [requestVersion, setRequestVersion] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [filterOpen, setFilterOpen] = useState(false);
  const [selectedAsin, setSelectedAsin] = useState<string | null>(null);
  const [detail, setDetail] = useState<ProductDetail | null>(null);
  const [reviews, setReviews] = useState<Review[]>([]);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);

  const queryString = useMemo(() => {
    const params = new URLSearchParams({ page: String(search.page), page_size: "24", sort: search.sort });
    if (search.query) params.set("q", search.query);
    if (search.category) params.set("category", search.category);
    if (search.store) params.set("store", search.store);
    if (search.minPrice) params.set("min_price", search.minPrice);
    if (search.maxPrice) params.set("max_price", search.maxPrice);
    if (search.minRating) params.set("min_rating", search.minRating);
    return params.toString();
  }, [search]);

  useEffect(() => {
    const controller = new AbortController();
    fetch(`${apiBase}/api/catalog/filters`, { signal: controller.signal })
      .then((response) => { if (!response.ok) throw new Error(); return response.json() as Promise<CatalogFilters>; })
      .then(setFilters).catch(() => undefined);
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    fetch(`${apiBase}/api/catalog/products?${queryString}`, { signal: controller.signal, cache: "no-store" })
      .then((response) => { if (!response.ok) throw new Error(`Catalog request failed (${response.status})`); return response.json() as Promise<CatalogPage>; })
      .then(setCatalog)
      .catch((reason: unknown) => { if (!(reason instanceof DOMException && reason.name === "AbortError")) setError("The catalog service is unavailable. Check that the API and PostgreSQL are running."); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [queryString, requestVersion]);

  useEffect(() => {
    if (!selectedAsin) return;
    const controller = new AbortController();
    Promise.all([
      fetch(`${apiBase}/api/catalog/products/${selectedAsin}`, { signal: controller.signal }).then((response) => { if (!response.ok) throw new Error(); return response.json() as Promise<ProductDetail>; }),
      fetch(`${apiBase}/api/catalog/products/${selectedAsin}/reviews?page_size=5`, { signal: controller.signal }).then((response) => { if (!response.ok) throw new Error(); return response.json() as Promise<{ items: Review[] }>; }),
    ]).then(([product, reviewPage]) => { setDetail(product); setReviews(reviewPage.items); })
      .catch((reason: unknown) => { if (!(reason instanceof DOMException && reason.name === "AbortError")) setDetailError("Product details could not be loaded."); })
      .finally(() => { if (!controller.signal.aborted) setDetailLoading(false); });
    return () => controller.abort();
  }, [selectedAsin]);

  function beginCatalogRequest() { setLoading(true); setError(null); setRequestVersion((version) => version + 1); }
  function submitSearch(event: FormEvent) { event.preventDefault(); beginCatalogRequest(); setSearch((current) => ({ ...current, query: draft.trim(), page: 1 })); }
  function updateFilter(key: keyof SearchState, value: string | number) { beginCatalogRequest(); setSearch((current) => ({ ...current, [key]: value, page: key === "page" ? Number(value) : 1 })); }
  function clearFilters() { beginCatalogRequest(); setDraft(""); setSearch(initialSearch); }
  function openProduct(parentAsin: string) { setDetail(null); setReviews([]); setDetailError(null); setDetailLoading(true); setSelectedAsin(parentAsin); }
  function closeProduct() { setSelectedAsin(null); setDetail(null); setReviews([]); setDetailError(null); setDetailLoading(false); }
  const activeFilters = [search.category, search.store, search.minPrice, search.maxPrice, search.minRating].filter(Boolean).length;

  return <div className="discover-page">
    <section className="discover-hero"><div><span className="section-overline">CURATED FROM THE CATALOG</span><h2>Discover something worth wearing.</h2><p>Search real catalog records, narrow the details that matter, and inspect the evidence before you decide.</p></div><div className="catalog-source"><span>DATA SOURCE</span><strong>Amazon Fashion 2023</strong><small>Prices are historical observations</small></div></section>
    <section className="catalog-toolbar" aria-label="Catalog search"><form className="catalog-search" onSubmit={submitSearch}><Icon name="search"/><input value={draft} onChange={(event) => setDraft(event.target.value)} placeholder="Search products, styles, features or brands" aria-label="Search the fashion catalog"/><button type="submit">Search</button></form><button className={`filter-toggle ${filterOpen ? "active" : ""}`} onClick={() => setFilterOpen(!filterOpen)} aria-expanded={filterOpen}><Icon name="filter"/> Filters {activeFilters > 0 && <span>{activeFilters}</span>}</button></section>
    <div className={`catalog-layout ${filterOpen ? "filters-visible" : ""}`}>
      <aside className="catalog-filters" aria-label="Product filters"><div className="filter-heading"><div><span className="panel-overline">REFINE RESULTS</span><h3>Filters</h3></div>{activeFilters > 0 && <button onClick={clearFilters}>Clear all</button>}</div><label>Category<select value={search.category} onChange={(event) => updateFilter("category", event.target.value)}><option value="">All categories</option>{filters?.categories.map((option) => <option key={option.value} value={option.value}>{option.value} ({option.count})</option>)}</select></label><label>Brand or store<select value={search.store} onChange={(event) => updateFilter("store", event.target.value)}><option value="">All brands</option>{filters?.stores.map((option) => <option key={option.value} value={option.value}>{option.value} ({option.count})</option>)}</select></label><fieldset><legend>Historical price</legend><div className="price-range"><label><span>Minimum</span><input type="number" min="0" placeholder={filters?.price_min == null ? "$0" : `$${Math.floor(filters.price_min)}`} value={search.minPrice} onChange={(event) => updateFilter("minPrice", event.target.value)}/></label><label><span>Maximum</span><input type="number" min="0" placeholder={filters?.price_max == null ? "Any" : `$${Math.ceil(filters.price_max)}`} value={search.maxPrice} onChange={(event) => updateFilter("maxPrice", event.target.value)}/></label></div></fieldset><label>Minimum rating<select value={search.minRating} onChange={(event) => updateFilter("minRating", event.target.value)}><option value="">Any rating</option><option value="4.5">4.5 and above</option><option value="4">4.0 and above</option><option value="3">3.0 and above</option></select></label><p className="filter-note">Filters only use recorded dataset fields. Missing values are never estimated.</p></aside>
      <main className="catalog-results"><div className="results-heading"><div><span className="panel-overline">{search.query ? `RESULTS FOR “${search.query}”` : "FASHION CATALOG"}</span><h3>{loading ? "Searching catalog..." : `${catalog?.total ?? 0} products`}</h3></div><label>Sort by<select value={search.sort} onChange={(event) => updateFilter("sort", event.target.value)}><option value="relevance">Most relevant</option><option value="rating">Highest rated</option><option value="reviews">Most reviewed</option><option value="price_asc">Price: low to high</option><option value="price_desc">Price: high to low</option></select></label></div>
        {error ? <div className="catalog-state error-state"><div className="state-icon">!</div><h3>Catalog unavailable</h3><p>{error}</p><button onClick={() => { beginCatalogRequest(); setSearch((current) => ({ ...current })); }}>Try again</button></div> : loading ? <div className="product-grid" aria-label="Loading products">{Array.from({ length: 8 }, (_, index) => <div className="product-card skeleton-card" key={index}><div/><span/><strong/><span/></div>)}</div> : catalog && catalog.items.length > 0 ? <div className="product-grid">{catalog.items.map((product) => {
          const image = imageUrl(product);
          return <article className="product-card" key={product.parent_asin}><button className="product-image" onClick={() => openProduct(product.parent_asin)} aria-label={`View ${product.title}`} style={image ? { backgroundImage: `url("${image.replaceAll('"', '%22')}")` } : undefined}>{!image && <span><Icon name="bag"/>Image unavailable</span>}<span className="source-chip">{product.source === "demo" ? "Demo" : "Dataset"}</span></button><div className="product-card-body"><span className="product-category">{product.main_category ?? "Fashion"}</span><h4><button onClick={() => openProduct(product.parent_asin)}>{product.title}</button></h4><p className="product-store">{product.store ?? "Brand not recorded"}</p><SaveButton asin={product.parent_asin} /><div className="product-meta"><span className="product-rating"><Icon name="star"/>{formatRating(product.average_rating)} <small>({product.rating_number?.toLocaleString() ?? 0})</small></span><span><small>Historical price</small><strong>{formatPrice(product.historical_price)}</strong></span></div><button className="view-product" onClick={() => openProduct(product.parent_asin)}>View details <Icon name="arrow"/></button></div></article>;
        })}</div> : <div className="catalog-state"><div className="state-icon"><Icon name="search"/></div><h3>No matching products</h3><p>Try a broader search or clear one of your filters.</p><button onClick={clearFilters}>Clear search and filters</button></div>}
        {catalog && catalog.total_pages > 1 && <nav className="catalog-pagination" aria-label="Catalog pages"><button disabled={catalog.page <= 1} onClick={() => updateFilter("page", catalog.page - 1)}>← Previous</button><span>Page <strong>{catalog.page}</strong> of {catalog.total_pages}</span><button disabled={catalog.page >= catalog.total_pages} onClick={() => updateFilter("page", catalog.page + 1)}>Next →</button></nav>}
      </main>
    </div>
    {selectedAsin && <div className="detail-layer"><button className="detail-backdrop" onClick={closeProduct} aria-label="Close product details"/><aside className="product-detail" aria-label="Product details" aria-live="polite"><div className="detail-topbar"><div><span className="panel-overline">PRODUCT RECORD</span><strong>{selectedAsin}</strong></div><button onClick={closeProduct} aria-label="Close product details"><Icon name="close"/></button></div>{detailLoading ? <div className="detail-loading"><span/><span/><span/></div> : detailError ? <div className="catalog-state error-state"><h3>Couldn’t load details</h3><p>{detailError}</p></div> : detail && <div className="detail-scroll"><div className="detail-image" style={imageUrl(detail) ? { backgroundImage: `url("${imageUrl(detail)!.replaceAll('"', '%22')}")` } : undefined}>{!imageUrl(detail) && <Icon name="bag"/>}</div><div className="detail-content"><span className="product-category">{detail.main_category ?? "Fashion"}</span><h2>{detail.title}</h2><p className="detail-store">{detail.store ?? "Brand not recorded"}</p><div className="detail-facts"><div><span>RATING</span><strong>{formatRating(detail.average_rating)} / 5</strong><small>{detail.rating_number?.toLocaleString() ?? 0} recorded ratings</small></div><div><span>HISTORICAL PRICE</span><strong>{formatPrice(detail.historical_price)}</strong><small>Not a live offer</small></div></div>{detail.description && <section><h3>About this item</h3><p>{detail.description}</p></section>}{detail.features.length > 0 && <section><h3>Recorded features</h3><ul>{detail.features.slice(0, 8).map((feature, index) => <li key={`${feature}-${index}`}>{feature}</li>)}</ul></section>}<section className="reviews-section"><div className="reviews-title"><div><span className="panel-overline">CUSTOMER EVIDENCE</span><h3>Recent reviews</h3></div></div>{reviews.length > 0 ? reviews.map((review) => <article className="review-card" key={review.id}><div><strong>{review.title ?? `${formatRating(review.rating)} star review`}</strong><span><Icon name="star"/> {formatRating(review.rating)} {review.verified_purchase && "· Verified purchase"}</span></div>{review.body && <p>{review.body}</p>}<small>{review.helpful_vote > 0 ? `${review.helpful_vote} people found this helpful` : "No helpful votes recorded"}</small></article>) : <p className="no-reviews">No linked reviews are available for this product.</p>}</section></div></div>}</aside></div>}
  </div>;
}
