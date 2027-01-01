import { useState, type FormEvent } from "react"
import { api, useApi, type Counts } from "./api"
import { quality } from "./Analytics"
import { Heading, ErrorLine, Loading, time } from "./common"

type Trial = { model: string; seconds: number; counts?: Counts; variant?: number; error?: string }
type Batch = {
  models: string[]
  scenario: string
  repeats: number
  started: string
  status: string
  trials: Trial[]
}
type Overview = { models: string[]; scenarios: string[]; batches: Batch[]; unreadable: number }
function percent(n: number | null) {
  return n == null ? "n/a" : (100 * n).toFixed(1) + "%"
}
function Results({ b }: { b: Batch }) {
  return (
    <section>
      <Heading>{b.scenario}</Heading>
      <p>
        {time(b.started)} utc / {b.status} / {b.trials.length} of {b.models.length * b.repeats}{" "}
        trials
      </p>
      {b.models.map((name) => {
        const trials = b.trials.filter((t) => t.model === name)
        const scored = trials.filter((t) => t.counts)
        const f1 = scored.map((t) => quality(t.counts!).f1).filter((n) => n !== null)
        const variants = new Set(scored.map((t) => t.variant))
        return (
          <div key={name} className="bench">
            <h3>{name}</h3>
            <p>
              {scored.length} successful / {trials.length - scored.length} failed
            </p>
            {!!scored.length && (
              <p>
                mean f1 {percent(f1.length ? f1.reduce((a, b) => a + b, 0) / f1.length : null)} (
                {f1.length} defined) / mean time{" "}
                {(scored.reduce((sum, t) => sum + t.seconds, 0) / scored.length).toFixed(2)}s /{" "}
                {scored.length < 2 ? "repeatability n/a" : "distinct selections " + variants.size}
              </p>
            )}
            {trials.map((t, i) => (
              <div key={i} className="trial">
                <span>
                  trial {i + 1} / {t.seconds.toFixed(2)}s
                </span>
                {t.counts ? (
                  <>
                    <span>
                      f1 {percent(quality(t.counts).f1)} / variant {t.variant}
                    </span>
                    <span>
                      {t.counts.detected} detected / {t.counts.missed} missed / {t.counts.flagged}{" "}
                      flagged
                    </span>
                  </>
                ) : (
                  <ErrorLine>{t.error ?? "score unavailable"}</ErrorLine>
                )}
              </div>
            ))}
          </div>
        )
      })}
    </section>
  )
}

export function Benchmarks({ busy }: { busy: boolean }) {
  const { value, error, refresh } = useApi<Overview>("/benchmarks", busy ? 1500 : 5000)
  const [problem, setProblem] = useState("")
  const [pending, setPending] = useState(false)
  const running = busy || value?.batches.some((b) => b.status === "running")
  async function start(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const data = new FormData(e.currentTarget)
    const models = data.getAll("model")
    if (!models.length || models.length > 4) {
      setProblem("select one to four models")
      return
    }
    setPending(true)
    setProblem("")
    try {
      await api(
        "/benchmarks",
        JSON.stringify({
          models,
          scenario: data.get("scenario"),
          repeats: Number(data.get("repeats")),
        }),
      )
      refresh()
    } catch (err) {
      setProblem((err as Error).message)
    } finally {
      setPending(false)
    }
  }
  return (
    <>
      <div className="flex-line">
        <h1 className="library-title">
          benchmarks
          <span className="cursor" aria-hidden="true">
            _
          </span>
        </h1>
        <button className="outline" onClick={refresh}>
          [ refresh ]
        </button>
      </div>
      <p className="subtitle">
        compare local models on one synthetic example. trials run one at a time.
      </p>
      {error ? (
        <ErrorLine>{error}</ErrorLine>
      ) : !value ? (
        <Loading />
      ) : (
        <>
          <form className="tools" onSubmit={start}>
            <label>
              example
              <select name="scenario">
                {value.scenarios.map((s) => (
                  <option key={s}>{s}</option>
                ))}
              </select>
            </label>
            <div className="techniques">
              <p>model aliases / select up to four</p>
              {value.models.map((m, i) => (
                <label key={m}>
                  <input type="checkbox" name="model" value={m} defaultChecked={i === 0} />
                  {m}
                </label>
              ))}
            </div>
            {value.models.length < 2 && (
              <p className="note">set ADV_BENCH_MODELS at launch to add trusted local models.</p>
            )}
            <label>
              trials per model
              <select name="repeats" defaultValue={2}>
                {[1, 2, 3, 4, 5].map((n) => (
                  <option key={n}>{n}</option>
                ))}
              </select>
            </label>
            <button className="outline" disabled={!value.models.length || pending || running}>
              [ start benchmark ]
            </button>
            {running && <Loading label="benchmark running" />}
            {problem && <ErrorLine>{problem}</ErrorLine>}
          </form>
          <p className="note">
            held-out scores / means use successful trials only. timing includes model loading.
            variants count distinct selections per model. fixed seed, five attempts maximum.
          </p>
          {value.unreadable > 0 && (
            <ErrorLine>{value.unreadable} unreadable benchmark records</ErrorLine>
          )}
          {value.batches.map((b) => (
            <Results key={b.started} b={b} />
          ))}
        </>
      )}
    </>
  )
}
