import { useEffect, useState } from 'react'
import { Activity } from 'lucide-react'
import type { Go } from '../App'
import { api } from '../api'
import { Check, Empty, Feedback, Field, JobLog, Page, Panel, PhraseApproval, Pill, label, lines, num, useAction, useGet, when } from '../ui'
import type { Row } from '../ui'
import { UploadApproval } from './ComplianceWorkspace'

const GATES: Record<string, [string, string]> = {
  rights_verification: ['APPROVE RIGHTS CLEARANCE', 'Approve rights'],
  quality_control: ['APPROVE QUALITY CONTROL', 'Approve quality'],
  human_approval: ['APPROVE WORKFLOW RELEASE', 'Approve release'],
}
const PAGE: Record<string, string> = { research: 'Research', script_generation: 'Scripts', fact_checking: 'Fact-check', footage_research: 'Footage', rights_verification: 'Footage', production_planning: 'Production', voice_generation: 'Production', video_rendering: 'Production', youtube_publishing: 'Publishing', analytics: 'Analytics', learning: 'Analytics', channel_setup: 'AI providers' }
const FINISHED = ['completed', 'approved', 'skipped']
const isLive = (w: Row) => ['queued', 'running', 'pausing'].includes(w.run_state)

export function ConfigFields({ c, set, voices, archives }: { c: Row; set: (k: string, v: any) => void; voices: Row[]; archives: Row[] }) {
  return <div className="form">
    <Field name="Working mode" hint={c.review_mode === 'guided' ? 'Stops for you to pick the idea and approve the script and voice.' : 'Only stops where a person must decide: rights, quality, release and upload.'}><select value={c.review_mode} onChange={e => set('review_mode', e.target.value)}><option value="guided">Guided</option><option value="autopilot">Fewer stops</option></select></Field>
    <Field name="Shape"><select value={c.format} onChange={e => set('format', e.target.value)}><option value="landscape">Landscape</option><option value="vertical">Vertical (Shorts)</option><option value="square">Square</option></select></Field>
    <Field name="Length in minutes"><input type="number" min={0.3} max={60} step={0.1} value={c.target_minutes} onChange={e => set('target_minutes', Number(e.target.value))} /></Field>
    <Field name="Language"><input value={c.language} onChange={e => set('language', e.target.value)} /></Field>
    <Field name="Tone"><input value={c.tone} onChange={e => set('tone', e.target.value)} /></Field>
    <Field name="Narration voice"><select value={c.tts_provider} onChange={e => set('tts_provider', e.target.value)}>{voices.map(v => <option key={v.id} value={v.id} disabled={!v.available}>{v.name}{v.available ? '' : ' (not installed)'}</option>)}</select></Field>
    <Field name="Voice name" hint="Leave empty for the default"><input value={c.tts_voice} onChange={e => set('tts_voice', e.target.value)} /></Field>
    <div className="field"><span>Footage archives</span>{archives.map(p => <Check key={p.id} disabled={!p.available} checked={c.footage_providers.includes(p.id)} onChange={v => set('footage_providers', v ? [...c.footage_providers, p.id] : c.footage_providers.filter((x: string) => x !== p.id))}>{p.name}</Check>)}</div>
    <div className="field"><span>Also prepare versions for</span>{[['youtube_shorts', 'YouTube Shorts'], ['tiktok', 'TikTok'], ['instagram', 'Instagram Reels'], ['facebook', 'Facebook Reels'], ['x', 'X']].map(([k, n]) => <Check key={k} checked={(c.platforms ?? []).includes(k)} onChange={v => set('platforms', v ? [...(c.platforms ?? []), k] : c.platforms.filter((x: string) => x !== k))}>{n}</Check>)}<small>Each one is one more model call and render. You review them under Platforms.</small></div>
    <div className="field"><span>Missing footage</span><Check checked={c.allow_title_cards} onChange={v => set('allow_title_cards', v)}>Use a drawn title card when a scene has no cleared footage</Check></div>
  </div>
}
const RunFields = ({ c, set }: { c: Row; set: (k: string, v: any) => void }) => <div className="form">
  <Field name="Your own source links, one per line" wide><textarea defaultValue={(c.source_urls ?? []).join('\n')} onChange={e => set('source_urls', lines(e.target.value))} /></Field>
  <Field name="Visibility on YouTube"><select value={c.privacy_status} onChange={e => set('privacy_status', e.target.value)}><option value="private">Private</option><option value="unlisted">Unlisted</option><option value="public">Public (needs a stricter approval)</option></select></Field>
</div>

