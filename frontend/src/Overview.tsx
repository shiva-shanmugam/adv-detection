import { useApi } from "./api"
import { ErrorLine, Heading, Loading, short } from "./common"
type Stats = {
  runs: number
  completed: number
  detected: number
  missed: number
  pending: number
  pins: number
  rules: number
  mapped: number
  total: number
  issues: { run: string; reason: string }[]
  issue_count: number
  unavailable: number
}
function Bar({ label, n, total, href }: { label: string; n: number; total: number; href: string }) {
  const size = total ? Math.round((n / total) * 16) : 0
  return (
    <a className="flex-line import-row" href={href}>
      <span>{label}</span>
      <span>
        [{total ? "#".repeat(size) + ".".repeat(16 - size) : "-".repeat(16)}] {n}/{total}{" "}
        {total ? Math.round((n * 100) / total) + "%" : "n/a"}
      </span>
    </a>
  )
}
export function Overview() {
  const { value: s, error, refresh } = useApi<Stats>("/overview")
  if (error) return <ErrorLine>{error}</ErrorLine>
  if (!s) return <Loading />
  return (
    <>
      <div className="flex-line">
        <h1>
          command center
          <span className="cursor" aria-hidden="true">
            _
          </span>
        </h1>
        <button className="outline" onClick={refresh}>
          [ refresh ]
        </button>
      </div>
      <p className="subtitle">
        {s.rules} approved rules / {s.pins} pinned events / {s.pending} unresolved held-out flags
      </p>
      {s.unavailable > 0 && (
        <ErrorLine>partial totals / annotations unavailable for {s.unavailable} runs</ErrorLine>
      )}
      <section>
        <Heading>detection health</Heading>
        <Bar label="completed runs" n={s.completed} total={s.runs} href="#/history" />
        <Bar
          label="held-out attacks detected"
          n={s.detected}
          total={s.detected + s.missed}
          href="#/analytics"
        />
        <Bar label="techniques mapped" n={s.mapped} total={s.total} href="#/coverage" />
        <p className="note">
          # measured share / . remainder / - unavailable. completed runs include repeat evaluations.
          mapping counts use the local catalog.
        </p>
      </section>
      <section>
        <Heading>attention and investigations</Heading>
        {!s.runs ? (
          <p>no runs yet</p>
        ) : !s.issue_count ? (
          <p>no recorded items</p>
        ) : (
          <p className="note">
            {s.issues.length} of {s.issue_count} items / newest first
          </p>
        )}
        {s.issues.map((i) => (
          <a key={i.run + i.reason} className="import-row flex-line" href={"#/runs/" + i.run}>
            <span>{i.reason}</span>
            <span>[ {short(i.run)} ]</span>
          </a>
        ))}
      </section>
      <div className="comparison flex-line">
        <a href="#/">[ new run ]</a>
        <a href="#/rules">[ knowledge and rules ]</a>
        <a href="#/batches">[ batch history ]</a>
      </div>
    </>
  )
}
