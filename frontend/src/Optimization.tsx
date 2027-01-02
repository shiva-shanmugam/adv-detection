import { useState } from "react"
import { api, type Counts } from "./api"
import { ErrorLine, Loading } from "./common"

type Result = {
  noise: {
    reviewed: number
    suggestions: { field: string; value: string; removed: number; counts: Counts }[]
  }
  counts: Counts
  missed: string[]
  flagged: string[]
  variants: {
    removed: string
    counts: Counts
    same: boolean
    recovered: number
    lost: number
    new_flags: number
  }[]
}
function counts(c: Counts) {
  return (
    c.detected +
    " detected / " +
    c.missed +
    " missed / " +
    c.flagged +
    " flagged / " +
    c.benign_clear +
    " benign clear"
  )
}
export function Optimization({ run }: { run: string }) {
  const [result, setResult] = useState<Result>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  async function check() {
    setBusy(true)
    setError("")
    setResult(undefined)
    try {
      setResult(await api<Result>("/runs/" + run + "/optimize", "{}"))
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <details className="comparison">
      <summary>optimize rule / training only</summary>
      <p className="note">
        replay the selected rule, then remove one condition per test. identical matches suggest
        redundancy on this sample only. variants are independent. no changes are saved.
      </p>
      <button className="outline" disabled={busy} onClick={check}>
        [ analyze conditions ]
      </button>
      {busy && <Loading label="testing conditions" />}
      {error && <ErrorLine>{error}</ErrorLine>}
      {result && (
        <div aria-live="polite">
          <p className="note">original / {counts(result.counts)}</p>
          {result.missed.length > 0 && (
            <p className="attention">
              coverage gaps / first {result.missed.length} misses / {result.missed.join(", ")}
            </p>
          )}
          {result.flagged.length > 0 && (
            <p className="attention">
              noise / first {result.flagged.length} false positives / {result.flagged.join(", ")}
            </p>
          )}
          <h3>noise reduction / {result.noise.reviewed} reviewed training flags</h3>
          <p className="note">
            confirm training false positives or document exceptions on the selected attempt.
            suggestions retain all current training detections. check for overfitting on fresh data
            before adoption.
          </p>
          {!result.noise.suggestions.length && <p>no supported refinement found</p>}
          {result.noise.suggestions.map((s) => (
            <div className="import-row" key={s.field}>
              <p>
                + {s.field} equals {JSON.stringify(s.value)} / {s.removed} reviewed flags removed
              </p>
              <p>{counts(s.counts)}</p>
            </div>
          ))}
          {!result.variants.length && (
            <p>single condition / removing it would leave an empty selection.</p>
          )}
          {result.variants.map((v) => (
            <div className="import-row" key={v.removed}>
              <h3>- {v.removed}</h3>
              <p>{counts(v.counts)}</p>
              <p>
                {v.same
                  ? "same event ids / potentially redundant"
                  : v.recovered +
                    " recovered / " +
                    v.lost +
                    " lost / " +
                    v.new_flags +
                    " new false positives"}
              </p>
            </div>
          ))}
        </div>
      )}
    </details>
  )
}
