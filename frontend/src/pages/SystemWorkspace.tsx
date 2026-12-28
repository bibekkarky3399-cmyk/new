import { useEffect, useState } from 'react'
import { Server } from 'lucide-react'
import { api } from '../api'
import { Check, Data, Empty, Feedback, Field, JobLog, Meter, Page, Panel, Pill, Tabs, bytes, label, num, useAction, useGet, when } from '../ui'
import type { Row } from '../ui'

function Jobs() {
  const [status, setStatus] = useState(''), jobs = useGet<Row[]>(`/api/system/jobs${status ? `?status=${status}` : ''}`, () => 3000), [open, setOpen] = useState<number | null>(null), act = useAction()
  const send = async (j: Row, what: string) => { await act.run(() => api.post(`/api/system/jobs/${j.id}/${what}`), what === 'retry' ? `Job #${j.id} queued again.` : `Job #${j.id} is being cancelled.`); jobs.reload() }
  return <Panel title="Background jobs" intro="Jobs are stored in the database and survive a restart." actions={<select aria-label="Status" value={status} onChange={e => setStatus(e.target.value)}><option value="">All</option>{['queued', 'running', 'completed', 'failed', 'cancelled'].map(s => <option key={s} value={s}>{label(s)}</option>)}</select>}><Feedback act={act} error={jobs.error} />
    {jobs.data?.map(j => <div className="stage" key={j.id}><div className="source-row"><div><b>#{j.id} {label(j.job_type)}</b><small>Created {when(j.created_at)}{j.started_at && `, started ${when(j.started_at)}`}{j.completed_at && `, ended ${when(j.completed_at)}`}. Attempt {j.attempts} of {j.max_attempts}.</small>{j.message && <small>{j.message}</small>}{j.error && <small className="error-text">{j.error}</small>}</div><div className="stage-actions"><Pill status={j.status} /><button className="secondary-button" onClick={() => setOpen(open === j.id ? null : j.id)}>{open === j.id ? 'Close' : 'Log'}</button>
      {['queued', 'running'].includes(j.status) && <button className="secondary-button" disabled={act.busy} onClick={() => send(j, 'cancel')}>Cancel</button>}{['failed', 'cancelled'].includes(j.status) && !['youtube_upload', 'production_render', 'workflow_run'].includes(j.job_type) && <button className="secondary-button" disabled={act.busy} onClick={() => send(j, 'retry')}>Retry</button>}</div></div>
      {j.status === 'running' && typeof j.progress === 'number' && <Meter percent={j.progress} text={`${j.progress}%`} />}{open === j.id && <><JobLog id={j.id} />{Object.keys(j.result ?? {}).length > 0 && <details><summary>Result</summary><Data value={j.result} /></details>}</>}</div>)}{jobs.data?.length === 0 && <Empty>No jobs.</Empty>}</Panel>
}

function Restore({ name, onDone }: { name: string; onDone: () => void }) {
  const [typed, setTyped] = useState(''), act = useAction()
  return <div className="approval"><Field name="Type: RESTORE BACKUP" hint="Replaces the current database. A safety copy of it is made first. Media files are not changed."><input value={typed} onChange={e => setTyped(e.target.value)} /></Field><button className="danger-button" disabled={act.busy || typed !== 'RESTORE BACKUP'} onClick={async () => { if (await act.run(() => api.post(`/api/system/backups/${name}/restore`, { confirmation: typed }), r => `Restored. The previous database was kept as ${r.safety_backup}.`)) onDone() }}>Restore this backup</button><Feedback act={act} /></div>
}
function Backups() {
  const list = useGet<Row[]>('/api/system/backups'), [restore, setRestore] = useState(''), act = useAction()
  return <Panel title="Database backups" intro="Backups hold projects, settings and encrypted keys. Copy the storage folder yourself to keep media, and the config folder to keep the encryption key." actions={<button className="primary-button" disabled={act.busy} onClick={async () => { await act.run(() => api.post('/api/system/backups'), 'Backup created and verified.'); list.reload() }}>Back up now</button>}><Feedback act={act} error={list.error} />
    {list.data?.map(b => <div className="stage" key={b.name}><div className="source-row"><div><b>{b.name}</b><small>{when(b.created_at)}, {bytes(b.size_bytes)}</small></div><div className="stage-actions"><button className="secondary-button" onClick={() => act.run(async () => { const r = await api.get(`/api/system/backups/${b.name}/verify`); if (!r.valid) throw new Error(r.problem); return r }, r => `${b.name} is healthy (schema ${r.schema_version}).`)}>Verify</button><a href={`/api/system/backups/${b.name}/download`} download>Download</a><button className="secondary-button" onClick={() => setRestore(restore === b.name ? '' : b.name)}>Restore</button><button className="danger-button" onClick={async () => { if (confirm(`Delete ${b.name}?`)) { await act.run(() => api.del(`/api/system/backups/${b.name}`)); list.reload() } }}>Delete</button></div></div>{restore === b.name && <Restore name={b.name} onDone={list.reload} />}</div>)}{list.data?.length === 0 && <Empty>No backups yet.</Empty>}</Panel>
}

