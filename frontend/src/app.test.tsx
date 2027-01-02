import { Coverage } from "./Coverage"
import { Benchmarks } from "./Benchmarks"
import { Analytics, quality } from "./Analytics"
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

async function uploadContents(body: FormData) {
  const results: Record<string, string> = {}
  for (const [field, file] of body) {
    expect(file).toBeInstanceOf(File)
    results[field] = await new Promise<string>((resolve, reject) => {
      const reader = new FileReader()
      reader.onload = () => resolve(reader.result as string)
      reader.onerror = () => reject(reader.error)
      reader.readAsText(file as File)
    })
  }
  return results
}

it("loads each complete case in one preview without submitting answers or starting a run", async () => {
  const { examples } = await import("./examples")
  const requests: { url: string; body: FormData }[] = []
  vi.stubGlobal("fetch", (url: string, options: RequestInit) => {
    requests.push({ url, body: options.body as FormData })
    return read({
      advisory: { text: sample },
      training: { text: "training" },
      held_out: { text: "held out" },
    })
  })
  const status = { model_ready: true, active: null }
  expect(examples).toHaveLength(5)
  for (const [i, example] of examples.entries()) {
    window.location.hash = "/examples"
    await act(async () => root.render(<NewRun status={status} library />))
    await act(() => vi.dynamicImportSettled())
    const row = container.querySelectorAll(".scenario")[i]
    expect(row.querySelector("h2")?.textContent).toBe(example.title)
    expect(row.querySelector(".answer")?.hasAttribute("hidden")).toBe(true)
    act(() => row.querySelector<HTMLButtonElement>(".answer-toggle")!.click())
    expect(row.textContent).toContain(example.review)
    expect(requests).toHaveLength(i)
    await act(async () => row.querySelector<HTMLButtonElement>(".load-case")!.click())
    expect(window.location.hash).toBe("#/")
    await act(async () => root.render(<NewRun status={status} />))
    expect(requests).toHaveLength(i + 1)
    expect(requests[i].url).toBe("/api/preview")
    expect(await uploadContents(requests[i].body)).toEqual({
      advisory: example.advisory,
      training: example.training,
      held_out: example.held_out,
    })
    expect(container.querySelector(".loaded-case")?.textContent).toContain(example.title)
    expect(container.querySelectorAll(".filename")).toHaveLength(3)
    expect(container.querySelector(".preview pre")?.textContent).toBe(sample)
  }

  await act(async () =>
    container.querySelector<HTMLButtonElement>('button[type="submit"]')!.click(),
  )
  expect(requests).toHaveLength(6)
  expect(requests[5].url).toBe("/api/runs?tries=5")
  expect(await uploadContents(requests[5].body)).toEqual(await uploadContents(requests[4].body))
  window.location.hash = "/"
})

it("keeps a manual selection while browsing and clears an example without stale previews", async () => {
  vi.stubGlobal("fetch", () => read({ advisory: { text: sample } }))
  async function show(library: boolean) {
    await act(async () => root.render(<NewRun library={library} />))
    if (library) await act(() => vi.dynamicImportSettled())
  }
  await show(false)
  const input = container.querySelector("#advisory")!
  Object.defineProperty(input, "files", { value: [new File([sample], "manual.txt")] })
  await act(async () => input.dispatchEvent(new Event("change", { bubbles: true })))
  await show(true)
  expect(container.textContent).toContain("replaces your current selection")
  await show(false)
  expect(container.querySelector(".filename")?.textContent).toBe("manual.txt")
  await show(true)
  await act(async () => container.querySelector<HTMLButtonElement>(".load-case")!.click())
  await show(false)
  await act(async () => container.querySelector<HTMLButtonElement>(".loaded-case button")!.click())
  expect(container.querySelector(".loaded-case, .filename, .preview")).toBeNull()
})

