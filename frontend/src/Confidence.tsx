import type { Counts } from "./api"

export function interval(hits: number, n: number) {
  if (!n) return null
  const z = 1.95996398454
  const p = hits / n
  const center = p + (z * z) / (2 * n)
  const margin = z * Math.sqrt((p * (1 - p) + (z * z) / (4 * n)) / n)
  return [
    Math.max(0, (center - margin) / (1 + (z * z) / n)),
    Math.min(1, (center + margin) / (1 + (z * z) / n)),
  ]
}
const pct = (n: number) => (n * 100).toFixed(1) + "%"
export function Confidence({ counts: c }: { counts: Counts }) {
  const rows: [string, number, number][] = [
    ["recall", c.detected, c.detected + c.missed],
    ["precision", c.detected, c.detected + c.flagged],
    ["false positive rate", c.flagged, c.flagged + c.benign_clear],
  ]
  return (
    <details className="comparison">
      <summary>held-out confidence / 95% intervals</summary>
      <p className="note">
        wider intervals mean less precise estimates. Wilson intervals assume independent
        observations. repeated events, label errors and reuse of this split can make these estimates
        misleading.
      </p>
      {rows.map(([label, k, n]) => {
        const bounds = interval(k, n)
        return (
          <div className="import-row flex-line" key={label}>
            <span>
              {label} / {k} of {n}
            </span>
            <span>
              {bounds
                ? pct(k / n) + " [" + bounds.map(pct).join(" to ") + "]"
                : "unavailable / no observations"}
            </span>
          </div>
        )
      })}
    </details>
  )
}
