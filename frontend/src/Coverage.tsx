import { useState } from "react"
import { useApi } from "./api"
import { ErrorLine, Loading, Heading } from "./common"
type Entry = { name: string; version: number; run: string; techniques: string[] }
export function Coverage() {
  const catalog = useApi<Record<string, string>>("/techniques")
  const rules = useApi<Entry[]>("/library")
  const [gaps, setGaps] = useState(false)
  if (catalog.error || rules.error) return <ErrorLine>{catalog.error || rules.error}</ErrorLine>
  if (!catalog.value || !rules.value) return <Loading label="checking approved mappings" />
  const latest = new Map<string, Entry>()
  for (const r of rules.value)
    if ((latest.get(r.name)?.version ?? 0) < r.version) latest.set(r.name, r)
  const active = [...latest.values()]
  const unmapped = active.filter((r) => !r.techniques.length)
  const rows = Object.entries(catalog.value).map(([id, label]) => ({
    id,
    label,
    rules: active.filter((r) => r.techniques.includes(id)),
  }))
  const covered = rows.filter((r) => r.rules.length).length
  const tactics = [...new Set(rows.flatMap((r) => r.label.split(" / ")[1].split(", ")))]
  function links(entries: Entry[]) {
    return entries.map((r) => (
      <a key={r.name} className="text-link" href={"#/runs/" + r.run}>
        [ {r.name} v{r.version} ]{" "}
      </a>
    ))
  }
  return (
    <>
      <h1>
        coverage
        <span className="cursor" aria-hidden="true">
          _
        </span>
      </h1>
      <p className="subtitle">
        latest approved version per rule / {active.length} rules / local ATT&amp;CK subset only.
        analyst mappings describe intent and do not prove detection.
      </p>
      <section>
        <Heading>technique coverage</Heading>
        <p>
          [{"#".repeat(covered)}
          {".".repeat(rows.length - covered)}] {covered}/{rows.length} mapped /{" "}
          {rows.length - covered} gaps
        </p>
        <p className="note"># mapped / . unmapped / a technique can belong to several tactics</p>
        {tactics.map((t) => {
          const group = rows.filter((r) => r.label.split(" / ")[1].split(", ").includes(t))
          const n = group.filter((r) => r.rules.length).length
          return (
            <div className="flex-line import-row" key={t}>
              <span>{t}</span>
              <span>
                [{"#".repeat(n)}
                {".".repeat(group.length - n)}] {n}/{group.length} mapped
              </span>
            </div>
          )
        })}
      </section>
      <section>
        <div className="flex-line">
          <Heading>techniques and source runs</Heading>
          <button aria-pressed={gaps} onClick={() => setGaps(!gaps)}>
            [{gaps ? "#" : " "}] gaps only
          </button>
        </div>
        {rows
          .filter((r) => !gaps || !r.rules.length)
          .map((r) => (
            <div key={r.id} className="import-row">
              <p>
                [{r.rules.length ? "#" : "."}] {r.id} / {r.label}
              </p>
              {r.rules.length ? links(r.rules) : <p className="muted">gap / no approved mapping</p>}
            </div>
          ))}
        {gaps && covered === rows.length && <p>no gaps in this subset</p>}
      </section>
      <section>
        <Heading>rules without mappings</Heading>
        {links(unmapped)}
        {!unmapped.length && <p>none</p>}
        <p className="note">
          <a href="#/rules">[ open rule library ]</a>
        </p>
      </section>
    </>
  )
}
