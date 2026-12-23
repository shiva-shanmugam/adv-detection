import { useState } from "react"
import { useApi, type Summary } from "./api"
import { Bar, ErrorLine, Heading, Loading, short, time } from "./common"

export function History({ active }: { active?: string | null }) {
  const { value, error, refresh } = useApi<Summary[]>("/runs", active ? 2000 : 0)
  const [filter, setFilter] = useState("all")
  const completed =
    value
      ?.filter((r) => r.status === "complete" && r.held_out)
      .slice(0, 6)
      .reverse() ?? []
  const rows = value?.filter((r) => filter === "all" || r.status === filter)
  return (
    <>
      <div className="flex-line">
        <h1>
          history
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
      ) : !value ? (
        <Loading />
      ) : !value.length ? (
        <section>
          no saved runs yet.{" "}
          <a href="#/" className="text-link">
            [ new run ]
          </a>
        </section>
      ) : (
        <>
          {completed.length > 0 && (
            <section>
              <Heading>held-out detection trend</Heading>
              <div className="trend">
                {completed.map((r) => {
                  const c = r.held_out!
                  return (
                    <a href={"#/runs/" + r.id} key={r.id}>
                      <span>{short(r.id)}</span>
                      <Bar count={c.detected} total={c.detected + c.missed} />
                      <span className="attempt-trend">
                        training errors{" "}
                        {r.attempts
                          .map((a) => (a.training ? a.training.missed + a.training.flagged : "--"))
                          .join(" -> ")}
                      </span>
                    </a>
                  )
                })}
              </div>
              <p className="legend">
                detected / malicious · latest {completed.length} completed · oldest to newest
              </p>
            </section>
          )}
          <section>
            <Heading>saved runs / {value.length}</Heading>
            <div className="tabs">
              {[
                "all",
                ...new Set([...value.map((r) => r.status), ...(filter === "all" ? [] : [filter])]),
              ].map((name) => (
                <button key={name} onClick={() => setFilter(name)} aria-pressed={name === filter}>
                  {name}
                </button>
              ))}
            </div>
            <div className="history-table">
              <div className="history-row history-labels" aria-hidden="true">
                <span>run / utc</span>
                <span>status</span>
                <span>detected</span>
                <span>missed</span>
                <span>flagged</span>
                <span>attempts</span>
              </div>
              {rows?.map((r) => {
                const c = r.held_out
                const isLive = active === r.id
                return (
                  <a
                    key={r.id}
                    className="history-row"
                    href={"#/runs/" + r.id + (isLive ? "/live" : "")}
                  >
                    <div>
                      {time(r.started)}
                      <small>
                        {short(r.id)}
                        {r.mode ? " / " + r.mode.toLowerCase() : ""}
                      </small>
                    </div>
                    <span
                      className={
                        ["failed", "unreadable", "interrupted"].includes(r.status)
                          ? "attention"
                          : ""
                      }
                    >
                      {r.status}
                    </span>
                    <span>
                      <span className="mobile-label">detected </span>
                      {c ? c.detected + "/" + (c.detected + c.missed) : "--"}
                    </span>
                    <span className={c?.missed ? "attention" : ""}>
                      <span className="mobile-label">missed </span>
                      {c?.missed ?? "--"}
                    </span>
                    <span className={c?.flagged ? "attention" : ""}>
                      <span className="mobile-label">flagged </span>
                      {c?.flagged ?? "--"}
                    </span>
                    <span>
                      <span className="mobile-label">attempts </span>
                      {r.status === "unreadable" || isLive ? "--" : r.attempts.length}
                    </span>
                    <span className="open-link">[ {isLive ? "live" : "open"} ]</span>
                  </a>
                )
              })}
              {!rows?.length && <p>no matching runs</p>}
            </div>
          </section>
        </>
      )}
    </>
  )
}
