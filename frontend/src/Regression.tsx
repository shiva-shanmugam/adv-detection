import { Drift } from "./Drift"
import { useState, type FormEvent } from "react"
import { api, useApi, type Summary, type Counts } from "./api"
import { ErrorLine, Loading, time, short } from "./common"

type Result = {
  original: Counts
  candidate: Counts
  new_misses: number
  new_flags: number
  miss_ids: string[]
  flag_ids: string[]
}
type Row = { run: string; error: string } | { run: string; training: Result; held_out: Result }
function Delta({ label, result: r }: { label: string; result: Result }) {
  const format = (c: Counts) => [c.detected, c.missed, c.flagged].join(" / ")
  return (
    <div>
      <p>
        {label} / {format(r.original)} -&gt; {format(r.candidate)}
      </p>
      <p className={r.new_flags + r.new_misses ? "attention" : "muted"}>
        {r.new_misses} new misses / {r.new_flags} new false positives
      </p>
      {r.miss_ids.length > 0 && <p>missed ids / {r.miss_ids.join(", ")}</p>}
      {r.flag_ids.length > 0 && <p>flagged ids / {r.flag_ids.join(", ")}</p>}
    </div>
  )
}

function Suite({ path }: { path: string }) {
  const { value, error } = useApi<Summary[]>("/runs")
  const [results, setResults] = useState<Row[]>()
  const [problem, setProblem] = useState("")
  const [busy, setBusy] = useState(false)
  const rows = value?.filter((r) => r.status === "complete")
  async function check(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const runs = new FormData(e.currentTarget).getAll("run")
    setProblem("")
    setResults(undefined)
    if (!runs.length || runs.length > 10) {
      setProblem("choose 1 to 10 runs")
      return
    }
    setBusy(true)
    try {
      setResults(await api<Row[]>(path, JSON.stringify({ runs })))
    } catch (err) {
      setProblem((err as Error).message)
    } finally {
      setBusy(false)
    }
  }
  if (error) return <ErrorLine>{error}</ErrorLine>
  if (!rows) return <Loading />
  return (
    <>
      <form onSubmit={check} onChange={() => setResults(undefined)}>
        <p>choose up to 10 completed runs with retained logs. use a fresh holdout after tuning.</p>
        {rows.map((r) => (
          <label key={r.id}>
            <input type="checkbox" disabled={busy} name="run" value={r.id} />
            {time(r.started)} / {short(r.id)} / {r.mode?.toLowerCase()}
          </label>
        ))}
        <button disabled={busy} className="outline">
          [ test this version ]
        </button>
      </form>
      {busy && <Loading label="testing saved logs" />}
      {problem && <ErrorLine>{problem}</ErrorLine>}
      {results && (
        <>
          {results.length > 1 && (
            <Drift
              rows={results.map((r) => ({
                id: r.run,
                started: rows.find((row) => row.id === r.run)?.started,
                counts: "error" in r ? undefined : r.held_out.candidate,
              }))}
            />
          )}
          <p className="note" role="status">
            original -&gt; candidate / detected, missed, false positives. first 10 ids per category.
          </p>
          {results.map((r) => (
            <section key={r.run}>
              <a className="text-link" href={"#/runs/" + r.run}>
                [ {short(r.run)} ]
              </a>
              {"error" in r ? (
                <ErrorLine>{r.error}</ErrorLine>
              ) : (
                <>
                  <p>
                    {[r.training, r.held_out].some((s) => s.new_misses + s.new_flags)
                      ? "regression"
                      : "no new errors"}
                  </p>
                  <Delta label="held-out" result={r.held_out} />
                  <Delta label="training" result={r.training} />
                </>
              )}
            </section>
          ))}
        </>
      )}
    </>
  )
}
export function Regression({ name, version }: { name: string; version: number }) {
  const [open, setOpen] = useState(false)
  return (
    <details className="techniques" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>regression tests</summary>
      {open && <Suite path={"/library/" + name + "/" + version + "/regression"} />}
    </details>
  )
}
