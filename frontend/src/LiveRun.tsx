import { apiRoot } from "./api"
import { useEffect, useState } from "react"
import type { Progress, Step } from "./api"
import { Attempts, ErrorLine, Heading, Loading, num } from "./common"

const labels: Record<Step["stage"], string> = {
  extract: "extracting advisory facts",
  draft: "drafting the first rule",
  test: "validating and testing on training events",
  scored: "training results saved",
  rejected: "candidate rejected",
  revise: "revising the rule",
  held_out: "testing the selected rule on held-out events",
}
const stages = ["extract", "draft", "test", "revise"] as const
function Pipeline({ progress }: { progress: Progress }) {
  const { events, status } = progress
  const last = events.at(-1)
  return (
    <>
      <ol className="pipeline">
        {stages.map((stage) => {
          const active = last?.stage === stage
          const seen = events.some((e) => e.stage === stage)
          const failed = active && status === "failed"
          const mark = failed ? "!" : active && status === "running" ? "@" : seen ? "#" : " "
          return (
            <li key={stage} className={failed ? "attention" : mark === "@" ? "active" : ""}>
              <span>
                [{mark}] {stage}
              </span>
            </li>
          )
        })}
      </ol>
      <p className="legend stage-key">
        <span>[#] visited</span>
        <span>[@] active</span>
        <span>[ ] pending</span>
        <span>[!] failed</span>
      </p>
    </>
  )
}

export function LiveRun({ id }: { id: string }) {
  const [progress, setProgress] = useState<Progress>()
  const [error, setError] = useState("")
  useEffect(() => {
    const source = new EventSource(apiRoot + "/runs/" + id + "/progress")
    source.onmessage = (event) => {
      const current: Progress = JSON.parse(event.data)
      setError("")
      setProgress(current)
      if (current.status !== "running") {
        source.close()
        if (current.status === "complete") window.location.replace("#/runs/" + id)
      }
    }
    source.onerror = () =>
      setError(
        source.readyState === EventSource.CLOSED
          ? "live progress unavailable"
          : "connection interrupted. reconnecting...",
      )
    return () => source.close()
  }, [id])
  const events = progress?.events ?? []
  const latest = events.at(-1)
  const results = events.filter((e) => e.stage === "scored" || e.stage === "rejected")
  return (
    <>
      <div className="eyebrow">run / {id}</div>
      <h1>
        live run
        <span className="cursor" aria-hidden="true">
          _
        </span>
      </h1>
      {error && <ErrorLine>{error}</ErrorLine>}
      {progress ? (
        <>
          <section aria-label="progress">
            <div className="flex-line">
              {progress.status === "running" && !error ? (
                <Loading label={latest ? labels[latest.stage] : "validating input"} />
              ) : (
                <span>{progress.status}</span>
              )}
              {latest?.attempt && (
                <span>
                  {latest.stage === "held_out"
                    ? "selected attempt " + num(latest.attempt)
                    : "attempt " + num(latest.attempt) + " / " + num(progress.tries)}
                </span>
              )}
            </div>
            <Pipeline progress={progress} />
            {progress.error && <ErrorLine>{progress.error}</ErrorLine>}
          </section>
          <section>
            <Heading>training history</Heading>
            <Attempts
              rows={results}
              selected={latest?.stage === "held_out" ? latest.attempt : undefined}
            />
          </section>
          <section>
            <Heading>activity</Heading>
            <ol className="activity">
              {events.map((e, i) => (
                <li key={i} className={e.error ? "attention" : ""}>
                  <span className="muted">{e.attempt ? "try " + num(e.attempt) : "input "}</span>
                  <span>
                    {labels[e.stage]}
                    {e.error ? " / " + e.error : ""}
                  </span>
                </li>
              ))}
            </ol>
            {!events.some((e) => e.stage === "held_out") && (
              <p className="muted">held-out evaluation has not started.</p>
            )}
          </section>
        </>
      ) : (
        !error && <Loading label="connecting to run" />
      )}
      <a className="text-link" href={"#/runs/" + id}>
        [ view run details ]
      </a>
    </>
  )
}
