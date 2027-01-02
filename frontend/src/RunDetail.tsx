import { apiRoot } from "./api"
import { Recommendations } from "./Recommendations"
import { Confidence } from "./Confidence"
import { Optimization } from "./Optimization"
import { Investigation } from "./Investigation"
import { Correlation } from "./Correlation"
import { useState, type KeyboardEvent } from "react"
import { useApi, type Detail, type LogPage, type Outcome } from "./api"
import { Approval } from "./Library"
import { RuleExport } from "./RuleExport"
import { Comparison } from "./Comparison"
import { AnalystReview, statusLabels } from "./AnalystReview"
import { Attempts, ErrorLine, Heading, Loading, Metrics, num, time } from "./common"

const symbols: Record<Outcome, string> = {
  detected: "#",
  missed: "!",
  flagged: "x",
  benign_clear: ".",
}
const names: Record<Outcome, string> = {
  detected: "detected",
  missed: "missed",
  flagged: "false positive",
  benign_clear: "benign ignored",
}
const outcomes = Object.keys(symbols) as Outcome[]
const pageSize = 96

const reasons: Record<Outcome, string> = {
  detected: "the rule matched an event labelled malicious.",
  missed: "the rule skipped an event labelled malicious.",
  flagged: "the rule matched an event labelled benign.",
  benign_clear: "the rule skipped an event labelled benign.",
}
const operators: Record<string, string> = { startswith: "starts with", endswith: "ends with" }

function Explanation({
  page,
  row,
  split,
}: {
  page: LogPage
  row: LogPage["items"][number]
  split: number
}) {
  const { conditions } = page
  const { trace, outcome } = row
  if (!page.has_logs) return null
  if (!conditions || !trace || trace.length !== conditions.length) {
    return (
      <p className="note">
        explanation unavailable /{" "}
        {row.explanation_error ?? page.explanation_error ?? "condition details missing"}
      </p>
    )
  }
  const passed = trace.filter((t) => t.passed).length
  const match = passed === conditions.length
  return (
    <div className="explanation">
      <div className="flex-line">
        <h3>{match ? "why it matched" : "why it didn't match"}</h3>
        <span className="muted">
          {split ? "training / " + num(split) : "held-out / final rule"}
        </span>
      </div>
      <p>
        {reasons[outcome]}{" "}
        <span className="muted">
          {passed}/{conditions.length} passed. all required.
        </span>
      </p>
      <ul>
        {conditions.map(({ field, operator, expected, precision_warning }, i) => {
          const { passed, actual } = trace[i]
          return (
            <li key={i}>
              <span className={!passed && outcome === "missed" ? "attention" : "muted"}>
                {passed ? "[pass]" : "[fail]"}
              </span>
              <span>
                {field} <span className="muted">{operators[operator] ?? operator}</span>{" "}
                {expected.join(" or ")}
                {precision_warning && (
                  <span className="attention"> / large integer may round during compilation</span>
                )}
              </span>
              <span>
                <span className="muted">observed </span>
                {actual ?? "[field missing]"}
              </span>
            </li>
          )
        })}
      </ul>
      <div className="eyebrow">original log</div>
    </div>
  )
}

