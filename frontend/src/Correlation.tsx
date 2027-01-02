import { useState, type FormEvent } from "react"
import { api } from "./api"
import { ErrorLine, Loading } from "./common"

type Result = {
  count: number
  skipped: number
  matches: { first: string; second: string; group: string; distance: number }[]
}
export function Correlation({ run }: { run: string }) {
  const [result, setResult] = useState<Result>()
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const [timed, setTimed] = useState(false)
  async function search(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const fields = Object.fromEntries(new FormData(e.currentTarget))
    setBusy(true)
    setResult(undefined)
    setError("")
    try {
      setResult(
        await api<Result>(
          "/runs/" + run + "/correlate",
          JSON.stringify({ ...fields, time: fields.time || null, window: Number(fields.window) }),
        ),
      )
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }
  const units = timed ? "seconds" : "rows"
  return (
    <details className="comparison">
      <summary>correlate events</summary>
      <p className="note">
        find the nearest earlier event for each second step with the same group value. exact matches
        in one split only. this search leaves scores unchanged.
      </p>
      <form
        onSubmit={search}
        onChange={() => {
          setResult(undefined)
          setError("")
        }}
      >
        <fieldset disabled={busy} className="query-grid">
          <label>
            split
            <select name="split">
              <option>training</option>
              <option>held-out</option>
            </select>
          </label>
          <label>
            group field
            <input name="group" required defaultValue="UserName" maxLength={64} />
          </label>
          <label>
            step field
            <input name="field" required defaultValue="Action" maxLength={64} />
          </label>
          <label>
            first value
            <input name="first" required maxLength={256} />
          </label>
          <label>
            second value
            <input name="second" required maxLength={256} />
          </label>
          <label>
            utc or offset time field
            <input
              name="time"
              placeholder="blank for file order"
              maxLength={64}
              onChange={(e) => setTimed(!!e.target.value)}
            />
          </label>
          <label>
            maximum gap / {units}
            <input type="number" name="window" required min={1} max={604800} defaultValue={10} />
          </label>
          <button className="outline">[ find sequences ]</button>
        </fieldset>
      </form>
      {busy && <Loading label="matching events" />}
      {error && <ErrorLine>{error}</ErrorLine>}
      {result && (
        <div aria-live="polite">
          <p>
            {result.count} sequences / {result.skipped} incomplete records skipped / showing{" "}
            {result.matches.length}
          </p>
          {result.matches.map((m) => (
            <p key={m.second} className="plain">
              group {m.group} / {m.first} -&gt; {m.second} / {m.distance} {units}
            </p>
          ))}
        </div>
      )}
    </details>
  )
}
