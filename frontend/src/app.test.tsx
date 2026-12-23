import { act } from "react"
import { createRoot, type Root } from "react-dom/client"
import { afterEach, beforeEach, expect, it, vi } from "vitest"
import Globe from "./Globe"
import { RunDetail } from "./RunDetail"
import { LiveRun } from "./LiveRun"
import { NewRun } from "./NewRun"
import { History } from "./History"
import { Loading } from "./common"

let root: Root
let container: HTMLDivElement
const media = (reduced: boolean) =>
  vi.stubGlobal("matchMedia", () => ({
    matches: reduced,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }))
const read = (body: unknown) => Promise.resolve({ ok: true, json: async () => body })
const scores = { detected: 1, missed: 0, flagged: 0, benign_clear: 1 }
const sample = "<strong>sample text</strong>"

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true)
  media(false)
  container = document.createElement("div")
  document.body.append(container)
  root = createRoot(container)
})
afterEach(() => {
  act(() => root.unmount())
  container.remove()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

it("keeps the globe and spinner still under reduced motion", () => {
  vi.useFakeTimers()
  media(true)
  act(() =>
    root.render(
      <>
        <Globe />
        <Loading label="testing" />
      </>,
    ),
  )
  const initial = container.textContent
  expect(initial).toContain("testing")
  expect(container.querySelector("pre")).toBeTruthy()
  act(() => vi.advanceTimersByTime(2000))
  expect(container.textContent).toBe(initial)
  expect(vi.getTimerCount()).toBe(0)
})
it("animates the globe and pauses on demand", () => {
  vi.useFakeTimers()
  act(() => root.render(<Globe />))
  const start = container.textContent
  act(() => vi.advanceTimersByTime(1200))
  expect(container.textContent).not.toBe(start)
  act(() => container.querySelector("button")!.click())
  const paused = container.textContent
  act(() => vi.advanceTimersByTime(1200))
  expect(container.textContent).toBe(paused)
})

it("renders advisory previews literally and blocks a second run", async () => {
  vi.stubGlobal("fetch", () => read({ advisory: { text: sample } }))
  await act(async () => root.render(<NewRun status={{ model_ready: true, active: "busy" }} />))
  const file = container.querySelector('input[type="file"]')!
  Object.defineProperty(file, "files", { value: [new File([sample], "test.txt")] })
  await act(async () => {
    file.dispatchEvent(new Event("change", { bubbles: true }))
  })
  expect(container.querySelector(".preview pre")?.textContent).toBe(sample)
  expect(container.querySelector("strong")).toBeNull()
  expect(container.querySelector('button[type="submit"]:disabled')).toBeTruthy()
})

it("uses arrow keys to inspect original event text without interpreting markup", async () => {
  vi.stubGlobal("fetch", (url: string) =>
    url.includes("/events")
      ? read({
          items: [
            { id: "e1", outcome: "detected", line: "first" },
            { id: "e2", outcome: "benign_clear", line: sample },
          ],
          total: 2,
          has_logs: true,
          counts: scores,
        })
      : read({ status: "complete", held_out: scores, attempts: [], warnings: [], rule: sample }),
  )
  await act(async () => root.render(<RunDetail id="fixture" />))
  const events = container.querySelectorAll<HTMLButtonElement>(".event-list button")
  act(() => {
    events[0].dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true }))
  })
  expect(document.activeElement).toBe(events[1])
  expect(container.querySelector(".inspector pre")?.textContent).toBe(sample)
  expect(container.querySelector("strong")).toBeNull()
})

it("renders failed stages and rejected drafts without manufacturing scores", async () => {
  class Source {
    static instance: Source
    onmessage?: (event: { data: string }) => void
    close = vi.fn()
    constructor() {
      Source.instance = this
    }
  }
  vi.stubGlobal("EventSource", Source)
  await act(async () => root.render(<LiveRun id="fixture" />))
  act(() =>
    Source.instance.onmessage?.({
      data: JSON.stringify({
        status: "failed",
        tries: 1,
        events: [
          { stage: "draft", attempt: 1 },
          { stage: "rejected", attempt: 1, error: "bad draft" },
        ],
        error: "no candidate",
      }),
    }),
  )
  expect(container.textContent).toContain("bad draft")
  expect(container.textContent).toContain("no candidate")
  expect(container.querySelector(".bar")).toBeNull()
  expect(Source.instance.close).toHaveBeenCalled()
})
it("keeps unreadable reports visible with no score bars", async () => {
  vi.stubGlobal("fetch", () => read([{ id: "test", status: "unreadable", attempts: [] }]))
  await act(async () => root.render(<History />))
  expect(container.textContent).toContain("unreadable")
  expect(container.querySelector(".bar")).toBeNull()
})
