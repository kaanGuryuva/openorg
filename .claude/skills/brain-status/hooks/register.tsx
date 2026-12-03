import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { Job, JobState, Nightly, OpsProblem, ProjectHealth, Snapshot, WikiFill } from '../types'

// The organisation root ($HOME/projects) and the owner's identity
// (org/settings.json), resolved once in refresh(); render only reads the snapshot.
let ROOT = ''
let IDENTITY = { owner: 'Owner', labelPrefix: 'com.openorg.brain' }
let LANG = 'en'
const EN_MESSAGES: Record<string, string> = {
  pane_status_sh_failed: 'could not run',
  pane_home_unreadable: 'brain ⚠ could not read $HOME',
  pane_status_failed: 'brain ⚠ {failed}: maintenance failed',
  pane_today: 'today {time}',
  pane_yesterday: 'yesterday {time}',
  pane_days_ago: '{days} days ago',
  pane_nightly_none: 'no maintenance yet',
  pane_nightly_failed: 'maintenance failed',
  pane_nightly_stale: 'maintenance overdue',
  pane_nightly_ok: 'maintenance ok',
  pane_job_running: 'running',
  pane_job_waiting: 'scheduled',
  pane_job_stopped: 'stopped',
  pane_job_problem: 'problem',
  pane_job_ondemand: 'on demand',
  pane_nightly_job: 'Nightly maintenance',
  pane_nightly_steps: '{count} step(s){time}',
  pane_day_job: 'Daytime maintenance',
  pane_opened: 'Brain pane opened.',
  pane_projects_healthy: '/{count} projects healthy',
  pane_days_pending: ' · {count} days waiting',
  pane_today_logged: ' · logged today',
  pane_today_not_logged: ' · not logged today',
  pane_questions: ' · {count} question(s)',
  pane_wiki_summary: '  wiki {pages} pages · fullest {fullest} ',
  pane_wiki_pct: '{pct}%',
  pane_wiki_over: ' · {count} page(s) over budget',
  pane_inbox: '{count} notification(s)',
  pane_bg_jobs: 'Background jobs',
}
let CATALOGUE: Record<string, Record<string, string>> = {}
const m = (key: string, vars: Record<string, string | number> = {}): string => {
  const tpl = CATALOGUE[key]?.[LANG] ?? CATALOGUE[key]?.en ?? EN_MESSAGES[key] ?? key
  return tpl.replace(/\{(\w+)\}/g, (_, k) => (k in vars ? String(vars[k]) : `{${k}}`))
}
// false when $HOME cannot be read; nothing is cached then, the next refresh tries again.
const resolveRoot = async ($: EngineInterface): Promise<boolean> => {
  if (ROOT) return true
  try {
    const home = (await $.process.run(['/bin/sh', '-c', 'printf %s "$HOME"'])).stdout.trim()
    if (!home.startsWith('/') || home === '/') return false
    ROOT = `${home}/projects`
    return true
  } catch {
    return false
  }
}
const text = (value: unknown) => (typeof value === 'string' && value.trim() ? value.trim() : undefined)
const PANE = 'brain-status'
const REFRESH_MS = 10 * 60 * 1000
// Same limit as ops/jobs.md for the nightly jobs.
const STALE_MS = 26 * 60 * 60 * 1000

// Budgets as in brain/engine/maintain.py: topic pages 8k each.
const TOPIC_BUDGET = 8_000

const wikiFill = async ($: EngineInterface, brain: string): Promise<WikiFill> => {
  const dir = `${brain}/wiki`
  const fill: WikiFill = { pages: 0, over: 0, fullest: '', fullestPct: 0 }
  if (!(await $.fs.exists(dir))) return fill
  const pages = (await $.fs.list(dir)).filter(entry => entry.kind === 'file' && entry.name.endsWith('.md'))
  for (const page of pages) {
    const pct = Math.round((page.size / TOPIC_BUDGET) * 100)
    fill.pages += 1
    if (pct > 100) fill.over += 1
    if (pct > fill.fullestPct) Object.assign(fill, { fullest: page.name.replace(/\.md$/, ''), fullestPct: pct })
  }
  return fill
}

const snapshot = atom({ plugin: 'brain-status', key: 'snapshot' } as const, null)

