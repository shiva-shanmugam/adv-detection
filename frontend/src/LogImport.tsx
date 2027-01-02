import { Plugins } from "./Plugins"
import { useState } from "react"
import { api } from "./api"
import { Heading, ErrorLine, Loading } from "./common"

type Row = {
  position: number
  id: string
  event: Record<string, string>
  converted: Record<string, string>
  label: string
  group?: string
  split?: string
}
type Data = {
  source: string
  sha256: string
  columns: Record<string, string>
  normalized: Record<string, string>
  rows: Row[]
}
type Props = { cancel: () => void; apply: (training: File, held: File) => void }
const sources = [
  ["plugin", "local plugin / delimited"],
  ["jsonl", "generic / jsonl"],
  ["json", "generic / json array"],
  ["evtx", "windows / evtx"],
  ["cloudtrail", "aws cloudtrail / json"],
  ["m365", "microsoft 365 / csv"],
  ["audit", "linux audit / log"],
]
const pageSize = 10
const reserved = new Set([
  "label",
  "id",
  "split",
  "row_id",
  "rowid",
  "_rowid_",
  "oid",
  "_sigma_fulltext",
])

function mappingError(columns: Data["columns"]) {
  const names = Object.values(columns).filter(Boolean)
  const used = new Set<string>()
  for (const name of names) {
    const lower = name.toLowerCase()
    if (!/^[a-zA-Z_][a-zA-Z0-9_]{0,63}$/.test(name) || reserved.has(lower))
      return "invalid or reserved field / " + name
    if (used.has(lower)) return "duplicate destination / " + name + " / rename or omit one field"
    used.add(lower)
  }
  return names.length ? "" : "keep at least one field"
}

function eventText(row: Row, columns: Data["columns"], normalized?: Data["columns"]) {
  const fields = Object.entries(row.event)
    .filter(([key]) => columns[key])
    .map(([key, value]) => {
      const useConverted = normalized?.[key] === columns[key] && Object.hasOwn(row.converted, key)
      return JSON.stringify(columns[key]) + ":" + (useConverted ? row.converted[key] : value)
    })
  return "{" + fields.join(",") + "}"
}

