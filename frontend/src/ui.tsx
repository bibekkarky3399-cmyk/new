import { useCallback, useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { api } from './api'

export type Row = Record<string, any>

/* ---------- data ---------- */

/** Load from the backend, and keep reloading while `poll` returns a delay. */
export function useGet<T = any>(path: string | null, poll?: (data: T) => number | false) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState('')
  const [failures, setFailures] = useState(0) // the same error twice must still schedule another try
  const pollRef = useRef(poll)
  pollRef.current = poll
  const token = useRef(0)

  const reload = useCallback(async () => {
    const mine = ++token.current
    if (!path) { setData(null); return null }
    try {
      const d = await api.get<T>(path)
      if (mine === token.current) { setData(d); setError('') }
      return d
    } catch (e: any) {
      if (mine === token.current) { setError(e.message); setFailures(n => n + 1) }
      return null
    }
  }, [path])

  useEffect(() => { setData(null); setError(''); reload(); return () => { token.current++ } }, [reload])
  useEffect(() => {
    const ms = data && pollRef.current ? pollRef.current(data) : false
    // After a failed poll keep trying, slowly, so the page recovers when the backend returns.
    if (!ms && !error) return
    const t = window.setTimeout(reload, error ? 5000 : ms || 5000)
    return () => window.clearTimeout(t)
  }, [data, error, failures, reload])
  return { data, error, reload, setData }
}

export type Action = ReturnType<typeof useAction>
/** Run one operation at a time and report its real outcome. */
export function useAction() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const run = useCallback(async <T,>(work: () => Promise<T>, done?: string | ((r: T) => string)): Promise<T | undefined> => {
    setBusy(true); setError(''); setNotice('')
    try {
      const r = await work()
      if (done) setNotice(typeof done === 'function' ? done(r) : done)
      return r
    } catch (e: any) {
      setError(e.message || 'The operation failed.')
      return undefined
    } finally { setBusy(false) }
  }, [])
  return { busy, error, notice, run, setError, setNotice }
}

export function Feedback({ act, error }: { act?: Action; error?: string }) {
  return <div aria-live="polite">
    {(act?.error || error) && <div className="error-banner" role="alert">{act?.error || error}</div>}
    {act?.notice && <div className="success-banner">{act.notice}</div>}
  </div>
}

/* ---------- formatting ---------- */

export const label = (s: string) => { const t = String(s || '').replace(/_/g, ' '); return t.charAt(0).toUpperCase() + t.slice(1) }
export const num = (v: any, digits = 1) => v === null || v === undefined ? 'Not available' : typeof v === 'number' ? v.toLocaleString(undefined, { maximumFractionDigits: digits }) : String(v)
export const money = (v: any) => v === null || v === undefined ? 'Unknown price' : v === 0 ? '$0' : v < 0.01 ? '<$0.01' : `$${v.toFixed(2)}`
export const when = (v?: string | null) => {
  if (!v) return ''
  const d = new Date(/[zZ]|[+-]\d\d:\d\d$/.test(v) ? v : `${v}Z`)
  return isNaN(+d) ? v : d.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}
