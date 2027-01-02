import { apiRoot } from "./api"
import { useState, type FormEvent } from "react"
import { api } from "./api"
import { ErrorLine, Loading } from "./common"
type Item = {
  id: string
  position: number
  stamp: string | null
  outcome: string
  line: string
  note?: { pinned: boolean; text: string; updated: string }
}
type Page = { total: number; items: Item[] }
export function Investigation({ run }: { run: string }) {
  const [page, setPage] = useState<Page>()
  const [offset, setOffset] = useState(0)
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const [query, setQuery] = useState<Record<string, unknown>>({})
  const [message, setMessage] = useState("")
  const url = "/runs/" + run
  async function load(q: typeof query, n: number) {
    setBusy(true)
    setError("")
    setPage(undefined)
    setQuery(q)
    setOffset(n)
    try {
      setPage(await api<Page>(url + "/timeline", JSON.stringify({ ...q, offset: n })))
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  function search(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    setMessage("")
    const data = new FormData(e.currentTarget)
    void load(
      { ...Object.fromEntries(data), time: data.get("time") || null, pinned: data.has("pinned") },
      0,
    )
  }
  async function save(e: FormEvent<HTMLFormElement>, r: Item) {
    e.preventDefault()
    const data = new FormData(e.currentTarget)
    setBusy(true)
    setMessage("")
    setError("")
    try {
      await api(
        url + "/notes",
        JSON.stringify({
          event_id: r.id,
          split: query.split,
          text: data.get("text"),
          pinned: data.has("pinned"),
          previous: r.note?.updated ?? null,
        }),
      )
      setMessage("saved / " + r.id)
      await load(query, offset)
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <details className="comparison">
      <summary>investigate events</summary>
      <p className="note">
        private report / includes pinned JSON records, their notes and decisions, assessment PDF,
        rule and checksums. up to 200 pins per split and 8 MiB of event text.
      </p>
      <a className="outline" href={apiRoot + url + "/investigation.zip"} download>
        [ download evidence report ]
      </a>
      <p className="note">
        selected rule / file order or earliest time first. missing times appear last. search ids,
        event text and local notes. pins and notes stay outside evaluation.
      </p>
      <form
        onSubmit={search}
        onChange={() => {
          setPage(undefined)
          setMessage("")
        }}
      >
        <fieldset className="query-grid" disabled={busy}>
          <label>
            split
            <select name="split">
              <option>training</option>
              <option>held-out</option>
            </select>
          </label>
          <label>
            outcome
            <select name="outcome">
              <option value="">all</option>
              {["detected", "missed", "flagged", "benign_clear"].map((o) => (
                <option key={o}>{o}</option>
              ))}
            </select>
          </label>
          <label>
            time field
            <input name="time" placeholder="optional / EventTime" maxLength={64} />
          </label>
          <label>
            search
            <input name="text" maxLength={256} />
          </label>
          <label>
            pinned evidence only
            <input type="checkbox" name="pinned" />
          </label>
          <button className="outline">[ show timeline ]</button>
        </fieldset>
      </form>
      {busy && <Loading />}
      {error && <ErrorLine>{error}</ErrorLine>}
      {message && <p role="status">{message}</p>}
      {page && (
        <>
          <div className="flex-line">
            <button disabled={busy || !offset} onClick={() => load(query, offset - 20)}>
              [ prev ]
            </button>
            <span>
              {page.items.length ? offset + 1 + "–" + (offset + page.items.length) : 0} /{" "}
              {page.total} records
            </span>
            <button
              disabled={busy || offset + 20 >= page.total}
              onClick={() => load(query, offset + 20)}
            >
              [ next ]
            </button>
          </div>
          {page.items.map((r) => (
            <details className="import-row" key={r.id}>
              <summary>
                {r.note?.pinned ? "[#] pinned / " : ""}
                {r.stamp ?? (query.time ? "unknown time" : "row " + r.position)} / {r.id} /{" "}
                {r.outcome}
                {r.note?.text ? " / note" : ""}
              </summary>
              <pre className="plain">{r.line}</pre>
              <form className="tools" onSubmit={(e) => save(e, r)}>
                <label>
                  <input type="checkbox" name="pinned" defaultChecked={r.note?.pinned} /> pin
                  evidence
                </label>
                <label>
                  analyst note
                  <textarea name="text" rows={3} maxLength={1000} defaultValue={r.note?.text} />
                </label>
                <button className="outline" disabled={busy}>
                  [ save evidence ]
                </button>
              </form>
            </details>
          ))}
        </>
      )}
    </details>
  )
}