function Events({ detail }: { detail: Detail }) {
  const scored = detail.attempts.filter((a) => a.training)
  const [split, setSplit] = useState(detail.held_out ? 0 : scored[0]?.attempt)
  const [filter, setFilter] = useState<Outcome | "">("")
  const [offset, setOffset] = useState(0)
  const [index, setIndex] = useState(0)
  const params = new URLSearchParams({ offset: String(offset), limit: String(pageSize) })
  if (split) params.set("attempt", String(split))
  if (filter) params.set("outcome", filter)
  const {
    value: page,
    error,
    refresh,
  } = useApi<LogPage>("/runs/" + detail.id + "/events?" + params)
  const selected = page?.items[index]
  function navigate(offset: number) {
    setOffset(offset)
    setIndex(0)
  }
  function switchSplit(next: number) {
    setSplit(next)
    setFilter("")
    navigate(0)
  }
  function move(e: KeyboardEvent<HTMLDivElement>) {
    if (!page?.items.length) return
    const keys: Record<string, number> = {
      ArrowRight: index + 1,
      ArrowLeft: index - 1,
      Home: 0,
      End: page.items.length - 1,
    }
    if (!(e.key in keys)) return
    e.preventDefault()
    const i = Math.max(0, Math.min(keys[e.key], page.items.length - 1))
    setIndex(i)
    e.currentTarget.querySelectorAll("button")[i].focus()
  }
  return (
    <section>
      <Heading>events</Heading>
      <div className="tabs">
        {detail.held_out && (
          <button onClick={() => switchSplit(0)} aria-pressed={!split}>
            held-out
          </button>
        )}
        {scored.map((a) => (
          <button
            key={a.attempt}
            onClick={() => switchSplit(a.attempt)}
            aria-pressed={split === a.attempt}
          >
            training / {num(a.attempt)}
          </button>
        ))}
      </div>
      {error ? (
        <ErrorLine>{error}</ErrorLine>
      ) : page ? (
        <>
          <div className="event-legend" role="group" aria-label="filter by outcome">
            <button
              aria-pressed={!filter}
              onClick={() => {
                setFilter("")
                navigate(0)
              }}
            >
              all
            </button>
            {outcomes.map((kind) => (
              <button
                key={kind}
                aria-pressed={filter === kind}
                onClick={() => {
                  setFilter(kind)
                  navigate(0)
                }}
              >
                <b className={kind === "benign_clear" ? "" : "attention"}>{symbols[kind]}</b>{" "}
                {names[kind]} ({page.counts[kind]})
              </button>
            ))}
          </div>
          {page.review_error ? (
            <ErrorLine>{page.review_error}</ErrorLine>
          ) : (
            page.reviewed !== undefined && (
              <div className="review-progress flex-line">
                <span>
                  {page.reviewed}/{page.counts.flagged} false positives reviewed / business
                  exceptions {page.exceptions}
                </span>
                {filter !== "flagged" && (
                  <button
                    onClick={() => {
                      setFilter("flagged")
                      navigate(0)
                    }}
                  >
                    [ review false positives ]
                  </button>
                )}
              </div>
            )
          )}
          {page.items.length ? (
            <div
              className="event-list"
              onKeyDown={move}
              role="group"
              aria-label="event outcomes. use left and right arrows to inspect events."
            >
              {page.items.map((row, i) => (
                <button
                  key={i}
                  tabIndex={index === i ? 0 : -1}
                  aria-pressed={index === i}
                  className={row.outcome === "benign_clear" ? "" : "attention"}
                  aria-label={
                    (row.id ?? "event " + (offset + i + 1)) +
                    " / " +
                    names[row.outcome] +
                    (row.review ? " / " + statusLabels[row.review.status] : "")
                  }
                  title={row.review ? statusLabels[row.review.status] : undefined}
                  onClick={() => setIndex(i)}
                >
                  {symbols[row.outcome]}
                </button>
              ))}
            </div>
          ) : (
            <p>no events for this filter.</p>
          )}
          {page.total > pageSize && (
            <div className="flex-line pagination">
              <button onClick={() => navigate(offset - pageSize)} disabled={offset === 0}>
                [ prev ]
              </button>
              <span>
                {offset + 1}-{offset + page.items.length} / {page.total}
              </span>
              <button
                onClick={() => navigate(offset + pageSize)}
                disabled={offset + pageSize >= page.total}
              >
                [ next ]
              </button>
            </div>
          )}
          {!page.has_logs && (
            <p className="note">
              original logs unavailable. grouped by outcome using saved ids and the benign count.
            </p>
          )}
          {selected && (
            <div className="inspector" aria-live="polite">
              <div className="flex-line">
                <span>selected / {selected.id ?? "id unavailable"}</span>
                <span>{names[selected.outcome]}</span>
              </div>
              <Explanation page={page} row={selected} split={split} />
              {selected.line && <pre className="plain">{selected.line}</pre>}
            </div>
          )}
          {selected?.outcome === "flagged" && selected.id && page.reviewed !== undefined && (
            <AnalystReview
              key={[split, selected.id, selected.review?.updated].join("/")}
              run={detail.id}
              attempt={split}
              event={selected.id}
              saved={selected.review}
              onSave={refresh}
            />
          )}
        </>
      ) : (
        <Loading label="reading events" />
      )}
    </section>
  )
}

function Rule({ detail }: { detail: Detail }) {
  const [current, setCurrent] = useState(detail.rule ? 0 : detail.attempts[0]?.attempt)
  const [diff, setDiff] = useState(false)
  const entry = detail.attempts.find((a) => a.attempt === current)
  const rule = entry ? entry.rule : detail.rule
  return (
    <section>
      <Heading>sigma rule</Heading>
      <div className="tabs">
        {detail.rule && (
          <button
            aria-pressed={!current}
            onClick={() => {
              setCurrent(0)
              setDiff(false)
            }}
          >
            final
          </button>
        )}
        {detail.attempts.map((a) => (
          <button
            key={a.attempt}
            onClick={() => {
              setCurrent(a.attempt)
              setDiff(false)
            }}
            aria-pressed={current === a.attempt && !diff}
          >
            attempt {num(a.attempt)}
          </button>
        ))}
        {detail.attempts.some((a) => a.compared_to) && (
          <button
            aria-pressed={diff}
            onClick={() => {
              if (!entry?.compared_to)
                setCurrent(detail.attempts.filter((a) => a.compared_to).at(-1)!.attempt)
              setDiff((v) => !v)
            }}
          >
            diff
          </button>
        )}
      </div>
      {entry?.error && <ErrorLine>{entry.error}</ErrorLine>}
      {diff && entry?.compared_to ? (
        <>
          <label className="diff-picker">
            compare
            <select value={current} onChange={(e) => setCurrent(Number(e.target.value))}>
              {detail.attempts
                .filter((a) => a.compared_to)
                .map((a) => (
                  <option key={a.attempt} value={a.attempt}>
                    {num(a.compared_to!)} -&gt; {num(a.attempt)}
                  </option>
                ))}
            </select>
          </label>
          <p className="legend">+ added &nbsp; - removed</p>
          <pre className="plain diff">
            {entry.diff
              ? entry.diff.split("\n").map((line, i) => (
                  <span
                    key={i}
                    className={
                      line.startsWith("-") ? "attention" : line.startsWith("+") ? "added" : "muted"
                    }
                  >
                    {line}
                    {"\n"}
                  </span>
                ))
              : "no changes between these rules"}
          </pre>
        </>
      ) : rule ? (
        <pre className="plain">{rule}</pre>
      ) : (
        <p className="muted">rule unavailable</p>
      )}
    </section>
  )
}

