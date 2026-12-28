import { useState } from 'react'
import { Film } from 'lucide-react'
import { api } from '../api'
import { AgentAction, Check, Empty, Feedback, Field, Link, Page, Panel, Pill, ProjectPicker, Tabs, label, num, useAction, useGet, useProject } from '../ui'
import type { Row } from '../ui'

export const RIGHTS = [['public_domain', 'Public domain'], ['licensed', 'Licensed'], ['permission_granted', 'Permission granted']]

function Candidate({ c, onChange }: { c: Row; onChange: () => void }) {
  const [by, setBy] = useState(''), [basis, setBasis] = useState('')
  const act = useAction()
  return <div className={`card ${c.selected ? 'selected' : ''}`}>
    {/^https:/.test(c.thumbnail_url) && <img src={c.thumbnail_url} alt="" loading="lazy" referrerPolicy="no-referrer" />}
    <b>{c.title}</b><span>{c.provider_name} · {label(c.media_type)}{c.creator && ` · ${c.creator}`}</span>
    <span>{c.license || 'No licence stated'} <Link href={c.license_url}>Terms</Link></span>
    <div className="stage-actions"><Pill status={c.rights_decision} text={{ clear: 'Reusable with credit rules', needs_review: 'Needs your review', blocked: 'Not usable' }[c.rights_decision as string]} />{c.selected && <Pill status="active" text="Selected" />}</div>
    <small>{c.rights_note}</small>
    <div className="stage-actions"><Link href={c.page_url}>Source page</Link>
      {!c.asset_id && c.rights_decision !== 'blocked' && <button className="secondary-button" disabled={act.busy} onClick={async () => { await act.run(() => api.post(`/api/content/footage/${c.id}/download`), 'Downloaded to the media library.'); onChange() }}>{act.busy ? 'Downloading…' : 'Download'}</button>}
      <button className="danger-button" onClick={async () => { await act.run(() => api.del(`/api/content/footage/${c.id}`)); onChange() }}>Remove</button></div>
    {c.asset_id && c.rights_decision !== 'blocked' && <details><summary>Record my rights decision</summary><div className="form"><Field name="Your name"><input value={by} onChange={e => setBy(e.target.value)} /></Field><Field name="Why you may use it"><input value={basis} onChange={e => setBasis(e.target.value)} /></Field>
      <button className="secondary-button" disabled={act.busy || !by.trim() || basis.trim().length < 10} onClick={async () => { await act.run(() => api.post(`/api/content/footage/${c.id}/clear`, { approved_by: by, basis }), 'Rights decision recorded and asset approved.'); onChange() }}>Approve for use</button></div></details>}
    <Feedback act={act} />
  </div>
}

export function Preview({ a }: { a: Row }) {
  if (!a.file_exists) return <Empty>The file is missing from disk.</Empty>
  return a.media_type === 'image' ? <img src={a.file_url} alt={a.name} loading="lazy" /> : a.media_type === 'audio' ? <audio controls preload="none" src={a.file_url} /> : <video controls preload="metadata" src={a.file_url} />
}

function Asset({ a, onChange }: { a: Row; onChange: () => void }) {
  const [status, setStatus] = useState(RIGHTS.some(r => r[0] === a.rights_status) ? a.rights_status : 'licensed'), [basis, setBasis] = useState(a.rights_basis), [credit, setCredit] = useState(a.attribution)
  const act = useAction()
  return <div className="card"><Preview a={a} /><b>{a.name}</b><span>{label(a.media_type)}{a.duration ? `, ${num(a.duration)}s` : ''} · {label(a.rights_status)}</span><Pill status={a.approved ? 'approved' : 'needs_review'} text={a.approved ? 'Approved' : 'Not approved'} />
    <small>{a.rights_basis || 'No rights basis recorded.'}</small><Link href={a.source_url}>Source</Link>
    <div className="stage-actions">{a.approved && <button className="secondary-button" onClick={async () => { await act.run(() => api.post(`/api/production/assets/${a.id}/revoke`)); onChange() }}>Revoke approval</button>}
      <button className="danger-button" onClick={async () => { if (confirm(`Delete “${a.name}”? Its file is deleted too when the app created it and nothing else uses it.`)) { await act.run(() => api.del(`/api/production/assets/${a.id}`)); onChange() } }}>Delete</button></div>
    {!a.approved && <details><summary>Approve rights</summary><div className="form"><Field name="Rights"><select value={status} onChange={e => setStatus(e.target.value)}>{RIGHTS.map(([v, n]) => <option key={v} value={v}>{n}</option>)}</select></Field><Field name="Licence, record or permission"><input value={basis} onChange={e => setBasis(e.target.value)} /></Field><Field name="Credit line"><input value={credit} onChange={e => setCredit(e.target.value)} /></Field>
      <button className="secondary-button" disabled={act.busy || basis.trim().length < 3} onClick={async () => { await act.run(() => api.post(`/api/production/assets/${a.id}/approve`, { rights_status: status, rights_basis: basis, attribution: credit }), 'Approved.'); onChange() }}>I checked the rights. Approve</button></div></details>}
    <Feedback act={act} /></div>
}