function Decision({ w, stage, act, update }: { w: Row; stage: Row; act: ReturnType<typeof useAction>; update: (p: Promise<Row>, ok?: string) => void }) {
  const c = w.context, base = `/api/orchestrator/workflows/${w.id}`
  const upload = useGet<Row[]>(stage.id === 'youtube_publishing' ? '/api/publishing/uploads' : null), item = upload.data?.find(u => String(u.id) === String(stage.artifact_ref))
  // An approval can be withdrawn by the server, for example when it expires. Show the request as it is now.
  useEffect(() => { if (upload.data && !act.busy) upload.reload() }, [stage.status, stage.notes, act.busy])
  const footage = useGet<Row[]>(stage.id === 'rights_verification' && c.project_id ? `/api/content/footage?project_id=${c.project_id}` : null)
  const seo = useGet<Row[]>(stage.id === 'human_approval' && c.project_id ? `/api/content/projects/${c.project_id}/seo` : null)
  const showVideo = ['quality_control', 'human_approval'].includes(stage.id) && c.render_id
  const pack = seo.data?.find(p => p.id === c.seo_id) ?? seo.data?.[0]
  return <>
    {stage.id === 'idea_selection' && <div className="cards">{c.ideas?.map((x: Row) => <div className="card" key={x.rank}><b>{x.title}</b><span>{x.angle}</span><small>{x.rationale}</small><small>Risk: {x.risks}</small><span>Editorial score {num(x.total_score)}</span><button className="secondary-button" disabled={act.busy} onClick={() => update(api.post(`${base}/decide`, { stage_id: stage.id, action: 'approve', idea_rank: x.rank }), 'Idea chosen.')}>Make this video</button></div>)}</div>}
    {stage.id === 'voice_generation' && stage.artifact_ref && <audio controls src={`/api/production/assets/${stage.artifact_ref}/file`} />}
    {stage.id === 'rights_verification' && footage.data?.filter(f => f.selected).map(f => <div className="source-row" key={f.id}><div><b>Scene {f.scene_index + 1}: {f.title}</b><small>{f.license || 'No licence stated'}. {f.rights_note}</small></div><Pill status={f.rights_decision} /></div>)}
    {showVideo && <video className="preview" controls preload="metadata" src={`/api/production/renders/${c.render_id}/download?inline=true`} />}
    {stage.id === 'human_approval' && pack && <div className="finding-row"><b>{pack.title}</b><p style={{ whiteSpace: 'pre-wrap' }}>{pack.description}</p><small>{pack.tags.join(', ')}</small></div>}
    {stage.id === 'human_approval' && c.thumbnail_ids?.length > 0 && <Thumbs w={w} act={act} update={update} />}
    {GATES[stage.id] && <PhraseApproval phrase={GATES[stage.id][0]} button={GATES[stage.id][1]} busy={act.busy} onApprove={(phrase, by) => update(api.patch(`${base}/stages/${stage.id}`, { status: 'approved', approval_phrase: phrase, approved_by: by }), 'Approved. The workflow continues.')} />}
    {['visuals', 'compliance', 'approval'].includes(stage.kind) && stage.step?.message && <Empty>{stage.step.message}</Empty>}
    {(['script_generation', 'voice_generation'].includes(stage.id) || ['visuals', 'compliance', 'approval'].includes(stage.kind)) && <div className="stage-actions"><button className="primary-button" disabled={act.busy} onClick={() => update(api.post(`${base}/decide`, { stage_id: stage.id, action: 'approve' }), 'Approved. The workflow continues.')}>Approve and continue</button></div>}
    {item && item.approval_status !== 'approved' && <UploadApproval x={item} button="Approve and upload" busy={act.busy} onChange={upload.reload} onApprove={body => update(api.post(`/api/publishing/uploads/${item.id}/approve`, body).then(() => api.post(`${base}/start`)), 'Approved. The upload has been queued.')} />}
    {item && item.approval_status === 'approved' && <button className="primary-button" disabled={act.busy} onClick={() => update(api.post(`${base}/start`), 'Continuing.')}>Continue</button>}
  </>
}
function Thumbs({ w, act, update }: { w: Row; act: ReturnType<typeof useAction>; update: (p: Promise<Row>, ok?: string) => void }) {
  return <div className="cards">{w.context.thumbnail_ids.map((t: number, i: number) => <div key={t} className={`card ${w.context.thumbnail_id === t ? 'selected' : ''}`}><img src={`/api/production/assets/${t}/file`} alt={`Thumbnail option ${i + 1}`} />{w.context.thumbnail_id === t ? <span>Chosen</span> : <button className="secondary-button" disabled={act.busy || isLive(w)} onClick={() => update(api.post(`/api/orchestrator/workflows/${w.id}/thumbnail/${t}`), 'Thumbnail chosen.')}>Use this one</button>}</div>)}</div>
}

