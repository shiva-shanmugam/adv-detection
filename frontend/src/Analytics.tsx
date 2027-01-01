import { useRef, useState } from "react"
import { type Counts, type Summary, useApi } from "./api"
import { ErrorLine, Heading, Loading, num, short, time } from "./common"

const metrics = ["precision", "recall", "f1"] as const
type Metric = (typeof metrics)[number]
type Split = "held_out" | "training"

export function quality(c: Counts) {
  const { detected: tp, missed: fn, flagged: fp } = c
  function ratio(n: number, d: number) {
    return d ? n / d : null
  }
  return {
    precision: ratio(tp, tp + fp),
    recall: ratio(tp, tp + fn),
    f1: ratio(2 * tp, 2 * tp + fp + fn),
  }
}

function pool(rows: Counts[]) {
  return rows.reduce((sum, c) => ({
    detected: sum.detected + c.detected,
    missed: sum.missed + c.missed,
    flagged: sum.flagged + c.flagged,
    benign_clear: sum.benign_clear + c.benign_clear,
  }))
}

function Gauge({ value }: { value: number | null }) {
  const length = Math.round((value ?? 0) * 16)
  return (
    <span className="gauge">
      <span aria-hidden="true" className="muted">
        [<b>{value === null ? "-".repeat(16) : "#".repeat(length)}</b>
        {value === null ? "" : ".".repeat(16 - length)}]
      </span>
      <span>{value === null ? "n/a" : (value * 100).toFixed(1) + "%"}</span>
    </span>
  )
}

function Overview({ counts: c }: { counts: Counts }) {
  const scores = quality(c)
  return (
    <div className="quality-overview">
      <section>
        <Heading>detection quality</Heading>
        <dl>
          {metrics.map((m) => (
            <div key={m}>
              <dt>{m}</dt>
              <dd>
                <Gauge value={scores[m]} />
              </dd>
            </div>
          ))}
        </dl>
      </section>
      <section>
        <Heading>confusion matrix</Heading>
        <table aria-label="confusion matrix by actual label and rule prediction">
          <thead>
            <tr>
              <th scope="col">actual</th>
              <th scope="col">alert</th>
              <th scope="col">no alert</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <th scope="row">malicious</th>
              <td>{c.detected}</td>
              <td className={c.missed ? "attention" : ""}>{c.missed}</td>
            </tr>
            <tr>
              <th scope="row">benign</th>
              <td className={c.flagged ? "attention" : ""}>{c.flagged}</td>
              <td>{c.benign_clear}</td>
            </tr>
          </tbody>
        </table>
      </section>
    </div>
  )
}

