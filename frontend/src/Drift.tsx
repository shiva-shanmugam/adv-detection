import type { Counts } from "./api"
import { quality } from "./Analytics"
import { time, short } from "./common"

type Observation = { id: string; started?: string; counts?: Counts }
export function Drift({ rows }: { rows: Observation[] }) {
  const ordered = rows.slice().sort((a, b) => a.id.localeCompare(b.id))
  return (
    <div className="comparison">
      <h3>held-out drift / same candidate</h3>
      <p className="note">
        oldest run first. each change compares adjacent runs in percentage points. use comparable
        datasets. different case mixes can shift these rates.
      </p>
      {ordered.map((row, i) => {
        const prior = ordered[i - 1]?.counts
        return (
          <div key={row.id} className="import-row">
            <a href={"#/runs/" + row.id}>
              [ {time(row.started)} / {short(row.id)} ]
            </a>
            {!row.counts ? (
              <p>no score / comparison failed</p>
            ) : (
              (["recall", "precision", "f1"] as const).map((metric) => {
                const current = quality(row.counts!)[metric]
                const prev = prior ? quality(prior)[metric] : null
                const change = current === null || prev === null ? null : (current - prev) * 100
                const bars = Math.round((current ?? 0) * 12)
                return (
                  <div className="flex-line" key={metric}>
                    <span>{metric}</span>
                    <span>
                      {current === null
                        ? "n/a"
                        : "[" +
                          "#".repeat(bars) +
                          ".".repeat(12 - bars) +
                          "] " +
                          (current * 100).toFixed(1) +
                          "%"}
                    </span>
                    <span className={change !== null && change < 0 ? "attention" : ""}>
                      {change === null
                        ? "no comparison"
                        : (change < 0 ? "! decline " : change > 0 ? "+ increase " : "= steady ") +
                          Math.abs(change).toFixed(1) +
                          " pp"}
                    </span>
                  </div>
                )
              })
            )}
          </div>
        )
      })}
    </div>
  )
}