function Detail({ id, go, voices, archives, onChange, onDeleted }: { id: number; go: Go; voices: Row[]; archives: Row[]; onChange: () => void; onDeleted: () => void }) {
  const { data: w, error, reload, setData } = useGet<Row>(`/api/orchestrator/workflows/${id}`, x => isLive(x) && 1500)
  const jobs = useGet<Row[]>('/api/system/jobs', () => !!w && isLive(w) && 4000)
  const [config, setConfig] = useState<Row | null>(null)
  const act = useAction()
  useEffect(() => { if (!w || !isLive(w)) jobs.reload() }, [w?.run_state])
  if (!w) return <Panel>{error ? <Feedback error={error} /> : <Empty>Loading…</Empty>}</Panel>
  const update = async (p: Promise<Row>, ok?: string) => { const r = await act.run(() => p, ok); if (r?.stages) setData(r); else reload(); onChange(); return r }
  const live = isLive(w), next = w.stages.find((s: Row) => !FINISHED.includes(s.status)), waiting = w.stages.some((s: Row) => s.status === 'awaiting_approval')
  const job = jobs.data?.find(j => j.job_type === 'workflow_run' && j.ref_id === id), base = `/api/orchestrator/workflows/${id}`
  const published = w.stages.some((s: Row) => s.id === 'youtube_publishing' && FINISHED.includes(s.status))
  const open = (page: string) => { if (w.context.project_id) sessionStorage.setItem('ytai.project', String(w.context.project_id)); go(page) }
  return <>
    <Panel title={`#${w.id} ${w.title}`} intro={`${w.completed_stages} of ${w.total_stages} stages done`} actions={<><Pill status={w.status === 'completed' ? 'completed' : w.run_state} />
      {w.status !== 'completed' && !live && !waiting && <button className="primary-button" disabled={act.busy} onClick={() => update(api.post(`${base}/start`), 'Queued.')}>{w.run_state === 'idle' && !w.completed_stages ? 'Start' : ['failed', 'blocked'].includes(w.run_state) ? 'Try again' : 'Resume'}</button>}
      {live && w.run_state !== 'pausing' && <button className="secondary-button" disabled={act.busy} onClick={() => update(api.post(`${base}/pause`), 'It will pause after the current stage.')}>Pause</button>}
      {live && <button className="secondary-button" disabled={act.busy} onClick={() => update(api.post(`${base}/cancel`), 'Cancelling the current stage.')}>Cancel</button>}
      {!live && <button className="danger-button" onClick={async () => { if (confirm('Move this workflow record to the trash? Its project, media and videos are kept.') && await act.run(() => api.del(base))) onDeleted() }}>Delete</button>}</>}>
      <div className="progress-track" role="progressbar" aria-label="Stages done" aria-valuenow={w.progress_percent} aria-valuemin={0} aria-valuemax={100}><div style={{ width: `${w.progress_percent}%` }} /></div>
      <Feedback act={act} error={error} />
      {w.stages.map((s: Row, i: number) => <div className="stage" key={s.id}>
        <div className="source-row"><div><b><span className="stage-num">{String(i + 1).padStart(2, '0')}</span>{s.name}</b>{s.notes && <small style={{ marginLeft: 34 }}>{s.notes}</small>}{s.started_at && <small style={{ marginLeft: 34 }}>Started {when(s.started_at)}{s.completed_at && `, ended ${when(s.completed_at)}`}{s.approved_by && `. Approved by ${s.approved_by}`}</small>}</div>
          <div className="stage-actions"><Pill status={s.status} />{PAGE[s.id] && s.status !== 'not_started' && <button className="text-button" onClick={() => open(PAGE[s.id])}>Open</button>}
            {!live && s.status !== 'not_started' && (!published || ['analytics', 'learning'].includes(s.id)) && <button className="text-button" disabled={act.busy} onClick={() => confirm(`Redo “${s.name}”? This also clears every stage after it.`) && update(api.post(`${base}/decide`, { stage_id: s.id, action: 'redo' }), 'Redoing from this stage.')}>Redo</button>}</div></div>
        {s.status === 'awaiting_approval' && <div className="stage-body"><Decision w={w} stage={s} act={act} update={update} /></div>}
        {s.id === 'quality_control' && w.context.quality && s.status !== 'not_started' && <details className="stage-body"><summary>Quality checks</summary>{(w.context.quality.checks ?? w.context.quality).map((q: Row) => <div className="source-row" key={q.check}><div><b>{label(q.check)}</b><small>{q.detail}</small></div><Pill status={q.passed ? 'completed' : q.blocking === false ? 'partial' : 'failed'} text={q.passed ? 'Passed' : q.blocking === false ? 'Warning' : 'Failed'} /></div>)}</details>}
      </div>)}
    </Panel>
    {job && <Panel title="Execution log" intro={`Job #${job.id}, attempt ${job.attempts} of ${job.max_attempts}`}><JobLog key={`${job.id}-${job.status}`} id={job.id} /></Panel>}
    <Panel title="Workflow options" intro={live ? 'Pause the workflow to change these.' : 'Changes apply to stages that have not run yet.'}>{config ? <><ConfigFields c={config} set={(k, v) => setConfig({ ...config, [k]: v })} voices={voices} archives={archives} /><RunFields c={config} set={(k, v) => setConfig({ ...config, [k]: v })} /><div className="stage-actions"><button className="primary-button" disabled={act.busy || live} onClick={async () => { if (await update(api.put(`${base}/config`, config), 'Options saved.')) setConfig(null) }}>Save options</button><button className="secondary-button" onClick={() => setConfig(null)}>Discard</button></div></> : <button className="secondary-button" disabled={live} onClick={() => setConfig(w.config)}>Edit options</button>}{next && <Empty>Next stage: {next.name}.</Empty>}</Panel>
  </>
}

