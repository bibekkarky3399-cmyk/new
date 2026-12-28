import { useEffect, useState } from 'react'
import { Share2 } from 'lucide-react'
import type { Go } from '../App'
import { api } from '../api'
import { AgentAction, Check, Empty, Feedback, Field, Link, Page, Panel, PhraseApproval, Pill, ProjectPicker, Tabs, isoDay, num, useAction, useGet, useProject, when } from '../ui'
import type { Row } from '../ui'

const S = '/api/studio'
const span = (s: number) => s >= 3600 ? `${num(s / 3600)} hours` : s >= 120 ? `${num(s / 60)} minutes` : `${num(s)} seconds`
const FIELDS = ['title', 'caption', 'scene_ids', 'format', 'fit', 'burn_subtitles', 'cover_at']
const draftOf = (v: Row): Row => ({ ...Object.fromEntries(FIELDS.map(k => [k, v[k]])), hashtags: v.hashtags.join(' ') })

function Edit({ v, spec, scenes, reload }: { v: Row; spec: Row; scenes: Row[]; reload: () => void }) {
  const [f, setF] = useState<Row>(() => draftOf(v)), [dirty, setDirty] = useState(false), act = useAction()
  useEffect(() => { if (!dirty) setF(draftOf(v)) }, [v])
  const set = (k: string, x: any) => { setF(o => ({ ...o, [k]: x })); setDirty(true) }
  const seconds = scenes.filter(s => f.scene_ids.includes(s.id)).reduce((n, s) => n + s.duration, 0)
  return <><div className="field"><span>Scenes: {num(seconds)} seconds of at most {span(spec.max_seconds)}</span>{scenes.map((s, i) => <Check key={s.id} checked={f.scene_ids.includes(s.id)} onChange={on => set('scene_ids', on ? [...f.scene_ids, s.id] : f.scene_ids.filter((x: string) => x !== s.id))}>{i + 1}. {s.title || 'Untitled'} ({num(s.duration)} s)</Check>)}</div>
    <div className="form"><Field name={`Title (${f.title.length} of 100)`} wide><input maxLength={100} value={f.title} onChange={e => set('title', e.target.value)} /></Field><Field name="Post text" hint="Credits the footage licences require are added for you" wide><textarea rows={4} value={f.caption} onChange={e => set('caption', e.target.value)} /></Field>
      <Field name={`Hashtags (at most ${spec.hashtags})`}><input value={f.hashtags} onChange={e => set('hashtags', e.target.value)} /></Field>
      <Field name="Shape"><select value={f.format} onChange={e => set('format', e.target.value)}><option value="vertical">Vertical 9:16</option><option value="landscape">Landscape 16:9</option></select></Field>
      <Field name="Media of another shape"><select value={f.fit} onChange={e => set('fit', e.target.value)}><option value="blur">Blurred edges</option><option value="fill">Crop to fill</option><option value="fit">Black bars</option></select></Field>
      <Field name="Cover picture at (seconds)"><input type="number" min={0} step={0.5} value={f.cover_at} onChange={e => set('cover_at', Number(e.target.value))} /></Field></div>
    <Check checked={f.burn_subtitles} onChange={x => set('burn_subtitles', x)}>Draw subtitles into the picture</Check>
    <div className="stage-actions"><button className="secondary-button" disabled={act.busy || !dirty} onClick={async () => { if (await act.run(() => api.patch(`${S}/versions/${v.id}`, { ...f, hashtags: f.hashtags.split(/[\s,]+/).filter(Boolean) }), 'Saved.')) { setDirty(false); reload() } }}>{dirty ? 'Save changes' : 'Saved'}</button>
      {dirty && <button className="text-button" onClick={() => { setF(draftOf(v)); setDirty(false) }}>Discard</button>}</div>
    {!dirty && <AgentAction agent="scriptwriter" onDone={reload} input={() => ({ task: 'platform', platform: v.platform, project_id: v.project_id })}>Choose scenes and write the text with AI</AgentAction>}<Feedback act={act} /></>
}

function Posted({ v, reload }: { v: Row; reload: () => void }) {
  const [views, setViews] = useState(v.views ?? ''), [m, setM] = useState({ amount: '', currency: 'USD', period: isoDay().slice(0, 7) }), act = useAction()
  return <><div className="form"><Field name="Views shown on the platform" hint={v.views_at ? `Entered ${when(v.views_at)}` : 'Copy the number from the platform'}><input type="number" min={0} value={views} onChange={e => setViews(e.target.value)} /></Field><button className="secondary-button" disabled={act.busy || views === ''} onClick={async () => { if (await act.run(() => api.put(`${S}/versions/${v.id}/views`, { views: Number(views) }), 'Views saved.')) reload() }}>Save views</button></div>
    <div className="form"><Field name="Money it earned"><input type="number" min={0} step="any" value={m.amount} onChange={e => setM({ ...m, amount: e.target.value })} /></Field><Field name="Currency"><input maxLength={3} value={m.currency} onChange={e => setM({ ...m, currency: e.target.value.toUpperCase() })} /></Field><Field name="Period"><input value={m.period} onChange={e => setM({ ...m, period: e.target.value })} /></Field><button className="secondary-button" disabled={act.busy || m.amount === ''} onClick={async () => { if (await act.run(() => api.post('/api/publishing/revenue', { ...m, amount: Number(m.amount), platform: v.platform, source: v.posting === 'app' ? 'youtube_ads' : 'platform_payout', video_id: v.post_url.slice(0, 128), evidence: 'manual' }), 'Added to revenue.')) setM({ ...m, amount: '' }) }}>Add earnings</button></div><Feedback act={act} /></>
}

