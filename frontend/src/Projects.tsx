import { useState, type FormEvent } from "react"
import { api, project, useApi } from "./api"
import { Heading, Loading, ErrorLine } from "./common"
export function Projects() {
  const { value, error, refresh } = useApi<string[]>("/projects")
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState("")
  const [created, setCreated] = useState("")
  async function add(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const form = e.currentTarget
    const name = new FormData(form).get("name")
    setProblem("")
    setBusy(true)
    try {
      const result = await api<{ name: string }>("/projects", JSON.stringify({ name }))
      form.reset()
      setCreated(result.name)
      refresh()
    } catch (err) {
      setProblem((err as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <>
      <h1>
        projects
        <span className="cursor" aria-hidden="true">
          _
        </span>
      </h1>
      <p className="subtitle">
        one private local folder per project. switching reloads the page and discards unsaved edits.
        all projects share one model worker.
      </p>
      <form className="tools" onSubmit={add}>
        <label>
          new project / lowercase letters, numbers, hyphens and underscores
          <input name="name" pattern="[a-z0-9][a-z0-9_\-]*" maxLength={48} required />
        </label>
        <button disabled={busy} className="outline">
          [ create project ]
        </button>
        {created && <p role="status">created / {created}</p>}
        {problem && <ErrorLine>{problem}</ErrorLine>}
      </form>
      <section>
        <Heading>open a project</Heading>
        {error ? (
          <ErrorLine>{error}</ErrorLine>
        ) : !value ? (
          <Loading />
        ) : (
          ["default", ...value].map((name) => (
            <a
              className="flex-line import-row"
              href={name === "default" ? "/#/overview" : "/?project=" + name + "#/overview"}
              key={name}
            >
              {name}
              <span>{(project || "default") === name ? "[#] current" : "[ open ]"}</span>
            </a>
          ))
        )}
      </section>
    </>
  )
}
