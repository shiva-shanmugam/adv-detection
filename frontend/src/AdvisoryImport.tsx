import { useState } from "react"
import { api } from "./api"
import { ErrorLine, Heading, Loading } from "./common"

type Result = { source: string; records: { ids: string[]; text: string }[] }
type Props = { cancel: () => void; apply: (file: File) => void }

export function AdvisoryImport({ cancel, apply }: Props) {
  const [result, setResult] = useState<Result>()
  const [edits, setEdits] = useState<string[]>([])
  const [index, setIndex] = useState(0)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const text = edits[index] ?? ""
  const bytes = new TextEncoder().encode(text).length
  const problem = !text.trim()
    ? "enter advisory text"
    : bytes > 16384
      ? "shorten the text to 16 KiB before applying"
      : ""
  async function read(file: File) {
    setBusy(true)
    setError("")
    setResult(undefined)
    setEdits([])
    setIndex(0)
    try {
      if (file.size > 2 * 1024 ** 2) throw new Error("file exceeds 2 MiB")
      const data = await api<Result>("/import/advisory", file)
      setResult(data)
      setEdits(data.records.map((r) => r.text))
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <>
      <div className="flex-line">
        <h1>
          import advisory
          <span className="cursor" aria-hidden="true">
            _
          </span>
        </h1>
        <button className="outline" onClick={cancel}>
          [ cancel ]
        </button>
      </div>
      <section>
        <Heading>01 / local advisory</Heading>
        <p className="note">
          cve json 5 / nvd json / csaf 2.0 / vendor json or text. up to 2 MiB and 100 records. no
          links are opened. applying replaces only the advisory.
        </p>
        <div className="tools">
          <div className="file-button">
            [ choose advisory file ]
            <input
              type="file"
              aria-label="choose advisory file"
              disabled={busy}
              onChange={(e) => {
                const file = e.target.files?.[0]
                if (file) void read(file)
                e.target.value = ""
              }}
            />
          </div>
          {busy && <Loading label="reading advisory" />}
          {error && <ErrorLine>{error}</ErrorLine>}
        </div>
      </section>
      {result && (
        <section>
          <Heading>02 / review advisory</Heading>
          <div className="tools">
            <p>
              {result.source} / {result.records.length}{" "}
              {result.records.length === 1 ? "record" : "records"}
            </p>
            {result.records.length > 1 && (
              <label>
                source record
                <select value={index} onChange={(e) => setIndex(Number(e.target.value))}>
                  {result.records.map((record, i) => (
                    <option key={i} value={i}>
                      {i + 1} / {record.ids[0] || "no cve id"}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <p>source cve ids / {result.records[index].ids.join(", ") || "none found"}</p>
            <p className="note">
              check the selected facts against the original, including versions, exclusions and log
              traces. keep held-out evidence out of this text. only this draft becomes the advisory
              when you apply it. model extraction starts when you start the run.
            </p>
            <label className="advisory-editor">
              advisory text
              <textarea
                rows={12}
                spellCheck={false}
                value={text}
                onChange={(e) => setEdits(edits.map((v, i) => (i === index ? e.target.value : v)))}
              />
            </label>
            <span aria-live="polite">{bytes} / 16384 bytes</span>
            {problem && <ErrorLine>{problem}</ErrorLine>}
            <div className="flex-line">
              <button
                disabled={text === result.records[index].text}
                onClick={() =>
                  setEdits(edits.map((v, i) => (i === index ? result.records[index].text : v)))
                }
              >
                [ restore text ]
              </button>
              <button
                className="outline"
                disabled={!!problem}
                onClick={() => apply(new File([text], "advisory.txt", { type: "text/plain" }))}
              >
                [ use advisory ]
              </button>
            </div>
          </div>
        </section>
      )}
    </>
  )
}
