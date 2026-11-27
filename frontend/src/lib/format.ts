export function formatPrice(value: number | null | undefined): string {
  return value == null
    ? "Price not recorded"
    : new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(value);
}

export function formatWhen(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime())
    ? ""
    : date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}