export default function WorkflowWorkspace({ go }: { go: Go }) {
  const list = useGet<Row[]>('/api/orchestrator/workflows', l => l.some(isLive) && 3000), caps = useGet<Row>('/api/production/capabilities'), archives = useGet<Row[]>('/api/content/footage/providers'), defaults = useGet<Row>('/api/settings/workflow'), niche = useGet<Row>('/api/intelligence/niche'), ai = useGet<Row>('/api/ai/status')
  const [area, setArea] = useState<string | null>(null), [open, set] = useState<number | null>(() => Number(sessionStorage.getItem('ytai.workflow')) || null), [topic, setTopic] = useState(''), [config, setConfig] = useState<Row | null>(null)
  const act = useAction()
  const setOpen = (v: number | null) => { v ? sessionStorage.setItem('ytai.workflow', String(v)) : sessionStorage.removeItem('ytai.workflow'); set(v) }
  useEffect(() => { if (defaults.data) setConfig({ ...defaults.data, source_urls: [], privacy_status: 'private' }) }, [defaults.data])
  const subject = area ?? niche.data?.name ?? ''
  const voices = caps.data?.tts ?? [], shown = list.data?.find(w => w.id === open)
  return <Page icon={<Activity size={23} />} title="Workflows" intro="From topic to published video in twenty stages, or in your own steps from Automation. A stage counts as done only when its work really happened.">
    {ai.data && !ai.data.configured && <div className="activity-note"><span>{ai.data.message} <button className="text-button" onClick={() => go('AI providers')}>Set up a model</button></span></div>}
    <Panel title="New workflow">
      <div className="form"><Field name="Topic" wide><input value={topic} onChange={e => setTopic(e.target.value)} placeholder="What should the video be about?" /></Field><Field name="Subject area of the channel" hint="Filled in from the channel profile in Settings" wide><input value={subject} onChange={e => setArea(e.target.value)} placeholder="For example: industrial history" /></Field></div>
      {config && <details><summary>Options</summary><ConfigFields c={config} set={(k, v) => setConfig({ ...config, [k]: v })} voices={voices} archives={archives.data ?? []} /><RunFields c={config} set={(k, v) => setConfig({ ...config, [k]: v })} /></details>}
      <button className="primary-button" disabled={act.busy || topic.trim().length < 3 || !config || subject.trim().length < 2} onClick={async () => { const w = await act.run(() => api.post('/api/orchestrator/workflows', { title: topic, niche: subject, config: { ...config, topic } }), 'Workflow created. Press Start when you are ready.'); if (w) { setTopic(''); setOpen(w.id); list.reload() } }}>Create workflow</button><Feedback act={act} error={list.error} />
    </Panel>
    <Panel title="All workflows">{list.data?.length ? list.data.map(w => <div className="source-row" key={w.id}><div><b>#{w.id} {w.title}</b><small>{w.completed_stages} of {w.total_stages} stages · {when(w.created_at)}</small></div><div className="stage-actions"><Pill status={w.status === 'completed' ? 'completed' : w.run_state} /><button className="secondary-button" onClick={() => setOpen(open === w.id ? null : w.id)}>{open === w.id ? 'Close' : 'Open'}</button></div></div>) : <Empty>No workflows yet.</Empty>}</Panel>
    {shown && <Detail key={shown.id} id={shown.id} go={go} voices={voices} archives={archives.data ?? []} onChange={list.reload} onDeleted={() => { setOpen(null); list.reload() }} />}
  </Page>
}
