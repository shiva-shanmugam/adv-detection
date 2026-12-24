import { useState, type ChangeEvent } from "react"
import { api, useApi, type Counts, type LogPage } from "./api"
import { ErrorLine, Loading, num } from "./common"
import exchange from "../../examples/exchange-inbox-rules/baseline.yml?raw"
import aws from "../../examples/aws-permission-changes/baseline.yml?raw"
import windows from "../../examples/windows-account-creation/baseline.yml?raw"
import linux from "../../examples/linux-privileged-groups/baseline.yml?raw"
import sharing from "../../examples/m365-file-sharing/baseline.yml?raw"
import vault from "../../examples/baseline.yml?raw"

const presets = [
  ["exchange / email forwarding", exchange],
  ["aws / permission changes", aws],
  ["windows / account creation", windows],
  ["linux / privileged groups", linux],
  ["microsoft 365 / file sharing", sharing],
  ["orchard vault / exports", vault],
]
type Scores = { final: Counts; baseline: Counts; final_only: number[]; baseline_only: number[] }
type Result = { title: string; training: Scores; held_out: Scores; diff: string }
const labels = {
  detected: "detected",
  missed: "missed",
  flagged: "false positives",
  benign_clear: "benign ignored",
}

function Difference({ path, offsets, final }: { path: string; offsets: number[]; final: boolean }) {
  const [i, setI] = useState(0)
  const { value, error } = useApi<LogPage>(path + "&offset=" + offsets[i])
  const row = value?.items[0]
  const malicious = row?.outcome === "detected" || row?.outcome === "missed"
  const hit = malicious ? "detected" : "false positive"
  const clear = malicious ? "missed" : "benign ignored"
  return (
    <div className="change-row">
      <div className="flex-line">
        <button disabled={!i} onClick={() => setI(i - 1)}>
          [ prev ]
        </button>
        <span>
          difference {i + 1} / {offsets.length}
        </span>
        <button disabled={i + 1 === offsets.length} onClick={() => setI(i + 1)}>
          [ next ]
        </button>
      </div>
      <div aria-live="polite">
        {error ? (
          <ErrorLine>{error}</ErrorLine>
        ) : !value ? (
          <Loading label="reading difference" />
        ) : !row?.line || (row.outcome === "detected" || row.outcome === "flagged") !== final ? (
          <ErrorLine>event unavailable or changed</ErrorLine>
        ) : (
          <>
            <p>
              final / {final ? hit : clear} &nbsp; baseline / {final ? clear : hit}
            </p>
            <pre className="plain">{row.line}</pre>
          </>
        )}
      </div>
    </div>
  )
}

function Results({ run, attempt, result }: { run: string; attempt: number; result: Result }) {
  const [training, setTraining] = useState(false)
  const [side, setSide] = useState<"final_only" | "baseline_only">()
  const scores = training ? result.training : result.held_out
  const path = "/runs/" + run + "/events?limit=1" + (training ? "&attempt=" + attempt : "")
  return (
    <div className="comparison-results">
      <p role="status">baseline / {result.title}</p>
      <div className="tabs">
        <button
          aria-pressed={!training}
          onClick={() => {
            setTraining(false)
            setSide(undefined)
          }}
        >
          held-out
        </button>
        <button
          aria-pressed={training}
          onClick={() => {
            setTraining(true)
            setSide(undefined)
          }}
        >
          training / {num(attempt)}
        </button>
      </div>
      <table>
        <caption>event counts / change = final minus baseline</caption>
        <thead>
          <tr>
            <th scope="col">outcome</th>
            <th scope="col">final</th>
            <th scope="col">baseline</th>
            <th scope="col">change</th>
          </tr>
        </thead>
        <tbody>
          {(Object.keys(labels) as (keyof Counts)[]).map((key) => {
            const delta = scores.final[key] - scores.baseline[key]
            const worse = key === "missed" || key === "flagged" ? delta > 0 : delta < 0
            return (
              <tr key={key}>
                <th scope="row">{labels[key]}</th>
                <td>{scores.final[key]}</td>
                <td>{scores.baseline[key]}</td>
                <td className={worse ? "attention" : ""}>
                  {delta > 0 ? "+" : ""}
                  {delta}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
      {scores.final_only.length + scores.baseline_only.length === 0 ? (
        <p>both rules matched the same events.</p>
      ) : (
        <>
          <p className="muted">inspect events matched by just one rule</p>
          <div className="tabs">
            {(["final_only", "baseline_only"] as const).map((k) => (
              <button
                key={k}
                disabled={!scores[k].length}
                aria-pressed={side === k}
                onClick={() => setSide(k)}
              >
                {k === "final_only" ? "final only" : "baseline only"} ({scores[k].length})
              </button>
            ))}
          </div>
          {side && (
            <Difference
              key={side}
              path={path}
              offsets={scores[side]}
              final={side === "final_only"}
            />
          )}
        </>
      )}
      <details>
        <summary>rule diff / - final / + baseline</summary>
        <pre className="plain">{result.diff || "identical normalized rules"}</pre>
      </details>
    </div>
  )
}

export function Comparison({ run, attempt }: { run: string; attempt: number }) {
  const [text, setText] = useState("")
  const [preset, setPreset] = useState("")
  const [result, setResult] = useState<Result>()
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  function change(value: string, option = "") {
    setText(value)
    setPreset(option)
    setError("")
    setResult(undefined)
  }
  async function upload(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0]
    if (!file) return
    e.target.value = ""
    setBusy(true)
    change("")
    try {
      if (file.size > 65536) {
        setError("baseline exceeds 64 KiB")
        return
      }
      change(new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer()))
    } catch {
      setError("could not read a UTF-8 rule")
    } finally {
      setBusy(false)
    }
  }
  async function compare() {
    setBusy(true)
    setError("")
    setResult(undefined)
    try {
      setResult(
        await api<Result>("/runs/" + run + "/compare", new Blob([text], { type: "text/plain" })),
      )
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <details className="comparison">
      <summary>compare with a baseline</summary>
      <p className="note">
        compare the saved final rule with a hand-written rule on both splits. results stay in this
        view. keep held-out results out of tuning decisions.
      </p>
      <div className="baseline-picker">
        <select
          aria-label="example baseline"
          disabled={busy}
          value={preset}
          onChange={(e) =>
            change(e.target.value !== "" ? presets[Number(e.target.value)][1] : "", e.target.value)
          }
        >
          <option value="">choose example baseline</option>
          {presets.map(([label], i) => (
            <option key={label} value={i}>
              {label}
            </option>
          ))}
        </select>
        <label className="file-button">
          [ open yaml ]
          <input
            aria-label="open baseline yaml"
            type="file"
            accept=".yml,.yaml"
            disabled={busy}
            onChange={upload}
          />
        </label>
      </div>
      <label htmlFor="baseline">baseline sigma yaml / 64 KiB max</label>
      <textarea
        id="baseline"
        disabled={busy}
        rows={text ? 10 : 3}
        value={text}
        spellCheck={false}
        placeholder="paste a single selection here"
        onChange={(e) => change(e.target.value)}
      />
      <div className="review-actions">
        <button className="outline" disabled={busy || !text.trim()} onClick={compare}>
          [ compare rules ]
        </button>
        {text && (
          <button disabled={busy} onClick={() => change("")}>
            [ clear ]
          </button>
        )}
        {busy && <Loading label="processing baseline" />}
      </div>
      {error && <ErrorLine>{error}</ErrorLine>}
      {result && <Results run={run} attempt={attempt} result={result} />}
    </details>
  )
}
