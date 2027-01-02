import { Plugins } from "./Plugins"
import { useState, type FormEvent } from "react"
import { api, useApi } from "./api"
import { ErrorLine, Loading } from "./common"

const formats = {
  splunk: {
    name: "splunk / spl",
    source: "index",
    hint: "use a lowercase index name with digits, underscores or hyphens.",
  },
  elastic: {
    name: "elastic / query dsl",
    source: "",
    hint: "map strings to keyword fields. this JSON search body leaves the index to you.",
  },
  sentinel: {
    name: "sentinel / kql",
    source: "table",
    hint: "use a table name with letters, digits or underscores.",
  },
}
type Target = keyof typeof formats
type Output = { query: string; filename: string }

function ExportForm({ path, target }: { path: string; target: Target }) {
  const { value, error } = useApi<{ fields: string[] }>(path)
  const [result, setResult] = useState<Output>()
  const [problem, setProblem] = useState("")
  const [busy, setBusy] = useState(false)
  const [source, setSource] = useState("")
  const format = formats[target]

  async function preview(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (!value) return
    const form = new FormData(e.currentTarget)
    const mapping = Object.fromEntries(
      value.fields.map((field, i) => [field, String(form.get("field-" + i)).trim()]),
    )
    setBusy(true)
    setProblem("")
    setResult(undefined)
    try {
      setResult(await api<Output>(path, JSON.stringify({ target, source: source.trim(), mapping })))
    } catch (err) {
      setProblem((err as Error).message)
    } finally {
      setBusy(false)
    }
  }
  function download() {
    if (!result) return
    const url = URL.createObjectURL(
      new Blob([result.query], {
        type: target === "elastic" ? "application/json" : "text/plain;charset=utf-8",
      }),
    )
    const link = document.createElement("a")
    link.href = url
    link.download = result.filename
    link.click()
    window.setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  if (error) return <ErrorLine>{error}</ErrorLine>
  if (!value) return <Loading label="checking the final rule" />
  const fragment = !!format.source && !source.trim()
  return (
    <>
      <form
        onSubmit={preview}
        onChange={() => {
          setResult(undefined)
          setProblem("")
        }}
      >
        <p className="note">
          {format.hint}{" "}
          {format.source && "leave blank for a filter to append to an existing search."}
        </p>
        <fieldset disabled={busy}>
          {format.source && (
            <label>
              {format.source} (optional)
              <input
                value={source}
                onChange={(e) => setSource(e.target.value)}
                maxLength={128}
                placeholder="filter only"
                spellCheck={false}
              />
            </label>
          )}
          <div className="eyebrow">sigma field -&gt; destination field</div>
          {value.fields.map((field, i) => (
            <label key={field}>
              <span>{field}</span>
              <input
                name={"field-" + i}
                defaultValue={field}
                required
                maxLength={128}
                spellCheck={false}
              />
            </label>
          ))}
          <button className="outline">[ preview query ]</button>
        </fieldset>
      </form>
      {busy && <Loading label="preparing preview" />}
      {problem && <ErrorLine>{problem}</ErrorLine>}
      {result && (
        <div className="export-preview">
          <p role="status">
            {format.name} / {fragment ? "filter only" : "query preview"}
          </p>
          <pre className="plain">{result.query}</pre>
          <p className="note">
            check field types, case handling and scope before use. this query hasn’t been run on the
            destination platform.
          </p>
          <button className="outline" onClick={download}>
            [ download {result.filename} ]
          </button>
        </div>
      )}
    </>
  )
}

export function RuleExport({ run, attempt }: { run: string; attempt: number }) {
  const [open, setOpen] = useState(false)
  const [target, setTarget] = useState<Target>("splunk")
  return (
    <details
      className="comparison rule-export"
      onToggle={(e) => {
        if (e.currentTarget.open) setOpen(true)
      }}
    >
      <summary>export final rule / splunk, elastic, sentinel</summary>
      <p className="note">
        selected attempt {String(attempt).padStart(2, "0")} / local download only. review notes and
        business exceptions stay in this run.
      </p>
      <div className="tabs" role="group" aria-label="query format">
        {(Object.keys(formats) as Target[]).map((key) => (
          <button key={key} aria-pressed={target === key} onClick={() => setTarget(key)}>
            {formats[key].name}
          </button>
        ))}
      </div>
      {open && <Plugins run={run} />}
      {open && <ExportForm key={target} path={"/runs/" + run + "/export"} target={target} />}
    </details>
  )
}
