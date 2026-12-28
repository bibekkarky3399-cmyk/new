import { useEffect, useState } from 'react'
import { Clapperboard } from 'lucide-react'
import type { Go } from '../App'
import { api } from '../api'
import { AgentAction, Check, Empty, Feedback, Field, Page, Panel, Pill, ProjectPicker, label, num, useAction, useGet, useProject, when } from '../ui'
import type { Row } from '../ui'

function Timeline({ project, assets, reload }: { project: Row; assets: Row[]; reload: () => void }) {
  const [t, setT] = useState<Row>(project.timeline), [base, setBase] = useState(JSON.stringify(project.timeline)), [dirty, setDirty] = useState(false), [srt, setSrt] = useState('')
  const act = useAction()
  const load = () => { setT(project.timeline); setBase(JSON.stringify(project.timeline)); setDirty(false) }
  // Reloading the page data must never throw away edits that are not saved yet.
  useEffect(() => { if (!dirty) load() }, [project])
  const newer = dirty && JSON.stringify(project.timeline) !== base
  const set = (k: string, v: any) => { setT(x => ({ ...x, [k]: v })); setDirty(true) }
  const scene = (i: number, k: string, v: any) => set('scenes', t.scenes.map((s: Row, n: number) => n === i ? { ...s, [k]: v, ...(k === 'approved' ? {} : { approved: false }) } : s))
  const move = (i: number, d: number) => { const c = [...t.scenes]; [c[i], c[i + d]] = [c[i + d], c[i]]; set('scenes', c) }
  const audio = assets.filter(a => a.media_type === 'audio')
  const picker = (name: string, key: string, flag: string) => <div><Field name={name}><select value={t[key]} onChange={e => { set(key, e.target.value); set(flag, false) }}><option value="">None</option>{audio.map(a => <option key={a.id} value={a.path}>{a.name}{a.approved ? '' : ' (rights not approved)'}</option>)}</select></Field>
    {t[key] && <><Check checked={t[flag]} onChange={v => set(flag, v)}>I listened to it and approve it</Check>{audio.filter(a => a.path === t[key]).map(a => <audio key={a.id} controls preload="none" src={a.file_url} />)}</>}</div>
  const missing = [!t.script_approved && 'approve the script', !t.scenes.length && 'add scenes', t.scenes.some((s: Row) => !s.approved) && 'approve every scene', t.scenes.some((s: Row) => !assets.find(a => a.id === s.asset_id)?.approved) && 'use media with approved rights in every scene', t.narration_path && !t.narration_approved && 'approve the narration', t.music_path && !t.music_approved && 'approve the music'].filter(Boolean)
  return <Panel title={`Timeline: ${project.title}`} intro={`${project.format === 'vertical' ? '1080×1920 vertical' : '1920×1080 landscape'}, ${num(t.scenes.reduce((n: number, s: Row) => n + s.duration, 0))} seconds`} actions={<button className="primary-button" disabled={!dirty || act.busy} onClick={async () => { if (await act.run(() => api.put(`/api/production/projects/${project.id}/timeline`, t), 'Timeline saved.')) { setBase(JSON.stringify(t)); setDirty(false); reload() } }}>{dirty ? 'Save timeline' : 'Saved'}</button>}>
    <Feedback act={act} />
    {newer && <div className="activity-note"><span>This timeline was changed elsewhere, for example by the AI plan. Saving replaces that change. <button className="text-button" onClick={load}>Discard my edits and load it</button></span></div>}
    {t.scenes.map((s: Row, i: number) => { const a = assets.find(x => x.id === s.asset_id); return <div className="scene-edit" key={s.id || i}><header><b>{i + 1}. {s.title || 'Untitled'}</b><div className="stage-actions"><button className="secondary-button" disabled={!i} onClick={() => move(i, -1)} aria-label={`Move scene ${i + 1} up`}>Up</button><button className="secondary-button" disabled={i === t.scenes.length - 1} onClick={() => move(i, 1)} aria-label={`Move scene ${i + 1} down`}>Down</button><button className="danger-button" onClick={() => set('scenes', t.scenes.filter((_: Row, n: number) => n !== i))}>Remove</button></div></header>
      <div className="form"><Field name="Title"><input value={s.title} onChange={e => scene(i, 'title', e.target.value)} /></Field><Field name="Media"><select value={s.asset_id ?? ''} onChange={e => scene(i, 'asset_id', e.target.value ? Number(e.target.value) : null)}><option value="">Choose media</option>{assets.filter(x => x.media_type !== 'audio').map(x => <option key={x.id} value={x.id}>{x.name}{x.approved ? '' : ' (rights not approved)'}</option>)}</select></Field><Field name="Seconds"><input type="number" min={0.5} max={600} step={0.1} value={s.duration} onChange={e => scene(i, 'duration', Number(e.target.value))} /></Field><Field name="Transition"><select value={s.transition} onChange={e => scene(i, 'transition', e.target.value)}><option value="cut">Cut</option><option value="fade">Fade</option></select></Field><Field name="Narration and subtitles" wide><textarea value={s.narration} onChange={e => scene(i, 'narration', e.target.value)} /></Field></div>
      {a && <details><summary>Preview media</summary>{a.media_type === 'image' ? <img className="preview" style={{ maxWidth: 420, width: '100%' }} src={a.file_url} alt={a.name} loading="lazy" /> : <video className="preview" style={{ maxWidth: 420 }} controls preload="none" src={a.file_url} />}</details>}
      <Check checked={s.approved} onChange={v => scene(i, 'approved', v)}>Scene approved</Check></div> })}
    <button className="secondary-button" onClick={() => set('scenes', [...t.scenes, { id: `scene-${Date.now()}`, title: '', asset_id: null, duration: 10, narration: '', transition: 'cut', approved: false }])}>Add scene</button>
    <div className="form">{picker('Narration track', 'narration_path', 'narration_approved')}{picker('Music', 'music_path', 'music_approved')}
      <Field name="Music volume"><input type="range" min={0} max={1} step={0.05} value={t.music_volume} onChange={e => set('music_volume', Number(e.target.value))} /></Field><Field name="Media of another shape" hint="How wide clips fill a vertical video, and the reverse"><select value={t.fit} onChange={e => set('fit', e.target.value)}><option value="fit">Black bars</option><option value="blur">Blurred edges</option><option value="fill">Crop to fill</option></select></Field><Field name="Frames per second"><input type="number" min={12} max={60} value={t.fps} onChange={e => set('fps', Number(e.target.value))} /></Field><Field name="Quality (CRF)" hint="Lower is sharper and larger"><input type="number" min={14} max={35} value={t.crf} onChange={e => set('crf', Number(e.target.value))} /></Field></div>
    <Check checked={t.subtitles_enabled} onChange={v => set('subtitles_enabled', v)}>Include subtitles</Check><Check checked={t.burn_subtitles} disabled={!t.subtitles_enabled} onChange={v => set('burn_subtitles', v)}>Draw subtitles into the picture</Check>
    <Check checked={t.script_approved} onChange={v => set('script_approved', v)}>Script reviewed and approved</Check>
    <div className="stage-actions"><button className="primary-button" disabled={act.busy || dirty || missing.length > 0} onClick={async () => { if (await act.run(() => api.post(`/api/production/projects/${project.id}/render`), r => `Render #${r.id} queued.`)) reload() }}>Render video</button>
      <button className="secondary-button" disabled={act.busy || dirty} onClick={async () => { const r = await act.run(() => api.post(`/api/production/projects/${project.id}/subtitles/preview`)); if (r) setSrt(r.srt) }}>Preview subtitles</button>{dirty ? <Empty>Save before rendering.</Empty> : missing.length > 0 && <Empty>Before rendering: {missing.join('; ')}.</Empty>}</div>
    {srt && <><p className="limitation">Timing is estimated from text length.</p><pre className="log">{srt}</pre></>}
  </Panel>
}