it("explains each saved outcome, escapes field values and identifies missing fields", async () => {
  const conditions = [{ field: "Action", operator: "contains", expected: ['"Export"', '"Copy"'] }]
  const items = ["detected", "missed", "flagged", "benign_clear"].map((outcome, i) => ({
    id: "r" + i,
    outcome,
    line: sample,
    trace: [{ passed: i % 2 === 0, actual: ['"Export"', null, '"Copy"', sample][i] }],
  }))
  vi.stubGlobal("fetch", (url: string) =>
    url.includes("/events")
      ? read({
          items,
          conditions,
          total: items.length,
          has_logs: true,
          counts: { detected: 1, missed: 1, flagged: 1, benign_clear: 1 },
        })
      : read({ status: "complete", held_out: scores, attempts: [], warnings: [] }),
  )
  await act(async () => root.render(<RunDetail id="fixture" />))
  const events = container.querySelectorAll<HTMLButtonElement>(".event-list button")
  const explanation = () => container.querySelector(".explanation")?.textContent
  expect(explanation()).toContain('Action contains "Export" or "Copy"')
  expect(explanation()).toContain("1/1 passed")
  act(() => events[1].click())
  expect(explanation()).toContain("[fail]")
  expect(explanation()).toContain("[field missing]")
  act(() => events[2].click())
  expect(explanation()).toContain("matched an event labelled benign")
  act(() => events[3].click())
  expect(explanation()).toContain(sample)
  expect(container.querySelector("strong")).toBeNull()
})

it("shows saved notes as text and keeps failed review edits on the correct training event", async () => {
  const requests: { url: string; body: string }[] = []
  const training = { ...scores, flagged: 1 }
  const review = { status: "investigating", note: sample, updated: "2026-12-23T18:00:00Z" }
  vi.stubGlobal("fetch", (url: string, options: RequestInit) => {
    if (options.method === "POST") {
      requests.push({ url, body: String(options.body) })
      return Promise.resolve({
        ok: false,
        json: async () => ({ detail: "review changed elsewhere" }),
      })
    }
    return url.includes("/events")
      ? read({
          items: [
            { id: "t3", outcome: "flagged", review, line: "original" },
            { id: "t4", outcome: "detected", line: "next" },
          ],
          reviewed: 0,
          exceptions: 0,
          total: 2,
          has_logs: true,
          counts: training,
        })
      : read({
          id: "fixture",
          status: "failed",
          attempts: [{ attempt: 1, training }],
          warnings: [],
        })
  })
  await act(async () => root.render(<RunDetail id="fixture" />))
  expect(container.querySelector(".review-note")?.textContent).toBe(sample)
  expect(container.querySelector("strong")).toBeNull()
  act(() => container.querySelector<HTMLButtonElement>(".review-actions button")!.click())
  act(() => container.querySelectorAll<HTMLInputElement>(".review input")[2].click())
  await act(async () => container.querySelector<HTMLButtonElement>(".review .outline")!.click())
  expect(requests[0].url).toBe("/api/runs/fixture/reviews?attempt=1")
  expect(JSON.parse(requests[0].body)).toEqual({
    event_id: "t3",
    previous: review.updated,
    decision: { status: "exception", note: sample },
  })
  expect(container.querySelector(".review textarea")).toBeTruthy()
  expect(container.textContent).toContain("review changed elsewhere")
  act(() => container.querySelectorAll<HTMLButtonElement>(".event-list button")[1].click())
  expect(container.querySelector(".review")).toBeNull()
})

it("compares a local baseline, inspects differences and clears stale results", async () => {
  const other = { ...scores, detected: 0, missed: 1 }
  const held = { final: scores, baseline: other, final_only: [2], baseline_only: [] }
  const training = { ...held, baseline: scores, final_only: [] }
  const requests: string[] = []
  vi.stubGlobal("fetch", (url: string, options: RequestInit) => {
    requests.push(url)
    if (url.endsWith("/compare")) {
      expect(options.body).toBeInstanceOf(Blob)
      return read({ title: sample, diff: "+ " + sample, held_out: held, training })
    }
    if (url.includes("/events"))
      return read({
        items: [{ id: "a", outcome: "detected", line: sample }],
        total: 1,
        has_logs: true,
        counts: scores,
      })
    return read({
      id: "fixture",
      status: "complete",
      rule: "final",
      selected_attempt: 2,
      has_logs: true,
      held_out: scores,
      attempts: [],
      warnings: [],
    })
  })
  await act(async () => root.render(<RunDetail id="fixture" />))
  const panel = container.querySelector(".comparison:has(.baseline-picker)")!
  const select = panel.querySelector("select")!
  function click(text: string) {
    const button = Array.from(panel.querySelectorAll("button")).find((b) =>
      b.textContent?.includes(text),
    )!
    button.click()
  }
  act(() => {
    select.value = "2"
    select.dispatchEvent(new Event("change", { bubbles: true }))
  })
  expect(panel.querySelector("textarea")?.value).toContain("4720")
  await act(async () => click("compare rules"))
  expect(requests).toContain("/api/runs/fixture/compare")
  expect(panel.querySelector("table")?.textContent).toContain("+1")
  await act(async () => click("final only"))
  expect(requests).toContain("/api/runs/fixture/events?limit=1&offset=2")
  expect(panel.querySelector(".change-row pre")?.textContent).toBe(sample)
  expect(panel.querySelector("strong")).toBeNull()
  act(() => click("training / 02"))
  expect(panel.textContent).toContain("both rules matched the same events")
  act(() => click("[ clear ]"))
  expect(panel.querySelector("table")).toBeNull()
})