export const bytes = (n: number) => n >= 1e9 ? `${(n / 1e9).toFixed(1)} GB` : n >= 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1e3))} KB`
export const lines = (s: string) => s.split(/\r?\n/).map(x => x.trim()).filter(Boolean)
export const isoDay = (daysAgo = 0) => new Date(Date.now() - daysAgo * 864e5).toISOString().slice(0, 10)
/** Only ever link to web addresses, because source URLs come from outside. */
export const Link = ({ href, children }: { href?: string; children: ReactNode }) =>
  href && /^https?:\/\//i.test(href) ? <a href={href} target="_blank" rel="noreferrer">{children}</a> : null

const TONE: Record<string, string> = {
  completed: 'success', approved: 'success', uploaded: 'success', supported: 'success', clear: 'success', enabled: 'success', connected: 'success',
  failed: 'danger', blocked: 'danger', unsupported: 'danger', conflicting: 'danger', unknown: 'danger', disabled: 'pending',
  running: 'active', in_progress: 'active', rendering: 'active', uploading: 'active', cancelling: 'active', pausing: 'active',
  pass: 'success', ok: 'success', current: 'success', warning: 'pending', critical: 'danger', changed: 'danger', unread: 'pending', unreachable: 'pending',
  posted: 'success', needs_review: 'pending', outdated: 'pending', draft: 'pending', planned: 'pending', workflow_deleted: 'pending', idle: 'pending',
  queued: 'pending', awaiting_approval: 'pending', partial: 'pending', paused: 'pending', cancelled: 'pending', prepared: 'pending',
}
export const Pill = ({ status, text }: { status: string; text?: string }) =>
  <span className={`status-pill ${TONE[status] ?? ''}`}>{text ?? (status === 'in_progress' ? 'Running' : status === 'not_started' ? 'Pending' : label(status))}</span>

/* ---------- layout ---------- */

export function Page({ icon, title, intro, actions, children }: { icon: ReactNode; title: string; intro: string; actions?: ReactNode; children: ReactNode }) {
  return <div className="page-content subpage">
    <div className="subpage-title"><div className="subpage-icon">{icon}</div><div className="grow"><h1>{title}</h1><p>{intro}</p></div>{actions}</div>
    {children}
  </div>
}
export function Panel({ title, intro, actions, children }: { title?: ReactNode; intro?: ReactNode; actions?: ReactNode; children?: ReactNode }) {
  return <section className="panel stack">
    {(title || actions) && <div className="panel-heading"><div><h3>{title}</h3>{intro && <p>{intro}</p>}</div>{actions && <div className="stage-actions">{actions}</div>}</div>}
    {children}
  </section>
}
export const Field = ({ name, hint, wide, children }: { name: string; hint?: string; wide?: boolean; children: ReactNode }) =>
  <label className={`field ${wide ? 'wide' : ''}`}><span>{name}</span>{children}{hint && <small>{hint}</small>}</label>
export const Check = ({ checked, onChange, children, disabled }: { checked: boolean; onChange: (v: boolean) => void; children: ReactNode; disabled?: boolean }) =>
  <label className="script-approval"><input type="checkbox" checked={checked} disabled={disabled} onChange={e => onChange(e.target.checked)} /><span>{children}</span></label>
export const Empty = ({ children }: { children: ReactNode }) => <p className="limitation">{children}</p>
export const Stat = ({ name, value, note }: { name: string; value: ReactNode; note?: ReactNode }) =>
  <div className="stat-card"><span className="stat-label">{name}</span><strong className="stat-value">{value}</strong>{note && <small>{note}</small>}</div>
export const Meter = ({ percent, text }: { percent: number | null | undefined; text: string }) =>
  <div className="meter"><span>{text}</span>{percent !== null && percent !== undefined && <div className="progress-track" role="progressbar" aria-label={text} aria-valuenow={Math.round(percent)} aria-valuemin={0} aria-valuemax={100}><div style={{ width: `${Math.min(100, percent)}%` }} /></div>}</div>
export function Tabs({ tabs, value, onChange }: { tabs: string[]; value: string; onChange: (t: string) => void }) {
  return <div className="tabs" role="tablist">{tabs.map(t => <button key={t} role="tab" aria-selected={t === value} onClick={() => onChange(t)}>{t}</button>)}</div>
}

/** Readable view of any structured result, so nothing an agent returned is hidden. */
export function Data({ value }: { value: any }): JSX.Element {
  if (value === null || value === undefined || value === '') return <span className="muted">Not available</span>
  if (Array.isArray(value)) return value.length ? <ul className="data">{value.map((v, i) => <li key={i}><Data value={v} /></li>)}</ul> : <span className="muted">None</span>
  if (typeof value === 'object') return <dl className="data">{Object.entries(value).map(([k, v]) => <div key={k}><dt>{label(k)}</dt><dd><Data value={v} /></dd></div>)}</dl>
  if (typeof value === 'string' && /^https?:\/\/\S+$/.test(value)) return <Link href={value}>{value}</Link>
  return <span>{typeof value === 'boolean' ? (value ? 'Yes' : 'No') : String(value)}</span>
}

/* ---------- approvals ---------- */

/** The owner must type the phrase. The backend checks it again. */
export function PhraseApproval({ phrase, button, busy, onApprove }: { phrase: string; button: string; busy?: boolean; onApprove: (phrase: string, by: string) => void }) {
  const [typed, setTyped] = useState('')
  const [by, setBy] = useState('')
  return <form className="approval" onSubmit={e => { e.preventDefault(); onApprove(typed, by.trim()) }}>
    <Field name="Your name"><input value={by} onChange={e => setBy(e.target.value)} autoComplete="name" /></Field>
    <Field name={`Type: ${phrase}`}><input value={typed} onChange={e => setTyped(e.target.value)} autoComplete="off" /></Field>
    <button className="primary-button" disabled={busy || typed !== phrase || !by.trim()}>{button}</button>
  </form>
}

/* ---------- agents ---------- */

/** Start an agent, follow its real status, then hand back the finished run. */
export function AgentAction({ agent, input, children, onDone, disabled, primary, show }: { agent: string; input: () => Row; children: ReactNode; onDone?: (run: Row) => void; disabled?: boolean; primary?: boolean; show?: boolean }) {
  const act = useAction()
  const [started, setStarted] = useState<{ run: number; job: number } | null>(null)
  const live = (r: Row) => ['queued', 'running'].includes(r.status)
  const { data: run, error } = useGet<Row>(started ? `/api/orchestrator/agents/runs/${started.run}` : null, r => live(r) && 1500)
  const reported = useRef(0)
  useEffect(() => {
    if (run && run.status === 'completed' && reported.current !== run.id) { reported.current = run.id; onDone?.(run) }
  }, [run, onDone])
  const working = !!run && live(run)
  return <div className="agent-action">
    <div className="stage-actions">
      <button className={primary ? 'primary-button' : 'secondary-button'} disabled={disabled || act.busy || working} onClick={async () => {
        const r = await act.run(() => api.post(`/api/orchestrator/agents/${agent}/run`, { input: input() }))
        if (r?.job_id) setStarted({ run: r.run_id, job: r.job_id })
        else if (r) { setStarted(null); act.setError(`Not run. ${r.message}`) }
      }}>{working ? (run!.status === 'queued' ? 'Queued…' : 'Working…') : children}</button>
      {working && started && <button className="secondary-button" onClick={() => act.run(() => api.post(`/api/system/jobs/${started.job}/cancel`), 'Cancellation requested. The current model call finishes first.')}>Cancel</button>}
      {run && !working && <small className="muted">Run #{run.id}: {label(run.status)}, {num(run.input_tokens + run.output_tokens)} tokens, {money(run.cost_usd)}</small>}
    </div>
    <Feedback act={act} error={run?.error || error} />
    {show && run?.status === 'completed' && <Data value={run.output} />}
  </div>
}

/** Run log of a background job. */
export function JobLog({ id }: { id: number }) {
  const { data, error } = useGet<Row>(`/api/system/jobs/${id}`, j => ['queued', 'running', 'cancelling'].includes(j.status) && 2000)
  if (error) return <Feedback error={error} />
  if (!data) return <Empty>Loading…</Empty>
  return <div className="log" tabIndex={0} aria-label={`Log of job ${id}`}>
    {data.logs.length ? data.logs.map((l: Row) => <div key={l.id} className={l.level}><time>{when(l.at)}</time> {l.message}</div>) : 'Nothing logged yet.'}
  </div>
}

export function ProjectPicker({ value, onChange, projects }: { value: number | null; onChange: (id: number | null) => void; projects: Row[] }) {
  return <Field name="Project"><select value={value ?? ''} onChange={e => onChange(e.target.value ? Number(e.target.value) : null)}>
    <option value="">Choose a project</option>{projects.map(p => <option key={p.id} value={p.id}>#{p.id} {p.title}</option>)}
  </select></Field>
}
/** The chosen project is remembered, so moving between workspaces keeps your place. */
export function useProject() {
  const [id, set] = useState<number | null>(() => Number(sessionStorage.getItem('ytai.project')) || null)
  const list = useGet<Row[]>('/api/production/projects')
  const setId = useCallback((v: number | null) => { v ? sessionStorage.setItem('ytai.project', String(v)) : sessionStorage.removeItem('ytai.project'); set(v) }, [])
  const project = list.data?.find(p => p.id === id) ?? null
  return { id: project ? id : null, setId, projects: list.data ?? [], project, reload: list.reload, error: list.error }
}

/* ---------- shared by the studios ---------- */

/** Show pictures the backend draws from unsaved work. Calls are delayed a little while you type. */
export function useDrawing(path: string, body: any, on = true) {
  const [src, setSrc] = useState(''), [error, setError] = useState(''), text = JSON.stringify(body)
  useEffect(() => {
    if (!on) return
    let live = true
    const t = window.setTimeout(async () => {
      try { const b = await api.picture(path, JSON.parse(text)); if (live) { setSrc(URL.createObjectURL(b)); setError('') } } catch (e: any) { if (live) setError(e.message) }
    }, 350)
    return () => { live = false; window.clearTimeout(t) }
  }, [path, text, on])
  useEffect(() => () => { if (src) URL.revokeObjectURL(src) }, [src])
  return { src, error }
}

/** Follow one background job and report when it ends. */
export function JobProgress({ id, onDone }: { id: number; onDone: () => void }) {
  const act = useAction(), told = useRef(0), { data: j } = useGet<Row>(`/api/system/jobs/${id}`, x => ['queued', 'running', 'cancelling'].includes(x.status) && 1200)
  const live = !!j && ['queued', 'running', 'cancelling'].includes(j.status)
  useEffect(() => { if (j && !live && told.current !== id) { told.current = id; onDone() } }, [j, live, id, onDone])
  if (!j) return <Empty>Starting…</Empty>
  return <div><div className="stage-actions"><Pill status={j.status} /><small className="muted">{j.message}</small>{live && <button className="secondary-button" onClick={() => act.run(() => api.post(`/api/system/jobs/${id}/cancel`), 'Cancellation requested.')}>Cancel</button>}</div>
    {live && <Meter percent={j.progress ?? 0} text={`${j.progress ?? 0}%`} />}<Feedback act={act} error={j.status === 'failed' ? j.error : ''} /></div>
}

type SettingField = [key: string, name: string, kind?: 'text' | 'long' | 'number' | 'check' | 'color', hint?: string]
/** Edit one group of saved settings. The backend validates it and falls back to its own defaults on reset. */
export function SettingsForm({ group, fields, title, intro, children, onSaved }: { group: string; fields: SettingField[]; title: string; intro?: string; children?: (s: Row, set: (k: string, v: any) => void) => ReactNode; onSaved?: () => void }) {
  const saved = useGet<Row>(`/api/settings/${group}`), [s, setS] = useState<Row | null>(null), act = useAction()
  useEffect(() => setS(saved.data), [saved.data])
  const set = (k: string, v: any) => setS(x => ({ ...x, [k]: v }))
  if (!s) return <Panel title={title}><Empty>{saved.error || 'Loading…'}</Empty></Panel>
  return <Panel title={title} intro={intro}><div className="form">{fields.map(([k, name, kind = 'text', hint]) => kind === 'check' ? <Check key={k} checked={!!s[k]} onChange={v => set(k, v)}>{name}</Check>
    : <Field key={k} name={name} hint={hint} wide={kind === 'long'}>{kind === 'long' ? <textarea value={s[k] ?? ''} onChange={e => set(k, e.target.value)} /> : <input type={kind} step="any" value={s[k] ?? ''} onChange={e => set(k, kind === 'number' ? Number(e.target.value) : e.target.value)} />}</Field>)}</div>
    {children?.(s, set)}
    <div className="stage-actions"><button className="primary-button" disabled={act.busy} onClick={async () => { if (await act.run(() => api.put(`/api/settings/${group}`, s), 'Saved.')) onSaved?.() }}>Save</button><button className="secondary-button" disabled={act.busy} onClick={async () => { if (confirm(`Set “${title}” back to its defaults? The current values are kept in the audit history.`) && await act.run(() => api.post(`/api/control/settings/${group}/reset`), 'Defaults restored.')) { saved.reload(); onSaved?.() } }}>Reset</button></div><Feedback act={act} /></Panel>
}

export const AssetSelect = ({ assets, value, onChange, kinds = ['image'], name = 'File', none = 'None' }: { assets: Row[]; value: number | null; onChange: (v: number | null) => void; kinds?: string[]; name?: string; none?: string }) =>
  <Field name={name}><select value={value ?? ''} onChange={e => onChange(e.target.value ? Number(e.target.value) : null)}><option value="">{none}</option>{assets.filter(a => kinds.includes(a.media_type)).map(a => <option key={a.id} value={a.id}>#{a.id} {a.name}{a.approved ? '' : ' (rights not approved)'}</option>)}</select></Field>
export const Num = ({ name, value, onChange, step = 0.05, min, max, hint }: { name: string; value: any; onChange: (v: any) => void; step?: number; min?: number; max?: number; hint?: string }) =>
  <Field name={name} hint={hint}><input type="number" step={step} min={min} max={max} value={value ?? ''} onChange={e => onChange(e.target.value === '' ? null : Number(e.target.value))} /></Field>
export const Pick = ({ name, value, options, onChange }: { name: string; value: any; options: readonly (string | [string, string])[]; onChange: (v: string) => void }) =>
  <Field name={name}><select value={value ?? ''} onChange={e => onChange(e.target.value)}>{options.map(o => { const [v, n] = Array.isArray(o) ? o : [o, label(o)]; return <option key={v} value={v}>{n}</option> })}</select></Field>
