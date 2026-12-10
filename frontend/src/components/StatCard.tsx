/**
 * MODULE: StatCard.tsx
 *
 * Purpose:
 *     Summary number card used at the top of dashboards.
 *
 * Responsibilities:
 *     - Render one number with its label and accent color (StatCard).
 */

/**
 * Purpose:
 *     Props of StatCard.
 *
 * Attributes:
 *     label:
 *         What the number counts.
 *     value:
 *         The number (or text) shown.
 *     tone:
 *         Accent color; maps to a stat-<tone> CSS class (blue by default).
 *
 * Main operations:
 *     None: it only holds data.
 *
 * Lifecycle:
 *     Created by React from the JSX attributes on every render of the parent,
 *     and replaced on the next render.
 */
type StatCardProps = {
  label: string;
  value: string | number;
  tone?: "blue" | "amber" | "red" | "green";
};

/**
 * Purpose:
 *     A small card with one number and its label.
 *
 * Inputs:
 *     label:
 *         What the number counts.
 *     value:
 *         The number (or text) shown.
 *     tone:
 *         Accent color (blue by default).
 *
 * Process:
 *     1. Render the label and value inside an element with the stat-<tone>
 *        class.
 *
 * Output:
 *     The card element.
 */
export function StatCard({ label, value, tone = "blue" }: StatCardProps) {
  return (
    <article className={`stat-card stat-${tone}`}>
      <span>{label}</span>
      <strong>{value}</strong>
    </article>
  );
}
