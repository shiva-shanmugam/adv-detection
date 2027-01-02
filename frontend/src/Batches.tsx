import { useState, type FormEvent } from "react"
import { api, useApi, type Status } from "./api"
import { ErrorLine, Heading, Loading } from "./common"
import { examples } from "./examples"
type Job = { id: string; error?: string; cases?: { run?: string; status: string }[] }
const keys = ["advisory", "training", "held_out"] as const
export function Batches({ status }: { status?: Status }) {
  const [choices, setChoices] = useState(["", ""])
  const [sending, setSending] = useState(false)
  const [error, setError] = useState("")
  const [submitted, setSubmitted] = useState("")
  const jobs = useApi<Job[]>("/batches", 2500)
  const busy =
    !status?.model_ready ||
    !!(status.other_busy || status.active || status.benchmark || status.batch) ||
    sending
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const data = new FormData(e.currentTarget)
    choices.forEach((choice, i) => {
      if (choice)
        for (const k of keys) data.append(i + "-" + k, new File([examples[Number(choice)][k]], k))
    })
    setSending(true)
    setError("")
    setSubmitted("")
    try {
      const result = await api<{ id: string }>("/batches?cases=" + choices.length, data)
      setSubmitted(result.id)
      jobs.refresh()
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setSending(false)
    }
  }
  return (
    <>
      <h1>
        batch evaluation
        <span aria-hidden="true" className="cursor">
          _
        </span>
      </h1>
      <p className="subtitle">
        2–8 cases / up to 64 MiB combined / 5 attempts each. all cases must validate before the
        first run. each gets a fresh model and runs in order.
      </p>
      <form onSubmit={submit}>
        {choices.map((choice, i) => (
          <section key={i}>
            <Heading>case {i + 1}</Heading>
            <div className="tools">
              <label>
                case {i + 1} source
                <select
                  disabled={sending}
                  value={choice}
                  onChange={(e) =>
                    setChoices(choices.map((v, j) => (i === j ? e.target.value : v)))
                  }
                >
                  <option value="">local files</option>
                  {examples.map((e, j) => (
                    <option key={j} value={j}>
                      {e.title}
                    </option>
                  ))}
                </select>
              </label>
              {!choice &&
                keys.map((k) => (
                  <label key={k}>
                    {k === "advisory" ? "advisory / text" : k + " / jsonl"}
                    <input disabled={sending} required type="file" name={i + "-" + k} />
                  </label>
                ))}
            </div>
          </section>
        ))}
        <div className="flex-line">
          <button
            type="button"
            disabled={choices.length >= 8 || sending}
            onClick={() => setChoices([...choices, ""])}
          >
            [ + case ]
          </button>
          <button
            type="button"
            disabled={choices.length <= 2 || sending}
            onClick={() => setChoices(choices.slice(0, -1))}
          >
            [ remove last ]
          </button>
          <button className="primary" disabled={busy}>
            [ start batch ]
          </button>
        </div>
        {sending && <Loading label="validating batch" />}
        {error && <ErrorLine>{error}</ErrorLine>}
        {status && !status.model_ready && <ErrorLine>local model unavailable</ErrorLine>}
        {submitted && <p role="status">submitted / {submitted}</p>}
      </form>
      <section>
        <Heading>batch history</Heading>
        {jobs.error ? (
          <ErrorLine>{jobs.error}</ErrorLine>
        ) : !jobs.value ? (
          <Loading />
        ) : !jobs.value.length ? (
          <p>no batches yet</p>
        ) : (
          jobs.value.map((job) => (
            <div className="comparison" key={job.id}>
              <p>{job.id}</p>
              {job.error && <ErrorLine>{job.error}</ErrorLine>}
              {job.cases?.map((c, i) => (
                <div className="flex-line import-row" key={i}>
                  <span className={c.status === "failed" ? "attention" : ""}>
                    case {i + 1} / {c.status}
                  </span>
                  {c.run && (
                    <a href={"#/runs/" + c.run + (c.status === "running" ? "/live" : "")}>
                      [ {c.run} ]
                    </a>
                  )}
                </div>
              ))}
            </div>
          ))
        )}
      </section>
    </>
  )
}
