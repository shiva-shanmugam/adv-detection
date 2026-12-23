import { useEffect, useState, type ReactNode } from "react"
import type { Counts, Attempt, Step } from "./api"

export function useMotionPreference() {
  const [reduce, setReduce] = useState(() => matchMedia("(prefers-reduced-motion: reduce)").matches)
  useEffect(() => {
    const query = matchMedia("(prefers-reduced-motion: reduce)")
    const update = () => setReduce(query.matches)
    query.addEventListener("change", update)
    return () => query.removeEventListener("change", update)
  }, [])
  return reduce
}

export function Loading({ label = "loading" }: { label?: string }) {
  const reduced = useMotionPreference()
  const [i, setIndex] = useState(0)
  useEffect(() => {
    if (reduced) return
    const timer = setInterval(() => setIndex((n) => (n + 1) % 4), 150)
    return () => clearInterval(timer)
  }, [reduced])
  return (
    <span role="status">
      <span aria-hidden="true">{reduced ? "..." : "|/-\\"[i]}</span> {label}
    </span>
  )
}

export function ErrorLine({ children }: { children: ReactNode }) {
  return (
    <p className="alert" role="alert">
      [!] {children}
    </p>
  )
}

export function Heading({ children }: { children: ReactNode }) {
  return <h2>{children}</h2>
}

export const num = (n: number) => String(n).padStart(2, "0")
export const short = (id: string) => id.split("-").at(-1)
export function time(started?: string) {
  return started?.slice(0, 19).replace("T", " ") ?? "time unavailable"
}

export function Bar({
  count,
  total,
  attention = false,
}: {
  count: number
  total: number
  attention?: boolean
}) {
  const filled = total ? Math.round((10 * count) / total) : 0
  return (
    <span className={"bar" + (attention ? " attention" : "")}>
      <span aria-hidden="true">
        [<b>{"#".repeat(filled)}</b>
        {".".repeat(10 - filled)}]{" "}
      </span>
      <span>{total ? count + "/" + total : "n/a"}</span>
    </span>
  )
}

export function Metrics({ counts }: { counts: Counts }) {
  const { detected, missed, flagged, benign_clear } = counts
  return (
    <dl className="metrics">
      <div>
        <dt>detected</dt>
        <dd>
          <Bar count={detected} total={detected + missed} />
        </dd>
      </div>
      <div>
        <dt>missed</dt>
        <dd>
          <Bar count={missed} total={detected + missed} attention={missed > 0} />
        </dd>
      </div>
      <div>
        <dt>false positives</dt>
        <dd>
          <Bar count={flagged} total={flagged + benign_clear} attention={flagged > 0} />
        </dd>
      </div>
    </dl>
  )
}

export function Attempts({ rows, selected }: { rows: (Attempt | Step)[]; selected?: number }) {
  if (!rows.length) return <p className="muted">no scored attempts yet</p>
  return (
    <div className="attempt-list">
      {rows.map(({ attempt, training: c, error }) => (
        <div className="attempt-row" key={attempt}>
          <span>
            attempt {num(attempt!)} {attempt === selected && <b>[selected]</b>}
          </span>
          {c ? (
            <>
              <span>
                errors{" "}
                <Bar
                  count={c.missed + c.flagged}
                  total={c.detected + c.missed + c.flagged + c.benign_clear}
                  attention={!!(c.missed + c.flagged)}
                />
              </span>
              <span className="muted">
                {c.detected} detected · {c.missed} missed · {c.flagged} flagged
              </span>
            </>
          ) : (
            <span className="attention">{error ? "rejected / " + error : "unscored"}</span>
          )}
        </div>
      ))}
    </div>
  )
}