const day = (ms: number) => {
  const d = new Date(ms)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

const clock = (ms: number) => {
  const d = new Date(ms)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${pad(d.getDate())}.${pad(d.getMonth() + 1)} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

// The last run is everything after the last "Processing …" / "No unprocessed …"
// line, as in brain/engine/health.sh.
const lastRun = (log: string): 'ok' | 'failed' => {
  const lines = log.split('\n')
  let start = 0
  lines.forEach((line, i) => {
    if (/^Processing \d+ |^No unprocessed raw log/.test(line)) start = i
  })
  const run = lines.slice(start).join('\n')
  if (run.includes('Maintenance failed')) return 'failed'
  if (run.includes('Maintenance complete') || run.startsWith('No unprocessed')) return 'ok'
  return 'failed'
}

// Same rule as brain/engine/where.py: a project root holds org/memory/AGENTS.md.
// "root" is the organisation.
const projectRoot = (name: string) => (name === 'root' ? ROOT : `${ROOT}/work/${name}`)
const memoryDir = async ($: EngineInterface, name: string): Promise<string | null> => {
  const dir = `${projectRoot(name)}/org/memory`
  return (await $.fs.exists(`${dir}/AGENTS.md`)) ? dir : null
}

// Same chain as where.identity(): identity.*, the old top-level owner, defaults.
const loadIdentity = async ($: EngineInterface) => {
  try {
    const parsed = JSON.parse(await $.fs.read(`${ROOT}/org/settings.json`)) as Record<string, unknown> | null
    const block = parsed && typeof parsed.identity === 'object' && parsed.identity
      ? (parsed.identity as Record<string, unknown>) : {}
    IDENTITY = {
      owner: text(block.owner) ?? text(parsed?.owner) ?? 'Owner',
      labelPrefix: text(block.label_prefix) ?? 'com.openorg.brain',
    }
    LANG = parsed?.language === 'tr' ? 'tr' : 'en'
  } catch {
    IDENTITY = { owner: 'Owner', labelPrefix: 'com.openorg.brain' }
    LANG = 'en'
  }
  try {
    const raw = JSON.parse(await $.fs.read(`${ROOT}/brain/engine/messages.json`)) as Record<string, unknown>
    const next: Record<string, Record<string, string>> = {}
    for (const [k, v] of Object.entries(raw)) {
      if (v && typeof v === 'object' && !Array.isArray(v)) next[k] = v as Record<string, string>
    }
    CATALOGUE = next
  } catch {
    CATALOGUE = {}
  }
}
// Display name: org/settings.json projects.<id>.name (id: "root" or "work-<folder>").
const displayName = async ($: EngineInterface, name: string): Promise<string> => {
  try {
    const parsed = JSON.parse(await $.fs.read(`${ROOT}/org/settings.json`)) as {
      projects?: Record<string, { name?: string }>
    }
    const id = name === 'root' ? 'root' : `work-${name}`
    return parsed.projects?.[id]?.name || name
  } catch {
    return name
  }
}
const escapeRe = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

const project = async ($: EngineInterface, name: string, now: number): Promise<ProjectHealth> => {
  const brain = (await memoryDir($, name)) ?? `${projectRoot(name)}/org/memory`
  const logPath = `${brain}/raw/launchd-maintain.log`
  let nightly: Nightly = 'none'
  let lastRunMs = 0
  if (await $.fs.exists(logPath)) {
    lastRunMs = (await $.fs.stat(logPath)).mtimeMs
    nightly = lastRun(await $.fs.read(logPath))
    if (nightly === 'ok' && now - lastRunMs > STALE_MS) nightly = 'stale'
  }
  const today = `${day(now)}.md`
  const raw = (await $.fs.exists(`${brain}/raw`)) ? await $.fs.list(`${brain}/raw`) : []
  const days = raw.filter(entry => entry.kind === 'file' && /^\d{4}-\d{2}-\d{2}\.md$/.test(entry.name))

  // "- " lines under "## For <owner>" in QUESTIONS.md, up to the next heading.
  const questionsPath = `${brain}/QUESTIONS.md`
  const questions = (await $.fs.exists(questionsPath))
    ? ((await $.fs.read(questionsPath)).split(new RegExp(`^## For ${escapeRe(IDENTITY.owner)}\\s*$`, 'm'))[1] ?? '').split(/^## /m)[0]!
        .split('\n').filter(line => line.startsWith('- ')).length
    : 0

  return {
    name: await displayName($, name),
    nightly,
    questions,
    wiki: await wikiFill($, brain),
    lastRunMs,
    pending: days.filter(entry => entry.name !== today).length,
    loggedToday: days.some(entry => entry.name === today),
  }
}

// Every row of ops/status.sh. A scheduled job (nightly maintenance) is
// "waiting" between runs; a service with no schedule should always run, so
// not running is "stopped".
const opsJobs = async ($: EngineInterface): Promise<{ jobs: Job[]; ops: OpsProblem[] }> => {
  try {
    const { stdout } = await $.process.run([`${ROOT}/ops/status.sh`], { cwd: ROOT })
    const jobs = stdout
      .split('\n')
      .filter(line => /^\| (✅|⚠️|❓) \|/.test(line))
      .map(line => line.split('|').map(cell => cell.trim()))
      .map(([, mark = '', label = '', project = '', note = '']): Job => {
        const parts = note.split(' · ')
        const running = parts.includes('running')
        const rest = parts.filter(part => part !== 'running' && part !== 'on demand')
        const what = rest.pop() ?? ''
        let state: JobState
        if (mark !== '✅') state = 'problem'
        else if (note.startsWith('on demand')) state = 'ondemand'
        else if (running) state = 'running'
        else if (label.startsWith(`${IDENTITY.labelPrefix}.maintain`)) state = 'waiting'
        else state = 'stopped'
        return { label, project, what, state, note: rest.join(' · ') }
      })
    const ops = jobs
      .filter(job => job.state === 'problem')
      .map(job => ({ job: job.label, note: job.note || job.what }))
    return { jobs, ops }
  } catch {
    return { jobs: [], ops: [{ job: 'ops/status.sh', note: m('pane_status_sh_failed') }] }
  }
}

// Messages from project sessions waiting in ops/inbox/ (/notify-root).
const inboxCount = async ($: EngineInterface): Promise<number> => {
  try {
    const entries = await $.fs.list(`${ROOT}/ops/inbox`)
    return entries.filter(entry => entry.kind === 'file' && entry.name.endsWith('.md')).length
  } catch {
    return 0
  }
}

const refresh = async ($: EngineInterface) => {
  const now = Date.now()
  if (!(await resolveRoot($))) {
    $.ui.status(m('pane_home_unreadable'))
    return
  }
  await loadIdentity($)
  const entries = await $.fs.list(`${ROOT}/work`)
  const names: string[] = (await memoryDir($, 'root')) ? ['root'] : []
  for (const entry of entries) {
    if (entry.kind === 'dir' && (await memoryDir($, entry.name))) {
      names.push(entry.name)
    }
  }
  names.sort((a, b) => (a === 'root' ? -1 : b === 'root' ? 1 : a.localeCompare(b)))
  const projects = await Promise.all(names.map(name => project($, name, now)))
  const { jobs, ops } = await opsJobs($)
  const next: Snapshot = {
    checkedMs: now, projects, ops, jobs, inbox: await inboxCount($),
    nightlyLabel: `${IDENTITY.labelPrefix}.maintain`,
  }
  await update($, snapshot, () => next)

  const healthy = projects.filter(one => one.nightly === 'ok').length
  const failed = projects.filter(one => one.nightly === 'failed').map(one => one.name)
  const brain = failed.length > 0
    ? m('pane_status_failed', { failed: failed.join(', ') })
    : `brain ${healthy === projects.length ? '✓' : '·'} ${healthy}/${projects.length}`
  const opsText = next.ops.length > 0 ? ` · ops ⚠ ${next.ops.length}` : ''
  const inbox = next.inbox > 0 ? ` · 📥 ${next.inbox}` : ''
  $.ui.status(`${brain}${opsText}${inbox}`)
}

const hhmm = (ms: number) => clock(ms).slice(-5)

const ago = (ms: number, now: number) => {
  const days = Math.round((Date.parse(day(now)) - Date.parse(day(ms))) / 86400000)
  if (days === 0) return m('pane_today', { time: hhmm(ms) })
  if (days === 1) return m('pane_yesterday', { time: hhmm(ms) })
  return m('pane_days_ago', { days })
}

const nightlyText = (one: ProjectHealth) => {
  if (one.nightly === 'none') return m('pane_nightly_none')
  if (one.nightly === 'failed') return m('pane_nightly_failed')
  if (one.nightly === 'stale') return m('pane_nightly_stale')
  return m('pane_nightly_ok')
}

const tone = (one: ProjectHealth) =>
  one.nightly === 'failed' ? 'error' : one.nightly === 'ok' ? 'success' : 'warning'

const jobText = (state: JobState) => m(`pane_job_${state}`)
const jobTone = (state: JobState) =>
  state === 'running' ? 'success' : state === 'waiting' ? undefined : 'warning'

// ops/jobs.md keeps one row per project under the single nightly job, because
// each log is checked on its own. The pane shows them as one job and names only
// the parts with a problem.
const paneJobs = (jobs: Job[], nightlyLabel: string): Job[] => {
  const nightly = jobs.filter(job => job.label === nightlyLabel)
  if (nightly.length === 0) return jobs.filter(job => job.project !== 'system')
  const broken = nightly.filter(job => job.state === 'problem')
  const merged: Job = {
    label: nightlyLabel,
    project: m('pane_nightly_job'),
    // The start time comes from the job's own note in ops/jobs.md ("..., 04:00 in turn").
    what: m('pane_nightly_steps', {
      count: nightly.length,
      time: (t => (t ? `, ${t}` : ''))(nightly.map(job => job.what.match(/\b\d{2}:\d{2}\b/)?.[0]).find(Boolean)),
    }),
    state: broken.length > 0 ? 'problem' : nightly.some(job => job.state === 'running') ? 'running' : 'waiting',
    note: broken.map(job => `${job.project}: ${job.note || job.what}`).join(', '),
  }
  // The day run (<nightly>-day) gets a short row like the nightly one.
  const rest = jobs
    .filter(job => job.project !== 'system' && job.label !== nightlyLabel)
    .map(job =>
      job.label === `${nightlyLabel}-day`
        ? { ...job, project: m('pane_day_job'), what: job.what.match(/\b\d{2}:\d{2}\b/)?.[0] ?? '' }
        : job,
    )
  return [merged, ...rest]
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    await $.command.register({ name: 'brain', description: 'Show Brain health in the pane' })
    void refresh($)
    $.clock.every(REFRESH_MS, () => refresh($))

    return next(e)
  })

  on('command.run', { command: 'brain' }, async $ => {
    await refresh($)
    await $.ui.open({ id: PANE, title: 'Brain' })

    return { text: m('pane_opened') }
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Text } = $.ui.resolve(e)
    const shot = await read($, snapshot)
    if (!shot) return <Text dimColor>Checking…</Text>

    const now = shot.checkedMs
    const healthy = shot.projects.filter(one => one.nightly === 'ok').length
    // flexGrow does not reach the pane's own height; size to the surface, less
    // the pane's title row and borders, so the black fills it.
    const height = Math.max(8, (e.viewport?.rows ?? 24) - 3)

    return (
      // ANSI "black" is the terminal palette's own black, so the pane follows herdr's theme.
      <Box flexDirection="column" paddingX={1} paddingY={1} rowGap={1} height={height} overflow="hidden" backgroundColor="black">
        <Box flexDirection="row" justifyContent="space-between">
          <Text>
            <Text color={healthy === shot.projects.length ? 'success' : 'warning'}>{healthy}</Text>
            <Text dimColor>{m('pane_projects_healthy', { count: shot.projects.length })}</Text>
          </Text>
          <Text dimColor>{hhmm(now)}</Text>
        </Box>

        {shot.projects.map(one => (
          <Box flexDirection="column">
            <Box flexDirection="row" justifyContent="space-between">
              <Text>
                <Text color={tone(one)}>● </Text>
                <Text weight="medium">{one.name}</Text>
              </Text>
              <Text dimColor>{one.lastRunMs ? ago(one.lastRunMs, now) : '–'}</Text>
            </Box>
            <Text>
              <Text dimColor>{'  '}</Text>
              <Text color={one.nightly === 'ok' ? undefined : tone(one)} dimColor={one.nightly === 'ok'}>
                {nightlyText(one)}
              </Text>
              {one.pending > 1 && <Text color="warning">{m('pane_days_pending', { count: one.pending })}</Text>}
              <Text dimColor>{one.loggedToday ? m('pane_today_logged') : m('pane_today_not_logged')}</Text>
              {one.questions > 0 && <Text color="warning">{m('pane_questions', { count: one.questions })}</Text>}
            </Text>
            {one.wiki.pages > 0 && (
              <Text>
                <Text dimColor>{m('pane_wiki_summary', { pages: one.wiki.pages, fullest: one.wiki.fullest })}</Text>
                <Text color={one.wiki.fullestPct > 100 ? 'warning' : undefined} dimColor={one.wiki.fullestPct <= 80}>
                  {m('pane_wiki_pct', { pct: one.wiki.fullestPct })}
                </Text>
                {one.wiki.over > 0 && <Text color="warning">{m('pane_wiki_over', { count: one.wiki.over })}</Text>}
              </Text>
            )}
          </Box>
        ))}

        {shot.inbox > 0 && (
          <Text>
            <Text color="warning">● </Text>
            <Text>{m('pane_inbox', { count: shot.inbox })}</Text>
            <Text dimColor> ops/inbox/</Text>
          </Text>
        )}

        <Box flexDirection="column">
          <Text weight="medium">{m('pane_bg_jobs')}</Text>
          {paneJobs(shot.jobs, shot.nightlyLabel).map(job => (
            <Text>
              <Text color={jobTone(job.state)} dimColor={job.state === 'waiting'}>● </Text>
              <Text>{`${job.project} · ${job.what}`}</Text>
              <Text color={jobTone(job.state)} dimColor={job.state === 'waiting'}> {jobText(job.state)}</Text>
              {job.state === 'problem' && job.note && <Text dimColor> {job.note}</Text>}
            </Text>
          ))}
        </Box>
      </Box>
    )
  })
}