function Tools({ project, assets, caps, renders, reload }: { project: Row | null; assets: Row[]; caps: Row; renders: Row[]; reload: () => void }) {
  const usable = caps.tts.filter((v: Row) => v.available)
  const [text, setText] = useState(''), [provider, setProvider] = useState(usable[0]?.id ?? ''), [voice, setVoice] = useState('')
  const [headline, setHeadline] = useState(''), [from, setFrom] = useState(''), [style, setStyle] = useState('bold_left'), [at, setAt] = useState(1), [made, setMade] = useState<Row | null>(null)
  const tts = useAction(), thumb = useAction()
  return <div className="two">
    <Panel title="Voice generation"><div className="form"><Field name="Voice service"><select value={provider} onChange={e => setProvider(e.target.value)}>{caps.tts.map((v: Row) => <option key={v.id} value={v.id} disabled={!v.available}>{v.name}{v.available ? '' : ' (not installed)'}</option>)}</select></Field><Field name="Voice name" hint="Leave empty for the default"><input value={voice} onChange={e => setVoice(e.target.value)} /></Field><Field name="Text" wide><textarea rows={5} value={text} onChange={e => setText(e.target.value)} /></Field></div>
      <p className="limitation">{caps.tts.find((v: Row) => v.id === provider)?.note}</p>
      <div className="stage-actions"><button className="secondary-button" disabled={tts.busy || !text.trim() || !provider} onClick={async () => { if (await tts.run(() => api.post('/api/production/tts/synthesize', { text, provider, voice }), r => `Created ${num(r.duration)} seconds of audio. Approve its rights in Footage, then choose it as narration.`)) reload() }}>{tts.busy ? 'Generating…' : 'Generate voice'}</button>{project && <button className="text-button" onClick={() => setText(project.timeline.scenes.map((s: Row) => s.narration).filter(Boolean).join('\n\n'))}>Use timeline narration</button>}</div><Feedback act={tts} /></Panel>
    <Panel title="Thumbnail"><div className="form"><Field name="Headline"><input maxLength={80} value={headline} onChange={e => setHeadline(e.target.value)} /></Field><Field name="Background"><select value={from} onChange={e => setFrom(e.target.value)}><option value="">Choose</option>{renders.filter(r => r.status === 'completed').map(r => <option key={`r${r.id}`} value={`render_id:${r.id}`}>Render #{r.id}</option>)}{assets.filter(a => a.media_type !== 'audio').map(a => <option key={a.id} value={`asset_id:${a.id}`}>{a.name}</option>)}</select></Field><Field name="Layout"><select value={style} onChange={e => setStyle(e.target.value)}><option value="bold_left">Bold left</option><option value="bottom_bar">Bottom bar</option><option value="split">Split</option></select></Field><Field name="Video frame at (seconds)"><input type="number" min={0} step={0.5} value={at} onChange={e => setAt(Number(e.target.value))} /></Field></div>
      <button className="secondary-button" disabled={thumb.busy || !headline.trim() || !from} onClick={async () => { const [k, v] = from.split(':'); const r = await thumb.run(() => api.post('/api/production/thumbnails', { headline, style, at_seconds: at, [k]: Number(v) }), 'Thumbnail saved to the media library.'); if (r) { setMade(r); reload() } }}>Create thumbnail</button><Feedback act={thumb} />{made && <img src={made.file_url} alt={made.name} style={{ width: '100%', borderRadius: 8 }} />}
      {project && <AgentAction agent="scriptwriter" show input={() => ({ task: 'thumbnails', project_id: project.id })}>Suggest three concepts</AgentAction>}</Panel>
  </div>
}

function Render({ r, onChange }: { r: Row; onChange: () => void }) {
  const act = useAction(), [open, setOpen] = useState(false)
  const v = r.validation, live = ['queued', 'rendering'].includes(r.status)
  return <div className="stage"><div className="source-row"><div><b>Render #{r.id}</b><small>Started {when(r.created_at)}{r.completed_at && `, ended ${when(r.completed_at)}`}{v?.passed && `. Checked: ${v.width}×${v.height}, ${num(v.duration_seconds)}s`}</small>{r.error && <small className="error-text">{r.error}</small>}</div><div className="stage-actions"><Pill status={r.status} />
    {r.status === 'completed' && <><button className="secondary-button" onClick={() => setOpen(!open)}>{open ? 'Close' : 'Watch'}</button><a href={r.download_url} download>Download</a></>}
    {live && <button className="secondary-button" onClick={async () => { await act.run(() => api.post(`/api/production/renders/${r.id}/cancel`)); onChange() }}>Cancel</button>}{['failed', 'cancelled'].includes(r.status) && <button className="secondary-button" onClick={async () => { await act.run(() => api.post(`/api/production/renders/${r.id}/retry`)); onChange() }}>Retry</button>}</div></div>
    {live && <div className="progress-track" role="progressbar" aria-valuenow={r.progress} aria-label={`Render ${r.id}`}><div style={{ width: `${r.progress}%` }} /></div>}{open && <video className="preview" controls src={`${r.download_url}?inline=true`} />}<Feedback act={act} /></div>
}

export default function ProductionWorkspace({ go }: { go: Go }) {
  const { id, setId, projects, project, reload, error } = useProject()
  const assets = useGet<Row[]>('/api/production/assets'), caps = useGet<Row>('/api/production/capabilities')
  const renders = useGet<Row[]>('/api/production/renders', l => l.some(r => ['queued', 'rendering'].includes(r.status)) && 1500)
  const [title, setTitle] = useState(''), [format, setFormat] = useState('landscape')
  const act = useAction()
  const all = () => { reload(); assets.reload(); renders.reload() }
  const mine = (renders.data ?? []).filter(r => !id || r.project_id === id)
  return <Page icon={<Clapperboard size={23} />} title="Production" intro="Build the timeline, generate voice and thumbnails, and render the video.">
    {caps.data && !caps.data.ffmpeg && <Feedback error="FFmpeg was not found. Rendering stays unavailable until it is installed and on PATH." />}
    <Panel title="Project" actions={project && <button className="danger-button" onClick={async () => { if (confirm(`Delete “${project.title}”? Exported videos stay on disk.`) && await act.run(() => api.del(`/api/production/projects/${id}`))) { setId(null); reload() } }}>Delete project</button>}>
      <div className="form"><ProjectPicker value={id} projects={projects} onChange={setId} /><Field name="New project title"><input value={title} onChange={e => setTitle(e.target.value)} /></Field><Field name="Shape"><select value={format} onChange={e => setFormat(e.target.value)}><option value="landscape">Landscape 1920×1080</option><option value="vertical">Vertical 1080×1920 (Shorts)</option></select></Field>
        <button className="secondary-button" disabled={act.busy || !title.trim()} onClick={async () => { const p = await act.run(() => api.post('/api/production/projects', { title, format, duration_type: format === 'vertical' ? 'shorts' : 'long_form' })); if (p) { await reload(); setId(p.id); setTitle('') } }}>Create</button></div>
      <div className="stage-actions"><button className="text-button" disabled={act.busy} onClick={async () => { const r = await act.run(() => api.post('/api/production/samples/install'), 'Two sample projects with synthetic media were added.'); if (r) { all(); setId(r.projects[0]?.id ?? null) } }}>Add the two sample projects</button><button className="text-button" onClick={() => go('Scripts')}>Open scripts</button>{project && <button className="text-button" onClick={() => go('Platforms')}>Make platform versions</button>}</div><Feedback act={act} error={error || assets.error} />
    </Panel>
    {project && assets.data && <Timeline key={project.id} project={project} assets={assets.data} reload={all} />}
    {project && <Panel title="Plan with AI" intro="Assigns approved footage, durations and transitions to the latest script. This replaces the timeline."><AgentAction agent="production_planner" show onDone={all} input={() => ({ project_id: id })}>Plan production</AgentAction></Panel>}
    {caps.data && assets.data && <Tools project={project} assets={assets.data} caps={caps.data} renders={renders.data ?? []} reload={all} />}
    <Panel title={project ? 'Renders of this project' : 'All renders'} intro={caps.data?.encoder && `Encoder: ${label(caps.data.encoder)}`}>{mine.length ? mine.map(r => <Render key={r.id} r={r} onChange={renders.reload} />) : <Empty>No renders yet.</Empty>}</Panel>
  </Page>
}
