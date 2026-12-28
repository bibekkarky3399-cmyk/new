import { useCallback, useEffect, useRef, useState } from 'react'
import { FileText } from 'lucide-react'
import type { Go } from '../App'
import { api } from '../api'
import { AgentAction, Data, Empty, Feedback, Field, Page, Panel, ProjectPicker, label, num, useAction, useGet, useProject, when } from '../ui'
import type { Row } from '../ui'

const blank = () => ({ title: '', narration: '', visual: '', source_ids: [] as number[] })

export default function ScriptsWorkspace({ go }: { go: Go }) {
  const { id, setId, projects, project, reload, error } = useProject()
  const versions = useGet<Row[]>(id ? `/api/content/projects/${id}/scripts` : null)
  const reports = useGet<Row[]>('/api/intelligence/research/reports'), defaults = useGet<Row>('/api/settings/workflow')
  const [open, setOpen] = useState<number | null>(null)
  const version = useGet<Row>(open ? `/api/content/scripts/${open}` : null)
  const [scenes, setScenes] = useState<Row[]>([]), [dirty, setDirty] = useState(false)
  const [brief, setBrief] = useState({ angle: '', hook: '', report: '', minutes: 5, tone: '', language: '', instructions: '' }), [rewrite, setRewrite] = useState(''), [title, setTitle] = useState('')
  const act = useAction()
  const set = (k: string, v: any) => setBrief(b => ({ ...b, [k]: v }))
  useEffect(() => { if (defaults.data) setBrief(b => ({ ...b, tone: defaults.data!.tone, language: defaults.data!.language })) }, [defaults.data])
  useEffect(() => { setOpen(null); setScenes([]); setDirty(false) }, [id])
  useEffect(() => { if (versions.data?.length) setOpen(o => versions.data!.some(v => v.id === o) ? o : versions.data![0].id) }, [versions.data])
  const editing = useRef(false)
  editing.current = dirty
  useEffect(() => { if (version.data) { setScenes(version.data.scenes); setDirty(false); set('report', String(version.data.report_id ?? '')) } }, [version.data])
  // A draft that finishes while you are editing is saved, but it must not replace what you are typing.
  const latest = useCallback(async () => {
    const v = await versions.reload()
    if (editing.current) act.setNotice('A new version was saved. Save or discard your edits, then choose it in the version list.')
    else if (v?.length) setOpen(v[0].id)
  }, [versions.reload])
  const relinked = !!version.data && !!brief.report && brief.report !== String(version.data.report_id ?? '')
  const edit = (i: number, k: string, v: any) => { setScenes(s => s.map((x, n) => n === i ? { ...x, [k]: v } : x)); setDirty(true) }
  const move = (i: number, d: number) => { setScenes(s => { const c = [...s]; [c[i], c[i + d]] = [c[i + d], c[i]]; return c }); setDirty(true) }
  const m = version.data?.metrics, current = versions.data?.[0]?.id === open
  const canPick = () => !dirty || confirm('Discard unsaved changes?')

  return <Page icon={<FileText size={23} />} title="Scripts" intro="Draft with AI, edit scene by scene, and keep every version.">
    <Panel>
      <div className="form"><ProjectPicker value={id} projects={projects} onChange={v => canPick() && setId(v)} />
        <Field name="Or start a new project"><input value={title} onChange={e => setTitle(e.target.value)} placeholder="Title" /></Field>
        <button className="secondary-button" disabled={act.busy || !title.trim()} onClick={async () => { const p = await act.run(() => api.post('/api/production/projects', { title })); if (p) { await reload(); setId(p.id); setTitle('') } }}>Create project</button></div>
      <Feedback act={act} error={error} />
    </Panel>
    {project && <>
      <Panel title="Write with AI" intro="Facts and numbers must come from the linked research. A new draft is saved as a new version.">
        <div className="form">
          <Field name="Research"><select value={brief.report} onChange={e => set('report', e.target.value)}><option value="">None (no factual sourcing)</option>{reports.data?.map(r => <option key={r.id} value={r.id}>#{r.id} {r.topic}</option>)}</select></Field>
          <Field name="Length in minutes"><input type="number" min={0.3} max={60} step={0.5} value={brief.minutes} onChange={e => set('minutes', Number(e.target.value))} /></Field>
          <Field name="Language"><input value={brief.language} onChange={e => set('language', e.target.value)} /></Field><Field name="Tone"><input value={brief.tone} onChange={e => set('tone', e.target.value)} /></Field>
          <Field name="Angle"><input value={brief.angle} onChange={e => set('angle', e.target.value)} /></Field><Field name="Opening hook"><input value={brief.hook} onChange={e => set('hook', e.target.value)} /></Field>
          <Field name="Extra instructions" wide><textarea value={brief.instructions} onChange={e => set('instructions', e.target.value)} /></Field>
        </div>
        <AgentAction agent="scriptwriter" primary disabled={dirty} onDone={latest} input={() => ({ task: 'draft', project_id: id, title: project.title, angle: brief.angle, hook: brief.hook, report_id: brief.report ? Number(brief.report) : null, target_minutes: brief.minutes, language: brief.language, tone: brief.tone, instructions: brief.instructions })}>Draft script</AgentAction>
      </Panel>
      <Panel title="Script" intro={m && `${m.scenes} scenes, ${m.words} words, about ${num(m.estimated_seconds / 60)} minutes when spoken`} actions={<>
        {!!versions.data?.length && <select aria-label="Version" value={open ?? ''} onChange={e => canPick() && setOpen(Number(e.target.value))}>{versions.data.map(v => <option key={v.id} value={v.id}>Version {v.version}: {label(v.source)}, {when(v.created_at)}</option>)}</select>}
        {!current && open && <button className="secondary-button" onClick={async () => { if (await act.run(() => api.post(`/api/content/scripts/${open}/restore`), 'Restored as a new version.')) latest() }}>Restore this version</button>}
        <button className="primary-button" disabled={act.busy || !scenes.length || (!dirty && !relinked && !!open)} onClick={async () => { const v = await act.run(() => api.post(`/api/content/projects/${id}/scripts`, { scenes, note: 'Edited by hand', report_id: brief.report ? Number(brief.report) : null }), r => `Saved as version ${r.version}.`); if (v) { editing.current = false; setDirty(false); latest() } }}>{dirty || relinked ? 'Save new version' : 'Saved'}</button></>}>
        {version.data?.note && <Empty>{version.data.note}</Empty>}
        {m?.flags.map((f: string) => <Empty key={f}>{f}</Empty>)}
        {scenes.map((s, i) => <div className="scene-edit" key={i}>
          <header><b>Scene {i + 1}</b><div className="stage-actions">
            <button className="secondary-button" disabled={!i} aria-label={`Move scene ${i + 1} up`} onClick={() => move(i, -1)}>Up</button><button className="secondary-button" disabled={i === scenes.length - 1} aria-label={`Move scene ${i + 1} down`} onClick={() => move(i, 1)}>Down</button>
            <button className="danger-button" onClick={() => { setScenes(scenes.filter((_, n) => n !== i)); setDirty(true) }}>Remove</button></div></header>
          <div className="form"><Field name="Title"><input value={s.title} onChange={e => edit(i, 'title', e.target.value)} /></Field><Field name="Picture"><input value={s.visual} onChange={e => edit(i, 'visual', e.target.value)} /></Field><Field name="Narration" wide><textarea rows={4} value={s.narration} onChange={e => edit(i, 'narration', e.target.value)} /></Field></div>
          {current && !dirty && <details><summary>Rewrite this scene with AI</summary><div className="form"><Field name="What should change?" wide><input value={rewrite} onChange={e => setRewrite(e.target.value)} /></Field></div><AgentAction agent="scriptwriter" onDone={latest} input={() => ({ task: 'regenerate_scene', project_id: id, scene_index: i, instructions: rewrite, tone: brief.tone, language: brief.language })}>Rewrite scene {i + 1}</AgentAction></details>}
        </div>)}
        {!scenes.length && <Empty>No script yet. Draft one above or write scenes by hand.</Empty>}
        <button className="secondary-button" onClick={() => { setScenes([...scenes, blank()]); setDirty(true) }}>Add scene</button>
      </Panel>
      {current && !dirty && <Panel title="Hook and retention review" intro="A model's editorial judgement. Real retention is only known after publishing.">
        {version.data?.analysis && Object.keys(version.data.analysis).length > 0 && <Data value={version.data.analysis} />}
        <AgentAction agent="scriptwriter" onDone={() => version.reload()} input={() => ({ task: 'analyze', project_id: id })}>Review this script</AgentAction>
      </Panel>}
      {current && !dirty && <Panel title="Next" intro="Check the facts first. Building a timeline replaces the project's current scenes, and each scene then needs your approval.">
        <div className="stage-actions"><button className="secondary-button" onClick={() => go('Fact-check')}>Fact-check</button><button className="secondary-button" disabled={act.busy} onClick={async () => { if (confirm('Replace the scenes in this project\'s timeline?') && await act.run(() => api.post(`/api/content/scripts/${open}/timeline`))) go('Production') }}>Build timeline</button></div>
      </Panel>}
    </>}
  </Page>
}
