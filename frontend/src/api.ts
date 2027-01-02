export const project = new URLSearchParams(window.location.search).get("project") || ""
export const apiRoot = project
  ? "/api/project/" + (/^[a-z0-9][a-z0-9_-]{0,47}$/.test(project) ? project : "_invalid")
  : "/api"
import { useEffect, useState } from "react"

export type Status = {
  other_busy?: boolean
  batch?: string | null
  benchmark?: string | null
  active: string | null
  model_ready: boolean
}
export type Outcome = "detected" | "missed" | "flagged" | "benign_clear"
export type Counts = Record<Outcome, number>
export type Attempt = {
  attempt: number
  training?: Counts
  error?: string
  rule?: string
  diff?: string
  compared_to?: number
}
export type Summary = {
  id: string
  started?: string
  status: "running" | "failed" | "complete" | "unreadable" | "interrupted"
  mode?: string
  attempts: Attempt[]
  selected_attempt?: number
  held_out?: Counts
  training?: Counts
  failed_stage?: string
}
export type Detail = Summary & {
  grade?: { score: number; checks: { area: string; test: string; passed: boolean }[] }
  has_logs: boolean
  advisory?: { product: string; versions: string[]; expected_log_traces: string[] }
  rule?: string
  error?: string
  warnings: string[]
  events?: Step[]
}
export type Review = {
  status: "investigating" | "confirmed" | "exception"
  note: string
  updated: string
}

export type LogPage = {
  reviewed?: number
  exceptions?: number
  review_error?: string
  conditions?: { field: string; operator: string; expected: string[]; precision_warning: boolean }[]
  explanation_error?: string
  items: {
    id: string | null
    outcome: Outcome
    line: string | null
    review?: Review | null
    trace?: { passed: boolean; actual: string | null }[]
    explanation_error?: string
  }[]
  has_logs: boolean
  counts: Counts
  total: number
}
export type Step = {
  stage: "extract" | "draft" | "test" | "scored" | "rejected" | "revise" | "held_out"
  attempt?: number
  training?: Counts
  error?: string
}
export type Progress = { tries: number; events: Step[]; status: Summary["status"]; error?: string }

export class ApiError extends Error {
  field?: string
  constructor(message: string, field?: string) {
    super(message)
    this.field = field
  }
}

export async function api<T>(
  path: string,
  data?: FormData | string | Blob,
  signal?: AbortSignal,
): Promise<T> {
  const res = await fetch((path === "/projects" ? "/api" : apiRoot) + path, {
    method: data ? "POST" : "GET",
    body: data,
    signal,
    headers: data
      ? {
          "x-adv-request": "1",
          ...(typeof data === "string" ? { "Content-Type": "application/json" } : {}),
        }
      : {},
  })
  if (!res.ok) {
    const { detail } = await res.json().catch(() => ({}))
    throw new ApiError(
      typeof detail === "string"
        ? detail
        : detail?.message || detail?.[0]?.msg || "request failed (" + res.status + ")",
      detail?.field,
    )
  }
  return res.json()
}

// Don't show the previous request's result under a new split, page, or run.
export function useApi<T>(path: string, poll = 0) {
  const [current, setCurrent] = useState<{ path: string; value?: T; error?: string }>()
  const [refresh, setRefresh] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    let timeout = 0
    async function read() {
      try {
        const value = await api<T>(path, undefined, controller.signal)
        if (!controller.signal.aborted) setCurrent({ path, value })
      } catch (err) {
        if (!controller.signal.aborted) setCurrent({ path, error: (err as Error).message })
      }
      if (poll && !controller.signal.aborted) timeout = window.setTimeout(read, poll)
    }
    void read()
    return () => {
      controller.abort()
      clearTimeout(timeout)
    }
  }, [path, poll, refresh])
  return {
    ...(current?.path === path ? current : undefined),
    refresh: () => setRefresh((v) => v + 1),
  }
}
