import { lazy, Suspense, useEffect, useState, type FormEvent } from "react"
import { api, ApiError, type Status } from "./api"
import { ErrorLine, Heading, Loading } from "./common"
import type { Example } from "./examples"
import { AdvisoryImport } from "./AdvisoryImport"
import { LogImport } from "./LogImport"
import Globe from "./Globe"

const ExampleLibrary = lazy(() => import("./ExampleLibrary"))

const inputs = [
  { key: "advisory", label: "advisory", type: "txt", limit: "16 KiB", max: 16384 },
  { key: "training", label: "training logs", type: "jsonl", limit: "32 MiB", max: 32 * 1024 ** 2 },
  { key: "held_out", label: "held-out logs", type: "jsonl", limit: "32 MiB", max: 32 * 1024 ** 2 },
] as const
type Field = (typeof inputs)[number]["key"]
type Files = Partial<Record<Field, File>>
type Audit = { duplicates: number; single_class: boolean; missing: Record<string, number> }
type Preview = {
  quality?: { training: Audit; held_out: Audit; overlap: number; conflicts: number }
} & Partial<Record<Field, { text: string; count?: number; malicious?: number }>>

function form(files: Files) {
  const data = new FormData()
  for (const [field, file] of Object.entries(files)) data.append(field, file, field)
  return data
}

