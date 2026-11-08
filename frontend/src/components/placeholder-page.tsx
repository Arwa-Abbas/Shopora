import Link from "next/link";

export function PlaceholderPage({ title, phase, description }: { title: string; phase: number; description: string }) {
  return (
    <div className="mx-auto max-w-4xl">
      <p className="text-xs font-semibold uppercase tracking-[0.2em] text-moss">Planned for Phase {phase}</p>
      <h1 className="mt-3 font-display text-4xl font-semibold md:text-6xl">{title}</h1>
      <p className="mt-5 max-w-2xl text-base leading-8 text-black/60">{description}</p>
      <div className="mt-10 rounded-3xl border border-dashed border-black/20 bg-white/40 p-8">
        <p className="text-sm leading-7 text-black/55">
          This route is intentionally present as part of the Phase 1 app shell. It will be connected only when its database and API contracts are implemented, so the interface never presents fabricated product data.
        </p>
        <Link href="/" className="mt-6 inline-block text-sm font-semibold text-moss hover:underline">
          Return to system overview →
        </Link>
      </div>
    </div>
  );
}