function Version({ v, spec, scenes, go, reload }: { v: Row; spec: Row; scenes: Row[] | null; go: Go; reload: () => void }) {
  const act = useAction(), [url, setUrl] = useState(''), [privacy, setPrivacy] = useState('private'), base = `${S}/versions/${v.id}`
  const send = async (work: () => Promise<any>, ok?: string) => { const r = await act.run(work, ok); reload(); return r }
  const live = ['queued', 'rendering'].includes(v.state)
  return <Panel title={v.platform_name} intro={`${v.project_title}. ${num(v.seconds)} seconds, ${v.format}`} actions={<><Pill status={v.state} text={v.state === 'needs_review' ? 'Watch and approve' : v.state === 'outdated' ? 'Changed, render again' : undefined} />
    {!live && v.state !== 'posted' && !v.locked && <button className={['draft', 'outdated', 'failed', 'cancelled'].includes(v.state) ? 'primary-button' : 'secondary-button'} disabled={act.busy || v.problems.length > 0} onClick={() => send(() => api.post(`${base}/render`))}>{v.state === 'draft' ? 'Render' : 'Render again'}</button>}
    {live && <button className="secondary-button" onClick={() => send(() => api.post(`/api/production/renders/${v.render_id}/cancel`))}>Cancel</button>}
    {!live && !v.locked && <button className="danger-button" onClick={() => confirm('Delete this version? Rendered files are kept.') && send(() => api.del(base))}>Delete</button>}</>}>
    <Feedback act={act} error={v.render_error} />
    {v.problems.map((p: string) => <Empty key={p}>{p}</Empty>)}
    {live && <div className="progress-track" role="progressbar" aria-label="Render" aria-valuenow={v.progress}><div style={{ width: `${v.progress}%` }} /></div>}
    {v.download_url && <details open={v.state === 'needs_review'}><summary>Watch</summary><video className="preview" controls preload="metadata" src={`${v.download_url}?inline=true`} /></details>}
    {v.state === 'needs_review' && <><p className="limitation" style={{ whiteSpace: 'pre-wrap' }}>{v.full_caption}</p><PhraseApproval phrase={v.phrase} button="Approve video and text" busy={act.busy} onApprove={(phrase, by) => send(() => api.post(`${base}/approve`, { phrase, approved_by: by }), 'Approved.')} /></>}
    {v.state === 'approved' && v.posting === 'app' && (v.upload_id ? <div className="stage-actions"><Pill status={v.upload_status} /><button className="primary-button" onClick={() => go('Publishing')}>Approve the upload under Publishing</button></div>
      : <div className="form"><Field name="Visibility on YouTube"><select value={privacy} onChange={e => setPrivacy(e.target.value)}><option value="private">Private</option><option value="unlisted">Unlisted</option><option value="public">Public</option></select></Field><button className="primary-button" disabled={act.busy} onClick={() => send(() => api.post(`${base}/youtube-upload`, { privacy_status: privacy }), 'Prepared. Approve it under Publishing to send it.')}>Prepare the YouTube upload</button></div>)}
    {v.state === 'approved' && v.posting === 'manual' && <><Empty>This app cannot post to {v.platform_name}. Download the kit, post it yourself, then enter the link here.</Empty><div className="form"><a className="primary-button link-button" href={`${base}/kit`} download>Download the posting kit</a><Field name="Link of the finished post"><input value={url} placeholder={`https://${spec.hosts[0]}/`} onChange={e => setUrl(e.target.value)} /></Field><button className="secondary-button" disabled={act.busy || !url.trim()} onClick={() => send(() => api.post(`${base}/posted`, { url }), 'Recorded as posted.')}>I posted it</button></div></>}
    {v.state === 'posted' && <><p className="limitation">Posted {when(v.posted_at)}. <Link href={v.post_url}>Open the post</Link></p><Posted v={v} reload={reload} /></>}
    {!live && !v.locked && scenes && <details open={v.state === 'draft'}><summary>Edit</summary><Edit v={v} spec={spec} scenes={scenes} reload={reload} /></details>}
  </Panel>
}

