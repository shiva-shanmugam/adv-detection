import { Projects } from "./Projects"
import { project } from "./api"
import { Overview } from "./Overview"
import { lazy, Suspense } from "react"
import { Loading } from "./common"
import { Coverage } from "./Coverage"
import { useEffect, useState } from "react"
import { createRoot } from "react-dom/client"
import "@fontsource/ibm-plex-mono/latin-400.css"
import "@fontsource/ibm-plex-mono/latin-600.css"
import "./styles.css"
import { type Status, useApi } from "./api"
import { ErrorLine, short } from "./common"
import { NewRun } from "./NewRun"
import { LiveRun } from "./LiveRun"
import { Benchmarks } from "./Benchmarks"
import { Analytics } from "./Analytics"
import { Library } from "./Library"
import { History } from "./History"
import { RunDetail } from "./RunDetail"

const Batches = lazy(() => import("./Batches").then((m) => ({ default: m.Batches })))
function App() {
  const [hash, setHash] = useState(location.hash)
  const { value: status, error, refresh } = useApi<Status>("/status", 3500)
  const route = hash.match(/^#\/runs\/(\d{8}T\d{6}Z-[0-9a-f]{10})(\/live)?$/)
  const isHome = hash === "#/" || !hash
  const projects = hash === "#/projects"
  const center = hash === "#/overview"
  const batch = hash === "#/batches"
  const coverage = hash === "#/coverage"
  const bench = hash === "#/benchmarks"
  const rules = hash === "#/rules"
  const isAnalytics = hash === "#/analytics"
  const isLibrary = hash === "#/examples"
  const isIntake = isHome || isLibrary
  useEffect(() => {
    function navigate() {
      setHash(location.hash)
      refresh()
    }
    window.addEventListener("hashchange", navigate)
    return () => window.removeEventListener("hashchange", navigate)
  }, [])
  useEffect(() => {
    document.querySelector("main")?.focus({ preventScroll: true })
    window.scrollTo(0, 0)
    document.title =
      (projects
        ? "projects"
        : center
          ? "command center"
          : batch
            ? "batch evaluation"
            : coverage
              ? "coverage"
              : isHome
                ? "new run"
                : isLibrary
                  ? "example library"
                  : route?.[2]
                    ? "live run"
                    : route
                      ? "run detail"
                      : isAnalytics
                        ? "analytics"
                        : rules
                          ? "rule library"
                          : bench
                            ? "benchmarks"
                            : "history") + " / adv-detection"
  }, [hash])
  return (
    <div className="shell">
      <header>
        <a className="brand" href="#/">
          <span aria-hidden="true">///</span> adv-detection
        </a>
        <nav aria-label="main">
          <a href="#/overview" aria-current={center ? "page" : undefined}>
            overview
          </a>
          <a href="#/" aria-current={isHome ? "page" : undefined}>
            new run
          </a>
          <a href="#/examples" aria-current={isLibrary ? "page" : undefined}>
            examples
          </a>
          <a href="#/batches" aria-current={batch ? "page" : undefined}>
            batches
          </a>
          <a href="#/history" aria-current={hash === "#/history" ? "page" : undefined}>
            history
          </a>
          <a href="#/analytics" aria-current={isAnalytics ? "page" : undefined}>
            analytics
          </a>
          <a href="#/coverage" aria-current={coverage ? "page" : undefined}>
            coverage
          </a>
          <a href="#/rules" aria-current={rules ? "page" : undefined}>
            rules
          </a>
          <a href="#/benchmarks" aria-current={bench ? "page" : undefined}>
            benchmarks
          </a>
        </nav>
      </header>
      <main tabIndex={-1} key={isIntake ? "intake" : hash}>
        {error && <ErrorLine>local api unavailable / {error}</ErrorLine>}
        {status?.active && !route?.[2] && (
          <a className="busy" href={"#/runs/" + status.active + "/live"}>
            [@] running / {short(status.active)} <span>[ open ]</span>
          </a>
        )}
        {status?.benchmark && !bench && (
          <a className="busy" href="#/benchmarks">
            [@] benchmark running [ open ]
          </a>
        )}
        {status?.batch && !batch && (
          <a className="busy" href="#/batches">
            [@] batch running [ open ]
          </a>
        )}
        <a className="text-link project-link" href="#/projects">
          [ project / {project || "default"} ]
        </a>
        {status?.other_busy && <p className="note">worker busy in another project</p>}
        {projects ? (
          <Projects />
        ) : center ? (
          <Overview />
        ) : batch ? (
          <Suspense fallback={<Loading />}>
            <Batches status={status} />
          </Suspense>
        ) : coverage ? (
          <Coverage />
        ) : bench ? (
          <Benchmarks busy={!!status?.benchmark} />
        ) : isIntake ? (
          <NewRun status={status} library={isLibrary} />
        ) : hash === "#/history" ? (
          <History active={status?.active} />
        ) : rules ? (
          <Library />
        ) : isAnalytics ? (
          <Analytics active={status?.active} />
        ) : route ? (
          route[2] ? (
            <LiveRun id={route[1]} />
          ) : (
            <RunDetail id={route[1]} active={status?.active} />
          )
        ) : (
          <ErrorLine>page not found</ErrorLine>
        )}
      </main>
      <footer>
        <span>{location.host}</span>
        <span>
          local model / {status ? (status.model_ready ? "configured" : "unavailable") : "--"}
        </span>
        <span>
          worker /{" "}
          {status
            ? status.other_busy || status.active || status.batch || status.benchmark
              ? "busy"
              : "idle"
            : "--"}
        </span>
      </footer>
    </div>
  )
}

createRoot(document.getElementById("root")!).render(<App />)
