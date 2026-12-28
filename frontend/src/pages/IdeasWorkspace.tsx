import { useCallback, useEffect, useState } from 'react'
import { Lightbulb } from 'lucide-react'
import type { Go } from '../App'
import { api } from '../api'
import { AgentAction, Empty, Feedback, Field, Page, Panel, label, num, useAction, useGet, when } from '../ui'
import type { Row } from '../ui'

export default function IdeasWorkspace({ go }: { go: Go }) {
  const niche = useGet<Row>('/api/intelligence/niche'), reports = useGet<Row[]>('/api/intelligence/research/reports'), batches = useGet<Row[]>('/api/intelligence/ideas/batches')
  const [name, setName] = useState(''), [seed, setSeed] = useState(''), [report, setReport] = useState(''), [count, setCount] = useState(8), [open, setOpen] = useState<number | null>(null)
  const batch = useGet<Row>(open ? `/api/intelligence/ideas/batches/${open}` : null)
  const [competition, setCompetition] = useState<Row | null>(null)
  const act = useAction()
  useEffect(() => { if (niche.data) setName(niche.data.name) }, [niche.data])
  const done = useCallback(async (run: Row) => { batches.reload(); const r = await api.get(`/api/orchestrator/agents/runs/${run.id}`); setOpen(r.output.batch_id); setCompetition(r.output.competition) }, [batches.reload])
  return <Page icon={<Lightbulb size={23} />} title="Ideas" intro="Generate ideas from your niche, research and measured results, then choose one to make.">
    <Panel title="Generate ideas with AI" intro="The ranking is a weighted editorial score. It does not predict views.">
      <div className="form">
        <Field name="Niche"><input value={name} onChange={e => setName(e.target.value)} /></Field><Field name="Topic focus"><input value={seed} onChange={e => setSeed(e.target.value)} placeholder="Optional" /></Field>
        <Field name="Research to use"><select value={report} onChange={e => setReport(e.target.value)}><option value="">None</option>{reports.data?.map(r => <option key={r.id} value={r.id}>#{r.id} {r.topic}</option>)}</select></Field>
        <Field name="Number of ideas"><input type="number" min={3} max={15} value={count} onChange={e => setCount(Number(e.target.value))} /></Field>
      </div>
      <AgentAction agent="idea_strategist" primary disabled={name.trim().length < 2} onDone={done} input={() => ({ niche: name, topic_seed: seed, report_id: report ? Number(report) : null, count })}>Generate ideas</AgentAction>
      <details><summary>Offline title templates</summary><p className="limitation">Combines fixed patterns with your topic. No AI and no measurements are used, so treat the scores as rough sorting only.</p>
        <button className="secondary-button" disabled={act.busy} onClick={async () => { const r = await act.run(() => api.post('/api/intelligence/ideas/generate', { niche: name, topic_seed: seed, count: 50, report_id: report ? Number(report) : null }), 'Template list saved.'); if (r) { batches.reload(); setOpen(r.batch_id); setCompetition(null) } }}>Fill in templates</button></details>
      <Feedback act={act} />
    </Panel>
    {open && batch.data && <Panel title={`Batch #${open}`} intro={batch.data.topic_seed || batch.data.niche} actions={<button className="danger-button" onClick={async () => { if (confirm('Delete this batch?') && await act.run(() => api.del(`/api/intelligence/ideas/batches/${open}`))) { setOpen(null); batches.reload() } }}>Delete</button>}>
      {competition && <Empty>{competition.videos?.length ? `${competition.videos.length} competing videos found, with a median of ${num(competition.median_views, 0)} views.` : `Competition was not measured (${label(competition.status)}).`}</Empty>}
      <div className="table-scroll"><table className="data-table"><thead><tr><th>#</th><th>Idea</th><th>Why, and what could go wrong</th><th>Score</th><th></th></tr></thead><tbody>
        {batch.data.ideas.map((x: Row) => <tr key={x.rank}><td>{x.rank}</td><td><b>{x.title}</b><small>{x.angle || x.editorial_angle}</small>{x.hook && <small>Hook: {x.hook}</small>}</td><td>{x.rationale || x.explanation}{x.risks && <small>Risk: {x.risks}</small>}</td>
          <td><b>{num(x.total_score)}</b><details><summary>Parts</summary>{Object.entries(x.scores).map(([k, v]) => <small key={k}>{label(k)}: {String(v)}/10</small>)}</details></td>
          <td><button className="secondary-button" disabled={act.busy} onClick={async () => { const p = await act.run(() => api.post('/api/production/projects', { title: x.title })); if (p) { sessionStorage.setItem('ytai.project', p.id); go('Scripts') } }}>Make this</button></td></tr>)}
      </tbody></table></div>
    </Panel>}
    <Panel title="Saved batches">{batches.data?.length ? batches.data.map(b => <div className="source-row" key={b.id}><div><b>#{b.id} {b.topic_seed || b.niche}</b><small>{b.count} ideas · {when(b.created_at)}</small></div><button className="secondary-button" onClick={() => { setOpen(b.id); setCompetition(null) }}>Open</button></div>) : <Empty>{batches.error || 'No ideas yet.'}</Empty>}</Panel>
  </Page>
}
