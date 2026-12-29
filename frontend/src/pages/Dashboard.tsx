import { Home } from 'lucide-react'
import type { Go } from '../App'
import { api } from '../api'
import { Empty, Feedback, Meter, Page, Panel, Pill, Stat, label, money, num, useAction, useGet, when } from '../ui'
import type { Row } from '../ui'

export default function Dashboard({ go }: { go: Go }) {
  const summary = useGet<Row>('/api/dashboard/summary', () => 5000)
  const flows = useGet<Row[]>('/api/orchestrator/workflows', () => 5000)
  const jobs = useGet<Row[]>('/api/system/jobs', () => 5000)
  const usage = useGet<Row>('/api/ai/usage', () => 30000)
  const res = useGet<Row>('/api/system/resources', () => 5000)
  const ready = useGet<Row>('/api/system/readiness')
  const act = useAction()
  const s = summary.data, b = s?.breakdown, r = res.data
  const setup = ready.data ? [
    { ok: ready.data.agent_provider?.configured, name: 'Connect an AI model', why: 'Agents and workflows cannot run without one.', page: 'AI providers' },
    { ok: ready.data.ffmpeg && ready.data.ffprobe, name: 'Install FFmpeg', why: 'Needed for rendering and quality checks.', page: 'Settings' },
    { ok: ready.data.narration_available, name: 'Set up a narration voice', why: 'Needed for voice generation.', page: 'Production' },
    { ok: ready.data.youtube_oauth_configured, name: 'Add Google OAuth credentials', why: 'Needed for uploads and channel analytics.', page: 'Publishing' },
  ].filter(x => !x.ok) : []
  const open = (flows.data ?? []).filter(w => w.status !== 'completed')
  const recent = (jobs.data ?? []).slice(0, 7)

  return <Page icon={<Home size={23} />} title="Control center" intro="Current state of the backend, refreshed every five seconds."
    actions={<button className="primary-button" onClick={() => go('Workflows')}>New workflow</button>}>
    <Feedback act={act} />
    {setup.length > 0 && <Panel title="Set-up still needed">{setup.map(x => <div className="source-row" key={x.name}><div><b>{x.name}</b><small>{x.why}</small></div><button className="secondary-button" onClick={() => go(x.page)}>Open</button></div>)}</Panel>}
    <div className="stats-grid">
      <Stat name="System" value={s?.system_status ?? '…'} note={s && `${s.failed_jobs_24h} ${s.failed_jobs_24h === 1 ? 'job' : 'jobs'} failed in 24 hours`} />
      <Stat name="Active jobs" value={s?.running_jobs ?? '…'} note={b && `${b.active_renders} renders, ${b.pending_uploads} pending uploads`} />
      <Stat name="Workflows" value={b?.workflows ?? '…'} note={s && `${s.workflows_waiting} waiting for you, ${s.workflows_blocked} blocked or failed`} />
      <Stat name="AI use today" value={usage.data ? money(usage.data.today.cost_usd) : '…'} note={usage.data && `${num(usage.data.today.tokens)} tokens in ${usage.data.today.calls} calls${usage.data.calls_with_unknown_price_month ? '. Some prices are unknown' : ''}`} />
    </div>
    <div className="two">
      <Panel title="Open workflows" actions={<button className="text-button" onClick={() => go('Workflows')}>All workflows</button>}>
        {open.length ? open.slice(0, 6).map(w => {
          const stage = w.stages.find((x: Row) => !['completed', 'approved', 'skipped'].includes(x.status))
          return <div className="source-row" key={w.id}><div><b>#{w.id} {w.title}</b><small>{w.completed_stages} of {w.total_stages} stages done{stage ? `. Now: ${stage.name}` : ''}</small></div><Pill status={w.run_state} /></div>
        }) : <Empty>No open workflows. Start one to take a topic from research to a finished video.</Empty>}
      </Panel>
      <Panel title="Recent jobs" actions={<button className="text-button" onClick={() => go('Jobs & system')}>All jobs</button>}>
        {recent.length ? recent.map(j => <div className="source-row" key={j.id}><div><b>#{j.id} {label(j.job_type)}</b><small>{when(j.created_at)}{j.error ? `. ${j.error}` : j.message ? `. ${j.message}` : ''}</small></div><div className="stage-actions"><Pill status={j.status} />
          {['queued', 'running'].includes(j.status) && <button className="secondary-button" onClick={async () => { await act.run(() => api.post(`/api/system/jobs/${j.id}/cancel`), `Job #${j.id} is being cancelled.`); jobs.reload() }}>Cancel</button>}</div></div>) : <Empty>No jobs have run yet.</Empty>}
      </Panel>
    </div>
    <div className="two">
      <Panel title="Computer" intro="Live readings">
        {r ? <>
          <Meter percent={r.cpu_percent} text={`CPU ${num(r.cpu_percent, 0)}%`} />
          <Meter percent={r.memory.percent} text={`Memory ${r.memory.used_gb} of ${r.memory.total_gb} GB`} />
          <Meter percent={r.disk.percent} text={`Disk: ${r.disk.free_gb} GB free of ${r.disk.total_gb} GB`} />
          {r.gpu ? <Meter percent={r.gpu.memory_used_mb / r.gpu.memory_total_mb * 100} text={`${r.gpu.name}: ${num(r.gpu.memory_used_mb / 1024)} of ${num(r.gpu.memory_total_mb / 1024)} GB video memory, ${r.gpu.percent}% busy`} /> : <Empty>No NVIDIA graphics card was detected.</Empty>}
        </> : <Empty>{res.error || 'Loading…'}</Empty>}
      </Panel>
      <Panel title="Library">
        {b ? [['Production projects', b.production_projects, 'Production'], ['Research reports', b.research_reports, 'Research'], ['Idea batches', b.idea_batches, 'Ideas'], ['Media assets', b.media_assets, 'Footage'], ['Completed renders', b.completed_renders, 'Production'], ['Uploaded videos', b.uploaded_videos, 'Publishing']].map(([n, v, p]) =>
          <div className="source-row" key={n}><button className="text-button" onClick={() => go(p)}>{n}</button><b>{v}</b></div>) : <Empty>{summary.error || 'Loading…'}</Empty>}
      </Panel>
    </div>
  </Page>
}
