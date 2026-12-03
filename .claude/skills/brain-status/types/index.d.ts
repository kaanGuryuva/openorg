export type Nightly = 'ok' | 'failed' | 'stale' | 'none'

export type ProjectHealth = {
  name: string
  nightly: Nightly
  lastRunMs: number
  pending: number
  loggedToday: boolean
  questions: number
  wiki: WikiFill
}

// How full the wiki pages are against maintenance's size budgets.
export type WikiFill = { pages: number; over: number; fullest: string; fullestPct: number }

export type OpsProblem = { job: string; note: string }

// One row of ops/status.sh: a background job and what it is doing now.
export type JobState = 'running' | 'waiting' | 'stopped' | 'problem' | 'ondemand'
export type Job = { label: string; project: string; what: string; state: JobState; note: string }

export type Snapshot = {
  checkedMs: number
  projects: ProjectHealth[]
  ops: OpsProblem[]
  jobs: Job[]
  inbox: number
  nightlyLabel: string
}

declare module 'claude-code' {
  interface PluginState {
    'brain-status': { snapshot: Snapshot | null }
  }
}