export function NewRun({ status, library }: { status?: Status; library?: boolean }) {
  const [importing, setImporting] = useState<"logs" | "advisory">()
  const [files, setFiles] = useState<Files>({})
  const [exampleTitle, setExampleTitle] = useState("")
  const [preview, setPreview] = useState<Preview>({})
  const [tab, setTab] = useState<Field>("advisory")
  const [error, setError] = useState<ApiError>()
  const [checking, setChecking] = useState(false)
  const [starting, setStarting] = useState(false)
  const [tries, setTries] = useState(5)

  function select(next: Files, tab: Field, title = "") {
    setExampleTitle(title)
    setTab(tab)
    setError(undefined)
    setPreview({})
    setFiles(next)
  }

  function change(key: Field, file?: File) {
    const next = { ...files }
    if (file) next[key] = file
    else delete next[key]
    select(next, file ? key : (Object.keys(next)[0] as Field) || "advisory")
  }

  function loadExample(example: Example) {
    // Only the three inputs enter the same preview and upload path as a manual selection.
    select(
      {
        advisory: new File([example.advisory], "advisory.txt"),
        training: new File([example.training], "training.jsonl"),
        held_out: new File([example.held_out], "held-out.jsonl"),
      },
      "advisory",
      example.title,
    )
    window.location.hash = "/"
  }

  useEffect(() => {
    const controller = new AbortController()
    setChecking(false)
    if (!Object.keys(files).length) return
    for (const input of inputs) {
      const file = files[input.key]
      if (file && file.size > input.max) {
        setError(new ApiError("file exceeds " + input.limit, input.key))
        return
      }
    }
    setChecking(true)
    api<Preview>("/preview", form(files), controller.signal)
      .then((result) => {
        if (!controller.signal.aborted) setPreview(result)
      })
      .catch((err) => {
        if (!controller.signal.aborted) setError(err)
      })
      .finally(() => {
        if (!controller.signal.aborted) setChecking(false)
      })
    return () => controller.abort()
  }, [files])

  async function launch(event: FormEvent) {
    event.preventDefault()
    const missing = inputs.find((input) => !files[input.key])
    if (missing) {
      setError(new ApiError("choose a file to continue", missing.key))
      document.getElementById(missing.key)?.focus()
      return
    }
    if (!inputs.every((input) => preview[input.key])) return
    setStarting(true)
    setError(undefined)
    try {
      const result = await api<{ id: string }>("/runs?tries=" + tries, form(files))
      window.location.hash = "/runs/" + result.id + "/live"
    } catch (err) {
      setError(err as ApiError)
    } finally {
      setStarting(false)
    }
  }
  if (library) {
    return (
      <Suspense fallback={<Loading label="opening example library" />}>
        <ExampleLibrary onLoad={loadExample} hasFiles={Object.keys(files).length > 0} />
      </Suspense>
    )
  }
  if (importing === "advisory")
    return (
      <AdvisoryImport
        cancel={() => setImporting(undefined)}
        apply={(file) => {
          change("advisory", file)
          setImporting(undefined)
        }}
      />
    )
  if (importing === "logs")
    return (
      <LogImport
        cancel={() => setImporting(undefined)}
        apply={(training, held_out) => {
          select({ ...files, training, held_out }, "training")
          setImporting(undefined)
        }}
      />
    )
  const selected = preview[tab]
  return (
    <>
      <div className="home">
        <div className="intake">
          <h1>
            new run
            <span className="cursor" aria-hidden="true">
              _
            </span>
          </h1>
          <p className="subtitle">draft and test a sigma rule against labelled logs.</p>
          <div className="import-actions">
            <button disabled={starting} onClick={() => setImporting("logs")}>
              [ import logs ]
            </button>
            <button disabled={starting} onClick={() => setImporting("advisory")}>
              [ import advisory ]
            </button>
          </div>
          <form onSubmit={launch}>
            <div className="input-heading">
              <Heading>input files</Heading>
              <a href="#/examples">[ example library ]</a>
            </div>
            {exampleTitle && (
              <div className="loaded-case">
                <span role="status">example / {exampleTitle}</span>
                <button type="button" disabled={starting} onClick={() => select({}, "advisory")}>
                  [ clear ]
                </button>
              </div>
            )}
            {inputs.map(({ key, label, type, limit }) => (
              <div key={key} className="upload">
                <div className="upload-row">
                  <div className="file-label">
                    <label htmlFor={key}>{label}</label>
                    {files[key] ? (
                      <button
                        className="filename"
                        type="button"
                        disabled={!preview[key]}
                        aria-label={"preview " + files[key]?.name}
                        onClick={() => {
                          setTab(key)
                          document.getElementById("preview")?.focus()
                        }}
                        title={files[key]?.name}
                      >
                        {files[key]?.name}
                      </button>
                    ) : (
                      <small>
                        .{type} / {limit}
                      </small>
                    )}
                  </div>
                  {files[key] && (
                    <button
                      type="button"
                      className="remove"
                      disabled={starting}
                      aria-label={"remove " + label}
                      onClick={() => change(key)}
                    >
                      [x]
                    </button>
                  )}
                  <div className="file-button">
                    <span aria-hidden="true">{files[key] ? "replace file" : "+ choose file"}</span>
                    <input
                      type="file"
                      id={key}
                      accept={"." + type}
                      disabled={starting}
                      onChange={(e) => {
                        const file = e.target.files?.[0]
                        if (file) change(key, file)
                        e.target.value = ""
                      }}
                    />
                  </div>
                </div>
                {error?.field === key && <ErrorLine>{error.message}</ErrorLine>}
              </div>
            ))}
            <div className="actions">
              <div className="stepper" role="group" aria-label="maximum attempts">
                <label htmlFor="tries">max attempts</label>
                <button
                  type="button"
                  aria-label="decrease attempts"
                  onClick={() => setTries(tries - 1)}
                  disabled={starting || tries === 1}
                >
                  -
                </button>
                <output id="tries" aria-live="polite">
                  {tries}
                </output>
                <button
                  type="button"
                  aria-label="increase attempts"
                  onClick={() => setTries(tries + 1)}
                  disabled={starting || tries === 5}
                >
                  +
                </button>
              </div>
              <button
                type="submit"
                className="primary"
                disabled={
                  checking ||
                  starting ||
                  !status?.model_ready ||
                  !!status.active ||
                  !!status.benchmark ||
                  !!status.other_busy ||
                  !!status.batch ||
                  (!!error && !selected && Object.keys(files).length > 0)
                }
              >
                {starting ? (
                  <Loading label="starting" />
                ) : (
                  <>
                    start run <span aria-hidden="true">-&gt;</span>
                  </>
                )}
              </button>
            </div>
            {!status?.model_ready && status && (
              <ErrorLine>
                local model unavailable. set ADV_MODEL to a trusted GGUF file and restart.
              </ErrorLine>
            )}
            {error && !error.field && <ErrorLine>{error.message}</ErrorLine>}
            {checking && <Loading label="checking files" />}
            <p className="note">
              logs are saved locally with this run. held-out events stay out of model prompts.
            </p>
          </form>
        </div>
        <Globe />
      </div>
      {preview.quality && (
        <section>
          <Heading>data quality</Heading>
          <p className={preview.quality.overlap || preview.quality.conflicts ? "attention" : ""}>
            {preview.quality.overlap} event patterns shared across splits /{" "}
            {preview.quality.conflicts} patterns with conflicting labels
          </p>
          <p className="note">
            review possible leakage and label errors. identical fields can also reflect separate
            events. values and labels stay unchanged.
          </p>
          {(["training", "held_out"] as const).map((k) => {
            const a = preview.quality![k]
            return (
              <details className="comparison" key={k}>
                <summary>
                  {k} / {a.duplicates} repeats / {Object.keys(a.missing).length} incomplete fields{" "}
                  {a.single_class ? " / only one class" : ""}
                </summary>
                <p className="note">missing, null or empty values per observed field</p>
                {Object.entries(a.missing).map(([key, n]) => (
                  <p key={key}>
                    {key} / {n}
                  </p>
                ))}
              </details>
            )
          })}
        </section>
      )}
      {selected && (
        <section className="preview" id="preview" tabIndex={-1} aria-label="file preview">
          <Heading>file preview</Heading>
          <div className="tabs">
            {inputs.map(
              (i) =>
                preview[i.key] && (
                  <button key={i.key} aria-pressed={tab === i.key} onClick={() => setTab(i.key)}>
                    {i.label} {preview[i.key]?.count}
                  </button>
                ),
            )}
          </div>
          <p className="muted">
            {selected.count !== undefined
              ? selected.malicious +
                " malicious / " +
                (selected.count - selected.malicious!) +
                " benign · first " +
                Math.min(selected.count, 3) +
                " rows · up to 4096 characters"
              : "advisory text"}
          </p>
          <pre className="plain">{selected.text}</pre>
          <div className="checks">
            {inputs.map((i) => preview[i.key] && <span key={i.key}>[#] {i.label} valid</span>)}
            {preview.training && preview.held_out && <span>[#] disjoint ids</span>}
          </div>
        </section>
      )}
    </>
  )
}
