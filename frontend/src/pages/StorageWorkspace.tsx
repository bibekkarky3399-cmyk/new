import { useState } from 'react'
import { HardDrive } from 'lucide-react'
import { api } from '../api'
import { Empty, Feedback, Field, Meter, Page, Panel, SettingsForm, Stat, Tabs, bytes, label, money, num, useAction, useGet, when } from '../ui'
import type { Row } from '../ui'

const S = '/api/control/storage'
function Files() {
  const s = useGet<Row>(S), act = useAction(), d = s.data
  const clean = async (what: string, ask: string) => { if (confirm(ask)) { await act.run(() => api.post(`${S}/clean?what=${what}`), r => r.moved_to_trash ? `${bytes(r.moved_to_trash)} moved to the trash.` : `${bytes(r.freed)} freed.`); s.reload() } }
  return <><Panel title="Disk use">{d ? <><Meter percent={(1 - d.disk.free / d.disk.total) * 100} text={`${bytes(d.disk.free)} free of ${bytes(d.disk.total)}`} />{Object.entries<Row>(d.folders).map(([k, v]) => <div className="source-row" key={k}><b>{label(k)}</b><small>{num(v.files, 0)} files, {bytes(v.bytes)}</small></div>)}</> : <Empty>{s.error || 'Loading…'}</Empty>}
    <div className="stage-actions"><button className="secondary-button" disabled={act.busy} onClick={() => clean('cache', 'Delete the render cache? Only the next render takes longer.')}>Clear the render cache</button><button className="secondary-button" disabled={act.busy} onClick={() => clean('drafts', 'Delete all draft previews? Final videos stay. Drafts can be made again.')}>Delete drafts</button><button className="secondary-button" disabled={act.busy} onClick={() => clean('unused', 'Move files that no record refers to into the trash? You can restore them.')}>Move unused files to the trash</button></div><Feedback act={act} /></Panel>
    <SettingsForm group="storage" title="Automatic cleaning" fields={[['draft_days', 'Delete drafts after (days)', 'number', '0 keeps them'], ['trash_days', 'Empty the trash after (days)', 'number', '0 never empties it by itself'], ['warn_free_gb', 'Warn below (GB free)', 'number']]} /></>
}
function Trash() {
  const t = useGet<Row[]>('/api/control/trash'), act = useAction(), [open, setOpen] = useState<number | null>(null), [typed, setTyped] = useState('')
  return <Panel title="Trash" intro="Deleted items stay here until you restore or erase them."><Feedback act={act} error={t.error} />{t.data?.length ? t.data.map(x => <div className="stage" key={x.id}><div className="source-row"><div><b>{x.title}</b><small>{label(x.kind)}, {x.records} records, {x.files} files, {bytes(x.bytes)}. Deleted {when(x.deleted_at)}</small></div><div className="stage-actions"><button className="secondary-button" disabled={act.busy} onClick={async () => { await act.run(() => api.post(`/api/control/trash/${x.id}/restore`), 'Restored.'); t.reload() }}>Restore</button><button className="danger-button" onClick={() => { setOpen(open === x.id ? null : x.id); setTyped('') }}>Erase</button></div></div>{open === x.id && <div className="approval"><Field name="Type: ERASE" hint="This cannot be undone."><input value={typed} onChange={e => setTyped(e.target.value)} /></Field><button className="danger-button" disabled={typed !== 'ERASE'} onClick={async () => { await act.run(() => api.del(`/api/control/trash/${x.id}?confirm=ERASE`), 'Erased.'); setOpen(null); t.reload() }}>Erase for good</button></div>}</div>) : <Empty>The trash is empty.</Empty>}</Panel>
}
function Costs() {
  const { data: c, error } = useGet<Row>('/api/control/costs')
  if (!c) return <Panel><Empty>{error || 'Loading…'}</Empty></Panel>
  return <><div className="stats-grid"><Stat name="Spent today" value={money(c.today.cost_usd)} note={`Limit $${c.limits.day}`} /><Stat name="Spent this month" value={money(c.month.cost_usd)} note={`Limit $${c.limits.month}`} />{c.services_this_month.map((s: Row) => <Stat key={s.kind} name={`${label(s.kind)} this month`} value={s.kind === 'render' ? `${s.minutes} min` : money(s.cost_usd)} note={`${s.count} times`} />)}</div>
    <Panel title="Cost per project" intro={c.note}>{c.projects.length ? <div className="table-scroll"><table className="data-table"><thead><tr><th>Project</th><th>AI text</th><th>Pictures</th><th>Voice</th><th>Total</th><th>Per finished video</th><th>Render time</th></tr></thead><tbody>{c.projects.map((p: Row) => <tr key={p.project_id}><td>{p.title}{p.unknown_prices > 0 && ` (${p.unknown_prices} calls without a known price)`}</td><td>{money(p.ai)}</td><td>{money(p.image)}</td><td>{money(p.voice)}</td><td>{money(p.total)}</td><td>{p.videos ? money(p.total / p.videos) : '–'}</td><td>{p.render_minutes} min</td></tr>)}</tbody></table></div> : <Empty>Nothing has been spent on a project yet.</Empty>}</Panel></>
}
export default function StorageWorkspace() {
  const [tab, setTab] = useState('Files')
  return <Page icon={<HardDrive size={23} />} title="Storage and costs" intro="What uses your disk and your money."><Tabs tabs={['Files', 'Trash', 'Costs']} value={tab} onChange={setTab} />{tab === 'Files' ? <Files /> : tab === 'Trash' ? <Trash /> : <Costs />}</Page>
}
