import { apiRoot } from "./api"
import { Knowledge } from "./Knowledge"
import { useState, type FormEvent } from "react"
import { api, useApi } from "./api"
import { Regression } from "./Regression"
import { ErrorLine, Loading, time } from "./common"

type Entry = {
  name: string
  title: string
  tags: string[]
  mappings: string[]
  run: string
  version: number
  approved: string
  yaml: string
}

function ApprovalForm({ run }: { run: string }) {
  const { value, error, refresh } = useApi<Entry[]>("/library")
  const catalog = useApi<Record<string, string>>("/techniques")
  const [name, setName] = useState("")
  const [tags, setTags] = useState("")
  const [problem, setProblem] = useState("")
  const [busy, setBusy] = useState(false)
  const [saved, setSaved] = useState("")
  const last = value?.find((v) => v.name === name)
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    setBusy(true)
    setProblem("")
    setSaved("")
    try {
      const result = await api<Entry>(
        "/library",
        JSON.stringify({
          name,
          run,
          tags: tags.split(/[,\s]+/).filter(Boolean),
          techniques: new FormData(e.currentTarget).getAll("technique"),
          previous: last?.version ?? 0,
        }),
      )
      setSaved(result.name + " v" + result.version)
      refresh()
    } catch (err) {
      setProblem((err as Error).message)
    } finally {
      setBusy(false)
    }
  }
  if (error) return <ErrorLine>{error}</ErrorLine>
  if (!value) return <Loading />
  return (
    <form onSubmit={submit} className="tools">
      <p>approve the final rule from this run. enter an existing name to add a version.</p>
      <label>
        rule name
        <input
          list="known-rules"
          required
          pattern="[a-z0-9][a-z0-9_\-]{0,47}"
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="invoice-forwarding"
        />
      </label>
      <datalist id="known-rules">
        {[...new Set(value.map((v) => v.name))].map((n) => (
          <option key={n} value={n} />
        ))}
      </datalist>
      <label>
        tags (comma separated)
        <input
          value={tags}
          onChange={(e) => setTags(e.target.value)}
          placeholder="finance, exchange"
        />
      </label>
      <p className="muted">
        use lowercase letters, numbers, underscores or hyphens. start with a letter or number. up to
        12 tags, 48 characters each.
      </p>
      <details className="techniques">
        <summary>MITRE ATT&amp;CK / optional technique mappings</summary>
        <p className="note">
          select only behaviors supported by the evidence. a sharing link alone does not establish
          exfiltration.
        </p>
        {catalog.error ? (
          <ErrorLine>{catalog.error}</ErrorLine>
        ) : catalog.value ? (
          Object.entries(catalog.value).map(([id, label]) => (
            <label key={id}>
              <input type="checkbox" name="technique" value={id} />
              <span>
                {id} / {label}
              </span>
            </label>
          ))
        ) : (
          <Loading />
        )}
      </details>
      {last && (
        <p>
          previous / v{last.version} / {last.title}
        </p>
      )}
      <button className="outline" disabled={busy || !name}>
        [ approve v{(last?.version ?? 0) + 1} ]
      </button>
      {saved && (
        <p role="status">
          saved {saved} /{" "}
          <a className="text-link" href="#/rules">
            [ open rules ]
          </a>
        </p>
      )}
      {problem && <ErrorLine>{problem}</ErrorLine>}
    </form>
  )
}

export function Approval({ run }: { run: string }) {
  const [open, setOpen] = useState(false)
  return (
    <details className="comparison" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>approve final rule for library</summary>
      {open && <ApprovalForm run={run} />}
    </details>
  )
}

export function Library() {
  const { value, error, refresh } = useApi<Entry[]>("/library")
  const [query, setQuery] = useState("")
  const rows = value?.filter((v) =>
    [v.name, v.title, ...v.tags, ...v.mappings]
      .join(" ")
      .toLowerCase()
      .includes(query.toLowerCase().trim()),
  )
  return (
    <>
      <div className="flex-line">
        <h1>
          rule library
          <span className="cursor" aria-hidden="true">
            _
          </span>
        </h1>
        {!!value?.length && (
          <a className="outline" href={apiRoot + "/collection.zip"} download>
            [ download collection ]
          </a>
        )}
        <button className="outline" onClick={refresh}>
          [ refresh ]
        </button>
      </div>
      <p className="subtitle">
        approve a final rule in{" "}
        <a href="#/history" className="text-link">
          [ history ]
        </a>{" "}
        to save a local version.
      </p>
      <Knowledge />
      <div className="tools">
        <label>
          search names, titles, tags, techniques and tactics
          <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} />
        </label>
        {error ? (
          <ErrorLine>{error}</ErrorLine>
        ) : !rows ? (
          <Loading />
        ) : (
          <p role="status">{rows.length} versions / newest first</p>
        )}
      </div>
      {rows?.map((v) => (
        <details key={v.name + ":" + v.version} className="comparison library-entry">
          <summary>
            {v.name} / v{v.version} / {v.title}{" "}
            <span className="muted">{v.tags.map((t) => " #" + t)}</span>
          </summary>
          <div className="tools">
            {v.mappings.map((m) => (
              <p key={m}>{m}</p>
            ))}
            <p>approved {time(v.approved)} utc</p>
            <div className="flex-line">
              <a className="text-link" href={"#/runs/" + v.run}>
                [ source run ]
              </a>
              <a
                className="outline"
                href={apiRoot + "/library/" + v.name + "/" + v.version}
                download
              >
                [ download yaml ]
              </a>
            </div>
            <pre className="plain">{v.yaml}</pre>
            <Regression name={v.name} version={v.version} />
          </div>
        </details>
      ))}
    </>
  )
}