function Review({ data, apply }: { data: Data; apply: Props["apply"] }) {
  const { rows } = data
  const [standard, setStandard] = useState(true)
  const [columns, setColumns] = useState(data.normalized)
  const normalized = standard ? data.normalized : undefined
  const [labels, setLabels] = useState(rows.map((r) => r.label))
  const [offset, setOffset] = useState(0)
  const firstHeld = rows.findIndex((r) => r.split === "held_out")
  const [boundary, setBoundary] = useState(
    firstHeld > 0 ? firstHeld : Math.max(1, Math.floor(rows.length * 0.8)),
  )
  const conflict = rows.some(
    (r, i) => r.split && r.split !== (i < boundary ? "training" : "held_out"),
  )
  const [confirmed, setConfirmed] = useState(false)
  const [error, setError] = useState("")
  const issue = mappingError(columns)
  const missing = labels.filter((l) => !l).length
  const validSplit = Number.isInteger(boundary) && boundary >= 1 && boundary < rows.length
  const groups = new Set(
    rows
      .slice(0, boundary)
      .map((r) => r.group)
      .filter(Boolean),
  )
  const overlap =
    groups.size > 0 && rows.slice(boundary).some((r) => r.group && groups.has(r.group))
  function update() {
    setConfirmed(false)
    setError("")
  }
  function finish() {
    const lines: string[] = []
    for (const [i, r] of rows.entries()) {
      const event = eventText(r, columns, normalized)
      if (event === "{}") {
        setError("no fields retained at record " + r.position)
        return
      }
      lines.push(
        '{"id":' +
          JSON.stringify(r.id) +
          ',"label":' +
          JSON.stringify(labels[i]) +
          ',"event":' +
          event +
          "}\n",
      )
    }
    apply(
      new File(lines.slice(0, boundary), "training.jsonl"),
      new File(lines.slice(boundary), "held-out.jsonl"),
    )
  }
  function manifest() {
    const content = {
      source: data.source,
      sha256: data.sha256,
      profile: standard ? "standard-v1" : "source",
      conversions: standard
        ? Object.keys(columns).filter(
            (k) =>
              columns[k] === data.normalized[k] && rows.some((r) => Object.hasOwn(r.converted, k)),
          )
        : [],
      columns,
      records: rows.map(({ id, position }, i) => ({
        position,
        id,
        label: labels[i],
        split: i < boundary ? "training" : "held-out",
      })),
    }
    const url = URL.createObjectURL(
      new Blob([JSON.stringify(content, null, 2)], { type: "application/json" }),
    )
    const a = document.createElement("a")
    a.href = url
    a.download = "import-manifest.json"
    a.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }
  return (
    <>
      <section>
        <Heading>02 / preview and map</Heading>
        <p>
          {rows.length} records / {Object.keys(columns).length} source fields
        </p>
        <div className="tools">
          <label>
            field profile
            <select
              value={standard ? "standard" : "source"}
              onChange={(e) => {
                const enabled = e.target.value === "standard"
                update()
                setStandard(enabled)
                setColumns(enabled ? data.normalized : data.columns)
              }}
            >
              <option value="standard">standard / v1</option>
              <option value="source">source / safe names</option>
            </select>
          </label>
          <p className="note">
            standard maps known fields, converts explicit times to utc, numeric event ids to text
            and common outcomes to success or failure. renaming a field keeps its source value.
            switching profiles resets edits.
          </p>
        </div>
        <details className="comparison">
          <summary>field mapping / clear a destination to omit it</summary>
          <p className="note">
            use letters, digits and underscores. start with a letter or underscore.
          </p>
          <div className="map-grid">
            {Object.entries(columns).map(([key, value]) => (
              <label key={key}>
                {key}
                <input
                  value={value}
                  maxLength={64}
                  onChange={(e) => {
                    update()
                    setColumns({ ...columns, [key]: e.target.value })
                  }}
                />
              </label>
            ))}
          </div>
        </details>
        {issue && <ErrorLine>{issue}</ErrorLine>}
      </section>
      <section>
        <Heading>03 / label events and split</Heading>
        <p className="note">
          file order is preserved. choose the number of records for training. the rest are held out.
          keep related events together.
        </p>
        <div className="tools">
          <label>
            training record count
            <input
              type="number"
              min={1}
              max={rows.length - 1}
              value={boundary || ""}
              onChange={(e) => {
                update()
                setBoundary(Number(e.target.value))
              }}
            />
          </label>
          {validSplit ? (
            <p>
              {boundary} training / {rows.length - boundary} held-out / {missing} unlabelled
            </p>
          ) : (
            <ErrorLine>each split needs at least one event.</ErrorLine>
          )}
          {conflict && (
            <ErrorLine>
              boundary conflicts with existing split markers. keep training rows before held-out
              rows.
            </ErrorLine>
          )}
          {overlap && (
            <ErrorLine>
              the boundary divides a linux audit event. choose another boundary.
            </ErrorLine>
          )}
          <button
            onClick={() => {
              update()
              setLabels(labels.map((l) => l || "benign"))
            }}
            disabled={!missing}
          >
            [ mark remaining benign ]
          </button>
        </div>
        {rows.slice(offset, offset + pageSize).map((r, j) => {
          const i = j + offset
          return (
            <div className="import-row" key={r.id}>
              <div className="flex-line">
                <span>
                  {r.position} / {r.id} / {i < boundary ? "training" : "held-out"}
                </span>
                <select
                  aria-label={"label record " + r.position}
                  value={labels[i]}
                  onChange={(e) => {
                    update()
                    setLabels(labels.map((l, k) => (k === i ? e.target.value : l)))
                  }}
                >
                  <option value="">unlabelled</option>
                  <option value="benign">benign</option>
                  <option value="malicious">malicious</option>
                </select>
              </div>
              {issue ? (
                <p className="note">resolve mapping to preview output</p>
              ) : (
                <pre className="plain">{eventText(r, columns, normalized)}</pre>
              )}
              <details>
                <summary>source fields / record {r.position}</summary>
                <pre className="plain">
                  {Object.entries(r.event)
                    .map(([key, v]) => key + " = " + v)
                    .join("\n")}
                </pre>
              </details>
            </div>
          )
        })}
        {rows.length > pageSize && (
          <div className="flex-line pagination">
            <button disabled={!offset} onClick={() => setOffset(offset - pageSize)}>
              [ prev ]
            </button>
            <span>
              {offset + 1}-{Math.min(rows.length, offset + pageSize)} / {rows.length}
            </span>
            <button
              disabled={offset + pageSize >= rows.length}
              onClick={() => setOffset(offset + pageSize)}
            >
              [ next ]
            </button>
            {missing > 0 && (
              <button
                onClick={() => setOffset(Math.floor(labels.indexOf("") / pageSize) * pageSize)}
              >
                [ first unlabelled ]
              </button>
            )}
          </div>
        )}
      </section>
      <section>
        <Heading>04 / verify import</Heading>
        <p className="note">
          keep the original file. the optional manifest records its SHA-256, mapping, labels, source
          positions and split. only the two JSONL files go to new run.
        </p>
        <div className="tools">
          <div className="techniques">
            <label>
              <input
                type="checkbox"
                checked={confirmed}
                disabled={!!missing || !!issue || !validSplit || overlap || conflict}
                onChange={(e) => setConfirmed(e.target.checked)}
              />
              i verified the labels, fields and split
            </label>
          </div>
          <div className="flex-line">
            <button disabled={!confirmed} onClick={manifest}>
              [ download manifest ]
            </button>
            <button disabled={!confirmed} className="outline" onClick={finish}>
              [ use both logs ]
            </button>
          </div>
          {error && <ErrorLine>{error}</ErrorLine>}
        </div>
      </section>
    </>
  )
}

