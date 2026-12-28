import { useEffect, useState } from 'react'
import { CalendarDays } from 'lucide-react'
import type { Go } from '../App'
import { api } from '../api'
import { AgentAction, Check, Empty, Feedback, Field, Page, Panel, Pill, isoDay, label, lines, useAction, useGet } from '../ui'
import type { Row } from '../ui'
import { ConfigFields } from './WorkflowWorkspace'

function AddTopics({ onAdded }: { onAdded: () => void }) {
  const profile = useGet<Row>('/api/intelligence/niche'), defaults = useGet<Row>('/api/settings/workflow'), caps = useGet<Row>('/api/production/capabilities'), archives = useGet<Row[]>('/api/content/footage/providers')
  const [area, setArea] = useState<string | null>(null), [topics, setTopics] = useState(''), [first, setFirst] = useState(isoDay(-3)), [gap, setGap] = useState(3), [config, setConfig] = useState<Row | null>(null), act = useAction()
  useEffect(() => { if (defaults.data) setConfig(defaults.data) }, [defaults.data])
  const subject = area ?? profile.data?.name ?? '', list = lines(topics)
  const append = (titles: string[]) => setTopics(t => [...lines(t), ...titles.filter(x => !lines(t).includes(x))].join('\n'))
  const newest = () => act.run(async () => {
    const batches = await api.get<Row[]>('/api/intelligence/ideas/batches')
    if (!batches.length) throw new Error('There are no saved ideas yet. Generate some first.')
    append((await api.get(`/api/intelligence/ideas/batches/${batches[0].id}`)).ideas.map((x: Row) => x.title))
  })
  return <Panel title="Add topics" intro="One topic per line. A topic that is already planned or produced is skipped.">
    <div className="form"><Field name="Subject area of the channel" wide><input value={subject} onChange={e => setArea(e.target.value)} /></Field><Field name="Topics" wide><textarea rows={6} value={topics} onChange={e => setTopics(e.target.value)} /></Field>
      <Field name="Publish the first on"><input type="date" value={first} onChange={e => setFirst(e.target.value)} /></Field><Field name="Days between videos"><input type="number" min={0} max={90} value={gap} onChange={e => setGap(Number(e.target.value))} /></Field></div>
    <div className="stage-actions"><button className="text-button" disabled={act.busy} onClick={newest}>Insert the latest saved ideas</button></div>
    <AgentAction agent="idea_strategist" disabled={subject.trim().length < 2} input={() => ({ niche: subject, count: 10 })} onDone={newest}>Suggest ten topics with AI</AgentAction>
    {config && <details><summary>Options for these videos</summary><ConfigFields c={config} set={(k, v) => setConfig({ ...config, [k]: v })} voices={caps.data?.tts ?? []} archives={archives.data ?? []} /></details>}
    <button className="primary-button" disabled={act.busy || !list.length || !first || !config || subject.trim().length < 2} onClick={async () => { const r = await act.run(() => api.post('/api/studio/plan', { topics: list, niche: subject, first_date: first, every_days: gap, config }), x => `${x.added} added.${x.skipped.length ? ` Skipped, because they are already planned or produced: ${x.skipped.join('; ')}.` : ''}`); if (r) { setTopics(''); onAdded() } }}>Add {list.length || ''} to the plan</button><Feedback act={act} error={defaults.error} />
  </Panel>
}

function AutoStart({ state, onSaved }: { state: Row; onSaved: () => void }) {
  const saved = useGet<Row>('/api/settings/automation'), [s, setS] = useState<Row | null>(null), act = useAction()
  useEffect(() => setS(saved.data), [saved.data])
  if (!s) return <Panel><Empty>{saved.error || 'Loading…'}</Empty></Panel>
  const n = (k: string, name: string, min: number, max: number) => <Field name={name}><input type="number" min={min} max={max} value={s[k]} onChange={e => setS({ ...s, [k]: Number(e.target.value) })} /></Field>
  return <Panel title="Automatic starting" intro="Checked every ten minutes while the app is open. It uses your AI limits. Every video still waits for you to approve rights, quality, release and upload.">
    <Check checked={s.auto_start_plan} onChange={v => setS({ ...s, auto_start_plan: v })}>Start planned videos automatically</Check>
    <div className="form">{n('start_days_before', 'Days before the publish date', 0, 60)}{n('max_open_workflows', 'Planned videos open at once', 1, 20)}{n('max_starts_per_week', 'Automatic starts per week', 1, 50)}</div>
    <Empty>YouTube does not pay for mass-produced or repetitive videos and can remove a channel from its Partner Program for them. Raise these numbers only as fast as you can review each video.</Empty>
    <div className="stage-actions"><button className="primary-button" disabled={act.busy} onClick={async () => { if (await act.run(() => api.put('/api/settings/automation', s), 'Saved.')) onSaved() }}>Save</button><small className="muted">{state.waiting_because || `${state.due} due. The next check starts one.`}</small></div><Feedback act={act} />
  </Panel>
}

function Entry({ e, go, reload }: { e: Row; go: Go; reload: () => void }) {
  const act = useAction(), url = `/api/studio/plan/${e.id}`
  return <div className="stage"><div className="source-row"><div><b>{e.topic}</b><small>{e.state === 'planned' ? e.niche : `${e.stages_done} of ${e.stages} stages done${e.started_by === 'automation' ? ', started automatically' : ''}`}</small></div>
    <div className="stage-actions">{e.state === 'planned' ? <input type="date" aria-label={`Publish date of ${e.topic}`} className="inline-date" value={e.publish_on} onChange={async x => { if (x.target.value) { await act.run(() => api.patch(url, { publish_on: x.target.value })); reload() } }} /> : <small>{e.publish_on}</small>}<Pill status={e.state} text={e.state === 'awaiting_approval' ? 'Waiting for you' : label(e.state)} />
      {e.state === 'planned' ? <button className="secondary-button" disabled={act.busy} onClick={async () => { await act.run(() => api.post(`${url}/start`)); reload() }}>Start now</button> : e.state !== 'workflow_deleted' && <button className="secondary-button" onClick={() => { sessionStorage.setItem('ytai.workflow', String(e.workflow_id)); go('Workflows') }}>Open</button>}
      <button className="danger-button" onClick={async () => { if (confirm(`Remove “${e.topic}” from the plan?${e.workflow_id ? ' Its workflow is kept.' : ''}`)) { await act.run(() => api.del(url)); reload() } }}>Remove</button></div></div><Feedback act={act} /></div>
}

export default function PlanWorkspace({ go }: { go: Go }) {
  const plan = useGet<Row>('/api/studio/plan', () => 5000)
  return <Page icon={<CalendarDays size={23} />} title="Content plan" intro="Queue many videos at once and decide when work on each one starts.">
    <Panel title="Planned videos">{plan.data?.entries.length ? plan.data.entries.map((e: Row) => <Entry key={e.id} e={e} go={go} reload={plan.reload} />) : <Empty>{plan.error || 'The plan is empty. Add topics below.'}</Empty>}</Panel>
    <AddTopics onAdded={plan.reload} />
    {plan.data && <AutoStart state={plan.data.automation} onSaved={plan.reload} />}
  </Page>
}