function Dashboard({ runs }: { runs: Summary[] }) {
  const picker = useRef<HTMLSelectElement>(null)
  const [split, setSplit] = useState<Split>("held_out")
  const [selection, setSelection] = useState("latest")
  const [metric, setMetric] = useState<Metric>("f1")
  const rows = runs
    .filter((r) => r.status === "complete" && r[split])
    .sort((a, b) => (b.started ?? "").localeCompare(a.started ?? ""))
  const selected =
    selection === "all"
      ? undefined
      : selection === "latest"
        ? rows[0]
        : rows.find((r) => r.id === selection)
  const counts =
    selected?.[split] ??
    (rows.length && selection === "all" ? pool(rows.map((r) => r[split]!)) : undefined)
  const excluded = runs.length - rows.length
  return (
    <>
      <div className="tabs" role="group" aria-label="evaluation split">
        <button aria-pressed={split === "held_out"} onClick={() => setSplit("held_out")}>
          held-out
        </button>
        <button aria-pressed={split === "training"} onClick={() => setSplit("training")}>
          training / selected attempt
        </button>
      </div>
      {excluded > 0 && (
        <p className="note">
          {excluded} excluded / incomplete or unavailable scores.{" "}
          <a className="text-link" href="#/history">
            [ view history ]
          </a>
        </p>
      )}
      {!rows.length ? (
        <p className="note">
          no completed runs with scores yet.{" "}
          <a href="#/" className="text-link">
            [ new run ]
          </a>
        </p>
      ) : (
        <>
          <div className="flex-line quality-picker">
            <label>
              summary
              <select ref={picker} value={selection} onChange={(e) => setSelection(e.target.value)}>
                <option value="latest">latest completed run</option>
                <option value="all">all {rows.length} completed runs / pooled</option>
                {rows.map((r) => (
                  <option key={r.id} value={r.id}>
                    {time(r.started)} / {short(r.id)}
                  </option>
                ))}
              </select>
            </label>
            {selected && (
              <a className="text-link" href={"#/runs/" + selected.id}>
                [ open {short(selected.id)} ]
              </a>
            )}
          </div>
          {counts ? (
            <>
              <p className="muted quality-context">
                {selected
                  ? time(selected.started) +
                    " utc / " +
                    selected.mode?.toLowerCase() +
                    " / attempt " +
                    num(selected.selected_attempt!)
                  : "pooled counts / repeated datasets count once per run"}{" "}
                / {counts.detected + counts.missed} malicious /{" "}
                {counts.flagged + counts.benign_clear} benign
              </p>
              <Overview counts={counts} />
              <p className="legend">
                # score · . remaining · n/a undefined · missed attacks and false positives appear in
                red
              </p>
              <details className="score-help">
                <summary>how scores are calculated</summary>
                <p>precision = detected / all alerts</p>
                <p>recall = detected / all malicious events</p>
                <p>f1 = 2 × detected / (2 × detected + missed + false positives)</p>
                <p>a zero denominator gives n/a. pooled scores use summed counts.</p>
              </details>
            </>
          ) : (
            <ErrorLine>selected run is unavailable. choose another summary.</ErrorLine>
          )}
          <section>
            <Heading>performance trend / {split === "held_out" ? "held-out" : "training"}</Heading>
            <div className="tabs" role="group" aria-label="trend metric">
              {metrics.map((m) => (
                <button key={m} aria-pressed={metric === m} onClick={() => setMetric(m)}>
                  {m}
                </button>
              ))}
            </div>
            <p className="legend">
              oldest to newest / utc · select a run to inspect its scores above. datasets can differ
              between runs.
            </p>
            <div className="quality-trend" role="group" aria-label={`run ${metric} scores`}>
              {[...rows].reverse().map((r) => {
                const c = r[split]!
                return (
                  <button
                    key={r.id}
                    aria-pressed={selected?.id === r.id}
                    onClick={() => {
                      setSelection(r.id)
                      picker.current?.focus({ preventScroll: true })
                      picker.current?.scrollIntoView?.({ block: "start" })
                    }}
                  >
                    <span>
                      {time(r.started)} <span className="muted">/ {short(r.id)}</span>
                    </span>
                    <Gauge value={quality(c)[metric]} />
                    <span className="muted">
                      {c.missed} missed / {c.flagged} flagged
                    </span>
                  </button>
                )
              })}
            </div>
          </section>
          {selected && selected.attempts.length > 0 && (
            <section>
              <Heading>
                training attempts / {short(selected.id)} / {metric}
              </Heading>
              <div className="quality-trend">
                {selected.attempts.map((a) => (
                  <div key={a.attempt}>
                    <span>
                      attempt {num(a.attempt)}{" "}
                      {a.attempt === selected.selected_attempt ? "[selected]" : ""}
                    </span>
                    {a.training ? (
                      <Gauge value={quality(a.training)[metric]} />
                    ) : (
                      <span className="attention">
                        {a.error ? "rejected / no score" : "no score"}
                      </span>
                    )}
                    {a.training && (
                      <span className="muted">
                        {a.training.missed} missed / {a.training.flagged} flagged
                      </span>
                    )}
                  </div>
                ))}
              </div>
              <p className="legend">only the selected rule was evaluated on held-out events.</p>
            </section>
          )}
        </>
      )}
    </>
  )
}

export function Analytics({ active }: { active?: string | null }) {
  const { value, error, refresh } = useApi<Summary[]>("/runs", active ? 2000 : 0)
  return (
    <div className="analytics">
      <div className="flex-line">
        <h1>
          analytics
          <span className="cursor" aria-hidden="true">
            _
          </span>
        </h1>
        <button className="outline" onClick={refresh}>
          [ refresh ]
        </button>
      </div>
      {error ? (
        <ErrorLine>{error}</ErrorLine>
      ) : value ? (
        <Dashboard runs={value} />
      ) : (
        <Loading label="reading run scores" />
      )}
    </div>
  )
}