function Automation() {
  const saved = useGet<Row>('/api/settings/automation'), [s, setS] = useState<Row | null>(null), act = useAction()
  useEffect(() => setS(saved.data), [saved.data])
  if (!s) return <Panel><Empty>{saved.error || 'Loading…'}</Empty></Panel>
  const n = (k: string, name: string, hint?: string) => <Field name={name} hint={hint}><input type="number" value={s[k]} onChange={e => setS({ ...s, [k]: Number(e.target.value) })} /></Field>
  return <Panel title="Automation" intro="Runs only while the app is open. Nothing here publishes a video."><Check checked={s.auto_backup} onChange={v => setS({ ...s, auto_backup: v })}>Back up the database automatically</Check><Check checked={s.analytics_sync} onChange={v => setS({ ...s, analytics_sync: v })}>Fetch YouTube Analytics automatically (needs a connected channel)</Check>
    <div className="form">{n('backup_every_hours', 'Hours between backups')}{n('backups_to_keep', 'Automatic backups to keep')}{n('analytics_every_hours', 'Hours between analytics fetches')}{n('render_cache_gb', 'Render cache size in GB', 'Speeds up repeated renders. 0 keeps nothing.')}</div><Empty>Automatic starting of planned videos is set under Content plan.</Empty><button className="primary-button" disabled={act.busy} onClick={() => act.run(() => api.put('/api/settings/automation', s), 'Automation saved.')}>Save</button><Feedback act={act} /></Panel>
}

function Health() {
  const r = useGet<Row>('/api/system/resources', () => 2000).data
  return <Panel title="Resources">{r ? <><Meter percent={r.cpu_percent} text={`CPU ${num(r.cpu_percent, 0)}% of ${r.cpu_count} threads`} /><Meter percent={r.memory.percent} text={`Memory ${r.memory.used_gb} of ${r.memory.total_gb} GB. This app uses ${r.app_memory_mb} MB.`} /><Meter percent={r.disk.percent} text={`Disk ${r.disk.free_gb} GB free of ${r.disk.total_gb} GB`} />{r.gpu ? <><Meter percent={r.gpu.percent} text={`${r.gpu.name} ${r.gpu.percent}% busy, ${r.gpu.temperature_c} °C`} /><Meter percent={r.gpu.memory_used_mb / r.gpu.memory_total_mb * 100} text={`Video memory ${num(r.gpu.memory_used_mb / 1024)} of ${num(r.gpu.memory_total_mb / 1024)} GB`} /></> : <Empty>No NVIDIA graphics card was detected.</Empty>}</> : <Empty>Loading…</Empty>}</Panel>
}
function Audit() {
  const rows = useGet<Row[]>('/api/system/audit')
  return <Panel title="Audit log" intro="Sensitive and data-changing actions.">{rows.data?.length ? <div className="table-scroll"><table className="data-table"><thead><tr><th>Time</th><th>Who</th><th>Action</th><th>Target</th><th>Detail</th></tr></thead><tbody>{rows.data.map(a => <tr key={a.id}><td>{when(a.at)}</td><td>{a.actor}</td><td>{a.action}</td><td>{a.target}</td><td>{a.detail}</td></tr>)}</tbody></table></div> : <Empty>{rows.error || 'Nothing recorded yet.'}</Empty>}</Panel>
}

export default function SystemWorkspace() {
  const [tab, setTab] = useState('Jobs')
  return <Page icon={<Server size={23} />} title="Jobs and system" intro="Background work, backups, automation and health."><Tabs tabs={['Jobs', 'Backups', 'Automation', 'Resources', 'Audit log']} value={tab} onChange={setTab} />{tab === 'Jobs' ? <Jobs /> : tab === 'Backups' ? <Backups /> : tab === 'Automation' ? <Automation /> : tab === 'Resources' ? <Health /> : <Audit />}</Page>
}
