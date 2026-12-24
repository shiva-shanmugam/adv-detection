import { useState } from "react"
import { api, type Review } from "./api"
import { ErrorLine, Loading, num, time } from "./common"

export const statusLabels = {
  investigating: "investigating",
  confirmed: "confirmed false positive",
  exception: "business exception",
}

type Props = {
  run: string
  attempt: number
  event: string
  saved?: Review | null
  onSave: () => void
}

export function AnalystReview({ run, attempt, event, saved, onSave }: Props) {
  const [editing, setEditing] = useState(!saved)
  const [status, setStatus] = useState<Review["status"]>(saved?.status ?? "investigating")
  const [note, setNote] = useState(saved?.note ?? "")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [clearing, setClearing] = useState(false)
  const exception = status === "exception"

  async function submit(clear: boolean) {
    setError("")
    setBusy(true)
    try {
      await api(
        "/runs/" + run + "/reviews" + (attempt ? "?attempt=" + attempt : ""),
        JSON.stringify({
          event_id: event,
          previous: saved?.updated ?? null,
          decision: clear ? null : { status, note: note.trim() },
        }),
      )
      onSave()
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="review" role="region" aria-label="analyst review">
      <div className="flex-line">
        <h3>analyst review</h3>
        <span className="muted">
          {attempt ? "training / " + num(attempt) : "held-out"} / {event}
        </span>
      </div>
      <p className="note">
        saved locally for this event only. scores and future rules stay unchanged.
      </p>
      {saved && !editing ? (
        <>
          <div role="status">
            {statusLabels[saved.status]}{" "}
            <span className="muted">/ saved {time(saved.updated)} utc</span>
          </div>
          {saved.note && <p className="review-note">{saved.note}</p>}
          <div className="review-actions">
            {clearing ? (
              <>
                <span>remove this decision and note?</span>
                <button disabled={busy} onClick={() => submit(true)} className="attention">
                  [ remove review ]
                </button>
                <button disabled={busy} onClick={() => setClearing(false)}>
                  [ cancel ]
                </button>
              </>
            ) : (
              <>
                <button onClick={() => setEditing(true)}>[ edit review ]</button>
                <button onClick={() => setClearing(true)}>[ clear ]</button>
              </>
            )}
          </div>
        </>
      ) : (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            void submit(false)
          }}
        >
          <fieldset disabled={busy}>
            <legend>decision</legend>
            {(Object.keys(statusLabels) as Review["status"][]).map((key) => (
              <label key={key}>
                <input
                  type="radio"
                  name="decision"
                  checked={status === key}
                  onChange={() => setStatus(key)}
                />
                <span aria-hidden="true">{status === key ? "[#]" : "[ ]"}</span> {statusLabels[key]}
              </label>
            ))}
          </fieldset>
          <label htmlFor="review-note">
            {exception ? "reason for exception (required)" : "analyst note (optional)"}
          </label>
          <textarea
            id="review-note"
            value={note}
            onChange={(e) => setNote(e.target.value)}
            rows={3}
            maxLength={1000}
            required={exception}
            disabled={busy}
            placeholder={
              exception
                ? "record the approval, scope and ticket reference"
                : "add context or follow-up steps"
            }
          />
          <div className="review-actions">
            <button className="outline" disabled={busy || (exception && !note.trim())}>
              [ save review ]
            </button>
            {saved && (
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  setEditing(false)
                  setStatus(saved.status)
                  setNote(saved.note)
                  setError("")
                }}
              >
                [ cancel ]
              </button>
            )}
            <span className="muted">{note.length}/1000</span>
          </div>
        </form>
      )}
      {busy && <Loading label="saving review" />}
      {error && <ErrorLine>{error}</ErrorLine>}
    </div>
  )
}