it("previews only the final rule and discards the query when a mapping changes", async () => {
  const posts: unknown[] = []
  vi.stubGlobal("fetch", (url: string, options: RequestInit) => {
    if (url.endsWith("/export")) {
      if (options.method === "POST") {
        posts.push(JSON.parse(String(options.body)))
        return read({ filename: "rule-splunk.spl", query: sample })
      }
      return read({ fields: ["Action"] })
    }
    return read({
      id: "fixture",
      status: "complete",
      selected_attempt: 1,
      rule: "saved",
      attempts: [],
      warnings: [],
    })
  })
  await act(async () => root.render(<RunDetail id="fixture" />))
  const panel = container.querySelector<HTMLDetailsElement>(".rule-export")!
  await act(async () => {
    panel.open = true
    panel.dispatchEvent(new Event("toggle"))
  })
  await act(async () => panel.querySelector<HTMLButtonElement>("fieldset button")!.click())
  expect(posts).toEqual([{ target: "splunk", source: "", mapping: { Action: "Action" } }])
  expect(panel.querySelector("pre")?.textContent).toBe(sample)
  expect(panel.querySelector("strong")).toBeNull()
  const input = panel.querySelector<HTMLInputElement>("input[name=field-0]")!
  act(() => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(
      input,
      "Operation",
    )
    input.dispatchEvent(new Event("input", { bubbles: true }))
  })
  expect(panel.querySelector(".export-preview")).toBeNull()
})

it("distinguishes undefined metrics from genuine zero scores", () => {
  expect(quality({ detected: 0, missed: 0, flagged: 0, benign_clear: 12 })).toEqual({
    precision: null,
    recall: null,
    f1: null,
  })
  expect(quality({ detected: 0, missed: 2, flagged: 0, benign_clear: 1 })).toEqual({
    precision: null,
    recall: 0,
    f1: 0,
  })
  expect(quality({ detected: 0, missed: 0, flagged: 2, benign_clear: 1 })).toEqual({
    precision: 0,
    recall: null,
    f1: 0,
  })
  expect(quality({ detected: 4, missed: 2, flagged: 1, benign_clear: 9 })).toEqual({
    precision: 4 / 5,
    recall: 4 / 6,
    f1: 8 / 11,
  })
})

it("shows the latest completed matrix, pools counts and separates training from held-out scores", async () => {
  const held = { detected: 3, missed: 1, flagged: 2, benign_clear: 7 }
  const run = {
    status: "complete",
    mode: "local LLM",
    selected_attempt: 2,
    attempts: [
      { attempt: 1, error: "invalid" },
      { attempt: 2, training: scores },
    ],
    training: scores,
  }
  const request = vi.fn((_url: string) =>
    read([
      { ...run, id: "failed", status: "failed", held_out: held },
      { ...run, id: "new", held_out: held },
      { ...run, id: "old", held_out: scores },
    ]),
  )
  vi.stubGlobal("fetch", request)
  await act(async () => root.render(<Analytics />))
  expect(container.textContent).toContain("1 excluded")
  const matrix = () => Array.from(container.querySelectorAll("td"), (cell) => cell.textContent)
  expect(matrix()).toEqual(["3", "1", "2", "7"])
  const results = () =>
    Array.from(container.querySelectorAll("dd .gauge"), (cell) => cell.lastChild?.textContent)
  expect(results()).toEqual(["60.0%", "75.0%", "66.7%"])
  expect(container.textContent).toContain("rejected / no score")
  const select = container.querySelector("select")!
  act(() => {
    select.value = "all"
    select.dispatchEvent(new Event("change", { bubbles: true }))
  })
  expect(matrix()).toEqual(["4", "1", "2", "8"])
  expect(results()).toEqual(["66.7%", "80.0%", "72.7%"])
  const trend = container.querySelectorAll<HTMLButtonElement>(".quality-trend button")
  expect(trend).toHaveLength(2)
  expect(trend[0].textContent).toContain("old")
  act(() => trend[1].click())
  expect(matrix()).toEqual(["3", "1", "2", "7"])
  act(() => container.querySelectorAll<HTMLButtonElement>(".tabs button")[1].click())
  expect(matrix()).toEqual(["1", "0", "0", "1"])
  expect(request).toHaveBeenCalledTimes(1)
  expect(request.mock.calls[0][0]).toBe("/api/runs")
})

