/**
 * Placeholder page for routes not yet implemented in this slice.
 * frontend.md §5: empty state with clear label, no fabricated progress.
 */

export function Placeholder({ title }: { title: string }) {
  return (
    <section
      aria-label={title}
      role="region"
      style={{ padding: "2rem", color: "var(--sekira-light-3)" }}
    >
      <h1 style={{ color: "var(--sekira-light-1)" }}>{title}</h1>
      <p>Screens ini belum diimplementasi di slice saat ini.</p>
    </section>
  );
}