function Library() {
  const assets = useGet<Row[]>('/api/production/assets')
  const act = useAction()
  const [q, setQ] = useState(''), [kind, setKind] = useState(''), [approval, setApproval] = useState('')
  const [reg, setReg] = useState({ name: '', path: '', media_type: 'video', source_url: '' })
  const shown = (assets.data ?? []).filter(a => (!kind || a.media_type === kind) && (!approval || String(a.approved) === approval) && `${a.name} ${a.source_url} ${a.rights_basis}`.toLowerCase().includes(q.toLowerCase()))
  return <><Panel title="Add media" intro="The file's content is checked. New media stays unapproved until you record its rights.">
    <div className="form"><Field name="Upload a video, image or audio file"><input type="file" accept="video/*,image/*,audio/*" disabled={act.busy} onChange={async e => { const f = e.target.files?.[0]; if (!f) return; const body = new FormData(); body.append('file', f); await act.run(() => api.post('/api/production/assets/upload', body), 'Uploaded. Approve its rights below before using it.'); e.target.value = ''; assets.reload() }} /></Field></div>
    <details><summary>Register a file that is already in the storage folder</summary><div className="form"><Field name="Name"><input value={reg.name} onChange={e => setReg({ ...reg, name: e.target.value })} /></Field><Field name="Full path"><input value={reg.path} onChange={e => setReg({ ...reg, path: e.target.value })} /></Field><Field name="Type"><select value={reg.media_type} onChange={e => setReg({ ...reg, media_type: e.target.value })}><option value="video">Video</option><option value="image">Image</option><option value="audio">Audio</option></select></Field><Field name="Source link"><input value={reg.source_url} onChange={e => setReg({ ...reg, source_url: e.target.value })} /></Field>
      <button className="secondary-button" disabled={act.busy || !reg.name.trim() || !reg.path.trim()} onClick={async () => { await act.run(() => api.post('/api/production/assets', reg), 'Registered.'); assets.reload() }}>Register</button></div></details><Feedback act={act} error={assets.error} /></Panel>
    <Panel title={`Media library (${shown.length} of ${assets.data?.length ?? 0})`}>
      <div className="form"><Field name="Search"><input value={q} onChange={e => setQ(e.target.value)} /></Field><Field name="Type"><select value={kind} onChange={e => setKind(e.target.value)}><option value="">All</option><option value="video">Video</option><option value="image">Image</option><option value="audio">Audio</option></select></Field><Field name="Rights"><select value={approval} onChange={e => setApproval(e.target.value)}><option value="">All</option><option value="true">Approved</option><option value="false">Not approved</option></select></Field></div>
      {shown.length ? <div className="cards">{shown.map(a => <Asset key={`${a.id}-${a.approved}`} a={a} onChange={assets.reload} />)}</div> : <Empty>Nothing matches.</Empty>}
    </Panel></>
}

function Discover() {
  const { id, setId, projects } = useProject()
  const providers = useGet<Row[]>('/api/content/footage/providers'), saved = useGet<Row[]>(`/api/content/footage${id ? `?project_id=${id}` : ''}`), defaults = useGet<Row>('/api/settings/workflow')
  const [chosen, setChosen] = useState<string[] | null>(null), [q, setQ] = useState(''), [scene, setScene] = useState(''), [errors, setErrors] = useState<Row[]>([])
  const act = useAction()
  const active = chosen ?? defaults.data?.footage_providers ?? []
  return <><Panel title="Find footage" intro="Searches open archives. Licences come from the archive's own records, and unclear ones always go to you.">
    <div className="form"><ProjectPicker value={id} projects={projects} onChange={setId} /><Field name="For scene" hint="Optional. Downloading selects the item for this scene."><input type="number" min={1} value={scene} disabled={!id} onChange={e => setScene(e.target.value)} /></Field><Field name="Search for"><input value={q} onChange={e => setQ(e.target.value)} /></Field></div>
    <div className="stage-actions">{providers.data?.map(p => <Check key={p.id} disabled={!p.available} checked={p.available && active.includes(p.id)} onChange={v => setChosen(v ? [...active, p.id] : active.filter((x: string) => x !== p.id))}>{p.name}{!p.available && ' (needs PEXELS_API_KEY)'}</Check>)}</div>
    <button className="primary-button" disabled={act.busy || q.trim().length < 2 || !active.length} onClick={async () => { const r = await act.run(() => api.post('/api/content/footage/search', { query: q, providers: active, project_id: id, scene_index: id && scene ? Number(scene) - 1 : null }), r => `${r.items.length} items found.`); if (r) { setErrors(r.errors); saved.reload() } }}>{act.busy ? 'Searching…' : 'Search archives'}</button>
    <Feedback act={act} />{errors.map(e => <Empty key={e.provider}>{e.provider}: {e.error}</Empty>)}
    {id && <><h4>Or let agents do it for the whole script</h4><div className="two"><AgentAction agent="footage_researcher" onDone={() => saved.reload()} input={() => ({ project_id: id, providers: active })}>Find footage for every scene</AgentAction><AgentAction agent="rights_specialist" show onDone={() => saved.reload()} input={() => ({ project_id: id })}>Review rights of selected items</AgentAction></div></>}
  </Panel>
    <Panel title={`Found items (${saved.data?.length ?? 0})`}>{saved.data?.length ? <div className="cards">{saved.data.map(c => <div key={c.id}>{c.scene_index !== null && <small className="muted">Scene {c.scene_index + 1}</small>}<Candidate c={c} onChange={saved.reload} /></div>)}</div> : <Empty>{saved.error || 'Nothing found yet.'}</Empty>}</Panel></>
}

export default function FootageWorkspace() {
  const [tab, setTab] = useState('Media library')
  return <Page icon={<Film size={23} />} title="Footage and rights" intro="Find material, keep its source and licence, and approve what may be used.">
    <Tabs tabs={['Media library', 'Find footage']} value={tab} onChange={setTab} />{tab === 'Find footage' ? <Discover /> : <Library />}
  </Page>
}