it("keeps empty history free of invented scores", async () => {
  vi.stubGlobal("fetch", () => read([]))
  await act(async () => root.render(<Analytics />))
  expect(container.textContent).toContain("no completed runs")
  expect(container.querySelector("table,.gauge")).toBeNull()
})

it("separates benchmark failures from successful trials", async () => {
  vi.stubGlobal("fetch", () =>
    read({
      models: ["a"],
      scenarios: ["example"],
      unreadable: 0,
      batches: [
        {
          models: ["a"],
          scenario: "example",
          repeats: 3,
          started: "2026-01-01",
          status: "partial",
          trials: [
            { model: "a", seconds: 10, variant: 1, counts: scores },
            { model: "a", seconds: 4, variant: 1, counts: scores },
            { model: "a", seconds: 2, error: "invalid draft" },
          ],
        },
      ],
    }),
  )
  await act(async () => root.render(<Benchmarks busy={false} />))
  expect(container.textContent).toContain("2 successful / 1 failed")
  expect(container.textContent).toContain("mean time 7.00s")
  expect(container.textContent).toContain("distinct selections 1")
  expect(container.textContent).toContain("invalid draft")
})

it("requires analyst verification and passes only the two labelled splits to preview", async () => {
  const requests: { url: string; body: FormData }[] = []
  vi.stubGlobal("fetch", (url: string, options: RequestInit) => {
    requests.push({ url, body: options.body as FormData })
    if (url.includes("/import/"))
      return read({
        source: "jsonl",
        columns: { Action: "Action" },
        normalized: { Action: "EventID" },
        rows: [
          {
            id: "a",
            label: "malicious",
            position: 1,
            converted: { Action: JSON.stringify("9223372036854775807") },
            event: { Action: "9223372036854775807" },
          },
          {
            id: "b",
            label: "",
            position: 2,
            converted: {},
            event: { Action: JSON.stringify(sample) },
          },
        ],
      })
    return read({ training: { text: "training" }, held_out: { text: "held" } })
  })
  await act(async () => root.render(<NewRun />))
  act(() => container.querySelector<HTMLButtonElement>(".import-actions button")!.click())
  const file = container.querySelector('input[type="file"]')!
  Object.defineProperty(file, "files", { value: [new File(["local"], "input.jsonl")] })
  await act(async () => file.dispatchEvent(new Event("change", { bubbles: true })))
  const check = container.querySelector<HTMLInputElement>('input[type="checkbox"]')!
  expect(check.disabled).toBe(true)
  const label =
    container.querySelector<HTMLSelectElement>(".import-row:last-of-type select") ??
    container.querySelectorAll<HTMLSelectElement>(".import-row select")[1]
  act(() => {
    label.value = "benign"
    label.dispatchEvent(new Event("change", { bubbles: true }))
  })
  expect(container.querySelector("strong")).toBeNull()
  act(() => check.click())
  const profile = container.querySelector<HTMLSelectElement>(
    "section .tools select:has(option[value=standard])",
  )!
  function switchProfile(value: string) {
    act(() => {
      profile.value = value
      profile.dispatchEvent(new Event("change", { bubbles: true }))
    })
  }
  switchProfile("source")
  expect(check.checked).toBe(false)
  expect(container.querySelector(".import-row pre")?.textContent).toBe(
    '{"Action":9223372036854775807}',
  )
  switchProfile("standard")
  act(() => check.click())
  await act(async () =>
    container
      .querySelector<HTMLButtonElement>("section button.outline:enabled:last-child")!
      .click(),
  )
  expect(requests.map((r) => r.url)).toEqual(["/api/import/logs/jsonl", "/api/preview"])
  const files = await uploadContents(requests[1].body)
  expect(JSON.parse(files.training).event).toEqual({ EventID: "9223372036854775807" })
  expect(files.training).not.toContain(sample)
  expect(JSON.parse(files.held_out).label).toBe("benign")
})