export function LogImport({ cancel, apply }: Props) {
  const [adapter, setAdapter] = useState("")
  const [source, setSource] = useState("jsonl")
  const [data, setData] = useState<Data>()
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  async function read(file: File) {
    setError("")
    setData(undefined)
    setBusy(true)
    try {
      if (file.size > 8 * 1024 ** 2) throw new Error("file exceeds 8 MiB")
      setData(
        await api<Data>(
          source === "plugin" ? "/plugins/" + adapter + "/logs" : "/import/logs/" + source,
          file,
        ),
      )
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
          import logs
          <span className="cursor" aria-hidden="true">
            _
          </span>
        </h1>
        <button className="outline" onClick={cancel}>
          [ cancel ]
        </button>
      </div>
      <section>
        <Heading>01 / source file</Heading>
        <p className="note">
          one local file / up to 8 MiB and 10,000 events. applying replaces both log inputs and
          keeps your advisory.
        </p>
        <div className="tools">
          <label>
            log source
            <select
              disabled={busy}
              value={source}
              onChange={(e) => {
                setData(undefined)
                setError("")
                setAdapter("")
                setSource(e.target.value)
              }}
            >
              {sources.map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          {source === "plugin" && (
            <fieldset disabled={busy}>
              <Plugins
                select={(name) => {
                  setData(undefined)
                  setAdapter(name)
                  setError("")
                }}
              />
            </fieldset>
          )}
          <div className="file-button">
            [ choose log file ]
            <input
              aria-label="choose log file"
              type="file"
              disabled={busy || (source === "plugin" && !adapter)}
              onChange={(e) => {
                const file = e.target.files?.[0]
                if (file) void read(file)
                e.target.value = ""
              }}
            />
          </div>
          {busy && <Loading label="parsing records" />}
          {error && <ErrorLine>{error}</ErrorLine>}
        </div>
      </section>
      {data && <Review data={data} apply={apply} />}
    </>
  )
}
