import { useState, type FormEvent } from "react"
import { api } from "./api"
import { ErrorLine, Loading } from "./common"
type Results = {
  total: number
  skipped: number
  items: {
    kind: string
    title: string
    matched: string[]
    run: string
    body: string
    shortened: boolean
  }[]
}
export function Knowledge() {
  const [data, setData] = useState<Results>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  async function search(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const text = new FormData(e.currentTarget).get("query")
    setData(undefined)
    setBusy(true)
    setError("")
    try {
      setData(await api<Results>("/knowledge", JSON.stringify({ text })))
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <details className="comparison">
      <summary>local knowledge / advisories and rules</summary>
      <form className="tools" onSubmit={search} onChange={() => setData(undefined)}>
        <label>
          product, version, technique or field
          <input type="search" required name="query" maxLength={512} disabled={busy} />
        </label>
        <button className="outline" disabled={busy}>
          [ search knowledge ]
        </button>
      </form>
      {busy && <Loading />}
      {error && <ErrorLine>{error}</ErrorLine>}
      {data && (
        <>
          <p>
            {data.items.length} of {data.total} matches / {data.skipped} unreadable advisories
          </p>
          {data.items.map((r, i) => (
            <details className="import-row" key={i}>
              <summary>
                {r.kind} / {r.title} / matched {r.matched.join(", ")}
              </summary>
              <pre className="plain">{r.body}</pre>
              {r.shortened && <p>preview limited to 4096 characters</p>}
              <a className="text-link" href={"#/runs/" + r.run}>
                [ source run ]
              </a>
            </details>
          ))}
        </>
      )}
    </details>
  )
}