it("previews only the chosen advisory record while retaining previously selected logs", async () => {
  const requests: { url: string; body: FormData }[] = []
  vi.stubGlobal("fetch", (url: string, options: RequestInit) => {
    requests.push({ url, body: options.body as FormData })
    if (url.endsWith("/import/advisory"))
      return read({
        source: "nvd json",
        records: [
          { ids: [], text: "é".repeat(8200) },
          { ids: ["CVE-2099-1001"], text: sample },
        ],
      })
    return read({ training: { text: "training" }, held_out: { text: "private" } })
  })
  await act(async () => root.render(<NewRun />))
  async function choose(selector: string, content: string) {
    const file = container.querySelector(selector)!
    Object.defineProperty(file, "files", { value: [new File([content], "local")] })
    await act(async () => file.dispatchEvent(new Event("change", { bubbles: true })))
  }
  await choose("#training", "training")
  await choose("#held_out", "private")
  act(() =>
    container.querySelector<HTMLButtonElement>(".import-actions button:last-child")!.click(),
  )
  await choose('input[type="file"]', "advisory only")
  expect(requests[2].url).toBe("/api/import/advisory")
  expect(requests[2].body).toBeInstanceOf(File)
  const apply = container.querySelector<HTMLButtonElement>("section button.outline")!
  expect(apply.disabled).toBe(true)
  const select = container.querySelector("select")!
  act(() => {
    select.value = "1"
    select.dispatchEvent(new Event("change", { bubbles: true }))
  })
  expect(container.querySelector("textarea")!.value).toBe(sample)
  expect(container.querySelector("strong")).toBeNull()
  await act(async () => apply.click())
  expect(requests[3].url).toBe("/api/preview")
  expect(await uploadContents(requests[3].body)).toEqual({
    training: "training",
    held_out: "private",
    advisory: sample,
  })
})

it("shows mapping gaps from current rule versions only", async () => {
  vi.stubGlobal("fetch", (url: string) =>
    read(
      url.endsWith("/techniques")
        ? { T1: "one / test", T2: "two / test" }
        : [
            { name: "alpha", version: 1, techniques: ["T1"] },
            { name: "alpha", version: 2, techniques: [] },
            { name: "beta", version: 1, techniques: ["T2"] },
          ],
    ),
  )
  await act(async () => root.render(<Coverage />))
  expect(container.textContent).toContain("1/2 mapped / 1 gaps")
  expect(container.textContent).toContain("alpha v2")
  act(() => container.querySelector("button")!.click())
  expect(container.textContent).toContain("T1")
  expect(container.textContent).not.toContain("T2")
})

it("sends exactly three files per batch case without review data", async () => {
  const { Batches } = await import("./Batches")
  let request: FormData | undefined
  vi.stubGlobal("fetch", (url: string, opts: RequestInit) => {
    if (url.includes("?cases=")) {
      request = opts.body as FormData
      return read({ id: "job" })
    }
    return read([])
  })
  await act(async () => root.render(<Batches status={{ model_ready: true, active: null }} />))
  container.querySelectorAll("select").forEach((s, i) =>
    act(() => {
      s.value = String(i)
      s.dispatchEvent(new Event("change", { bubbles: true }))
    }),
  )
  await act(async () =>
    container
      .querySelector("form")!
      .dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })),
  )
  expect([...request!.keys()]).toEqual([
    "0-advisory",
    "0-training",
    "0-held_out",
    "1-advisory",
    "1-training",
    "1-held_out",
  ])
})

it("keeps confidence conservative on small and empty samples", async () => {
  const { interval } = await import("./Confidence")
  expect(interval(0, 0)).toBeNull()
  expect(interval(2, 2)![0]).toBeCloseTo(0.3424, 3)
  expect(interval(0, 2)![1]).toBeCloseTo(0.6576, 3)
  expect(interval(200, 200)![0]).toBeGreaterThan(0.98)
})

it("tracks frozen candidate changes without bridging a failed run", async () => {
  const { Drift } = await import("./Drift")
  const first = { detected: 2, missed: 0, flagged: 0, benign_clear: 1 }
  const second = { ...first, detected: 1, missed: 1 }
  act(() =>
    root.render(
      <Drift
        rows={[
          { id: "b", counts: second },
          { id: "a", counts: first },
          { id: "c" },
          { id: "d", counts: first },
        ]}
      />,
    ),
  )
  expect(container.textContent).toContain("decline 50.0 pp")
  expect(container.textContent).toContain("comparison failed")
  expect(container.textContent).not.toContain("increase")
})
