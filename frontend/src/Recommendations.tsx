import { useState } from "react"
import { api, type Counts } from "./api"
import { Loading, ErrorLine } from "./common"
type Match = {
  name: string
  version: number
  source: string
  words: string[]
  fields: string[]
  counts?: Counts
  error?: string
}
export function Recommendations({ run }: { run: string }) {
  const [data, setData] = useState<{ eligible: number; items: Match[] }>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  async function check() {
    setData(undefined)
    setBusy(true)
    setError("")
    try {
      setData(await api("/runs/" + run + "/recommend", "{}"))
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <details className="comparison">
      <summary>related approved rules</summary>
      <p className="note">
        replay up to five latest versions from other runs with compatible training fields. ranked by
        shared advisory words. matches do not change the selected rule.
      </p>
      <button disabled={busy} onClick={check} className="outline">
        [ find candidates ]
      </button>
      {busy && <Loading />}
      {error && <ErrorLine>{error}</ErrorLine>}
      {data && (
        <>
          <p>
            {data.eligible} compatible / {data.items.length} tested
          </p>
          {data.items.map((r) => (
            <div key={r.name} className="import-row">
              <a href={"#/runs/" + r.source}>
                [ {r.name} v{r.version} ]
              </a>
              <p>fields / {r.fields.join(", ")}</p>
              <p>shared words / {r.words.join(", ") || "none"}</p>
              {r.error && <ErrorLine>{r.error}</ErrorLine>}
              {r.counts && (
                <p>
                  training / {r.counts.detected} detected / {r.counts.missed} missed /{" "}
                  {r.counts.flagged} flagged
                </p>
              )}
            </div>
          ))}
        </>
      )}
    </details>
  )
}