function Versions({ specs, go }: { specs: Row[]; go: Go }) {
  const { id, setId, projects, project, error } = useProject(), list = useGet<Row[]>(`${S}/versions${id ? `?project_id=${id}` : ''}`, l => l.some(v => ['queued', 'rendering'].includes(v.state)) && 1500)
  const [pick, setPick] = useState<string[]>([]), act = useAction(), scenes: Row[] = project?.timeline.scenes ?? []
  return <><Panel title="Make versions" intro="Each platform gets its own scenes, shape, length and text from one project. The text and scenes start as a suggestion you can edit."><div className="form"><ProjectPicker value={id} onChange={setId} projects={projects} /></div>
    <div className="stage-actions">{specs.map(s => <Check key={s.id} checked={pick.includes(s.id)} onChange={on => setPick(on ? [...pick, s.id] : pick.filter(x => x !== s.id))}>{s.name}</Check>)}</div>
    {project && !scenes.length && <Empty>This project has no timeline yet. Build it under Scripts or Production first.</Empty>}
    <button className="primary-button" disabled={act.busy || !id || !scenes.length || !pick.length} onClick={async () => { if (await act.run(() => api.post(`${S}/versions`, { project_id: id, platforms: pick }), r => `${r.length} ready to edit.`)) { setPick([]); list.reload() } }}>Create</button><Feedback act={act} error={error || list.error} /></Panel>
    {list.data?.map(v => { const spec = specs.find(s => s.id === v.platform); return spec && <Version key={v.id} v={v} spec={spec} scenes={projects.find(p => p.id === v.project_id)?.timeline.scenes ?? null} go={go} reload={list.reload} /> })}
    {list.data?.length === 0 && <Empty>{id ? 'This project has no platform versions yet.' : 'No platform versions yet.'}</Empty>}</>
}

function Results() {
  const rows = useGet<Row[]>(`${S}/results`)
  return <Panel title="Results by platform" intro="Views and money you entered. Nothing is estimated, and currencies are not converted.">{rows.data?.length ? <div className="table-scroll"><table className="data-table"><thead><tr><th>Platform</th><th>Posted</th><th>In progress</th><th>Views entered</th><th>Revenue</th></tr></thead><tbody>{rows.data.map(r => <tr key={r.platform}><td>{r.name}</td><td>{r.posted}</td><td>{r.in_progress}</td><td>{num(r.views)}</td><td>{Object.entries(r.revenue).map(([c, a]) => `${c} ${num(a, 2)}`).join(', ') || 'None recorded'}</td></tr>)}</tbody></table></div> : <Empty>{rows.error || 'Nothing posted or recorded yet.'}</Empty>}</Panel>
}

function Rule({ s, reload }: { s: Row; reload: () => void }) {
  const pickLimits = (x: Row): Row => ({ max_seconds: x.max_seconds, caption_chars: x.caption_chars, hashtags: x.hashtags })
  const [f, setF] = useState<Row>(pickLimits(s)), act = useAction()
  useEffect(() => setF(pickLimits(s)), [s])
  const url = `${S}/platforms/${s.id}/limits`
  return <Panel title={s.name} intro={s.pays} actions={<Pill status={s.posting === 'app' ? 'enabled' : 'pending'} text={s.posting === 'app' ? 'Uploads from this app' : 'You post by hand'} />}><Empty>{s.note} {s.edited ? 'You changed these limits.' : `${s.official ? 'From official help pages' : 'From secondary sources, not confirmed'}, checked ${s.checked}.`} <Link href={s.link}>Source</Link></Empty>
    <div className="form">{[['max_seconds', 'Longest video in seconds'], ['caption_chars', 'Characters of text'], ['hashtags', 'Hashtags']].map(([k, n]) => <Field key={k} name={n}><input type="number" min={0} value={f[k]} onChange={e => setF({ ...f, [k]: Number(e.target.value) })} /></Field>)}</div>
    <div className="stage-actions"><button className="secondary-button" disabled={act.busy} onClick={async () => { if (await act.run(() => api.put(url, f), 'Saved.')) reload() }}>Save limits</button>{s.edited && <button className="text-button" onClick={async () => { if (await act.run(() => api.del(url), 'Back to the built-in limits.')) reload() }}>Use the built-in limits</button>}</div><Feedback act={act} /></Panel>
}

export default function PlatformsWorkspace({ go }: { go: Go }) {
  const specs = useGet<Row[]>(`${S}/platforms`), [tab, setTab] = useState('Versions')
  return <Page icon={<Share2 size={23} />} title="Platforms" intro="Turn one project into videos for YouTube, Shorts, TikTok, Reels and X, and record what they earn."><Tabs tabs={['Versions', 'Results', 'Platform rules']} value={tab} onChange={setTab} />
    {!specs.data ? <Empty>{specs.error || 'Loading…'}</Empty> : tab === 'Versions' ? <Versions specs={specs.data} go={go} /> : tab === 'Results' ? <Results /> : <><Empty>Platforms change these rules often, and each one decides who gets paid. Check the source before you rely on it.</Empty>{specs.data.map(s => <Rule key={s.id} s={s} reload={specs.reload} />)}</>}
  </Page>
}