export function RunDetail({ id, active }: { id: string; active?: string | null }) {
  const { value: d, error } = useApi<Detail>("/runs/" + id, active === id ? 2000 : 0)
  if (error)
    return (
      <>
        <ErrorLine>{error}</ErrorLine>
        <a href="#/history">[ history ]</a>
      </>
    )
  if (!d) return <Loading label="opening run" />
  const facts = d.advisory
  return (
    <>
      <div className="eyebrow">run / {id}</div>
      <div className="flex-line">
        <h1>
          run detail
          <span aria-hidden="true" className="cursor">
            _
          </span>
        </h1>
        {d.rule && (
          <div className="flex-line">
            {d.status === "complete" && (
              <a className="outline" href={apiRoot + "/runs/" + id + "/report.pdf"} download>
                [ analyst pdf ]
              </a>
            )}
            <a className="outline" href={apiRoot + "/runs/" + id + "/rule"} download="rule.yml">
              [ download rule.yml ]
            </a>
          </div>
        )}
      </div>
      <p className="subtitle">
        {time(d.started)} utc / {d.mode?.toLowerCase()} / {d.status}
        {d.selected_attempt
          ? " / selected attempt " + num(d.selected_attempt) + " of " + num(d.attempts.length)
          : ""}
      </p>
      {d.status === "running" && active === id && (
        <a href={"#/runs/" + id + "/live"}>[ live progress ]</a>
      )}
      {d.status === "interrupted" && (
        <ErrorLine>run interrupted. no active worker is attached.</ErrorLine>
      )}
      {d.status === "failed" && (
        <ErrorLine>
          failed during {d.failed_stage ?? "run"}
          {d.error ? " / " + d.error : ""}
        </ErrorLine>
      )}
      {d.warnings.map((w) => (
        <ErrorLine key={w}>{w}</ErrorLine>
      ))}
      <section>
        <Heading>held-out results</Heading>
        {d.held_out ? (
          <>
            <Metrics counts={d.held_out} />
            <Confidence counts={d.held_out} />
          </>
        ) : (
          <p className="muted">no held-out scores recorded.</p>
        )}
      </section>
      {d.status === "complete" &&
        d.selected_attempt &&
        d.rule &&
        (d.has_logs ? (
          <Comparison run={id} attempt={d.selected_attempt} />
        ) : (
          <p className="note">comparison unavailable / both original log files are required.</p>
        ))}
      {d.status === "complete" && d.selected_attempt && d.rule && (
        <RuleExport run={id} attempt={d.selected_attempt} />
      )}
      {d.grade && (
        <details className="comparison">
          <summary>
            rule quality / {d.grade.score} of {d.grade.checks.length} checks passed
          </summary>
          <p className="note">
            one point per structural check. export checks only test local rendering. review actual
            performance separately.
          </p>
          {d.grade.checks.map((c) => (
            <p key={c.test}>
              [{c.passed ? "#" : "!"}] {c.area} / {c.passed ? "pass" : "review"} / {c.test}
            </p>
          ))}
        </details>
      )}
      {d.status === "complete" && d.rule && <Approval run={id} />}
      {d.status === "complete" && d.has_logs && <Correlation run={id} />}
      {d.status === "complete" && d.has_logs && <Investigation run={id} />}
      {d.status === "complete" && d.has_logs && d.rule && <Optimization run={id} />}
      {d.status === "complete" && d.has_logs && <Recommendations run={id} />}
      {(d.held_out || d.attempts.some((a) => a.training)) && <Events detail={d} />}
      {facts && (
        <section>
          <Heading>extracted facts</Heading>
          <dl className="facts">
            <dt>product</dt>
            <dd>{facts.product}</dd>
            <dt>versions</dt>
            <dd>{facts.versions.join(", ") || "unknown"}</dd>
            <dt>expected traces</dt>
            <dd>{facts.expected_log_traces.join("\n") || "none recorded"}</dd>
          </dl>
        </section>
      )}
      {(d.rule || d.attempts.length > 0) && <Rule detail={d} />}
      <section>
        <Heading>training history</Heading>
        <Attempts rows={d.attempts} selected={d.selected_attempt} />
        <p className="note">
          selection minimizes training errors, then misses, then attempt number.
        </p>
      </section>
    </>
  )
}
