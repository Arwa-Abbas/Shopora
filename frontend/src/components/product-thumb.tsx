export function ProductThumb({ url, title, className = "" }: { url?: string | null; title: string; className?: string }) {
  return (
    <div
      className={`product-thumb ${className}`}
      style={url ? { backgroundImage: `url("${url.replaceAll('"', "%22")}")` } : undefined}
      role="img"
      aria-label={title}
    >
      {!url && <span aria-hidden="true">🛍</span>}
    </div>
  );
}
