import { useState } from 'react'
import { FileCheck2 } from 'lucide-react'
import { api } from '../api'
import { AgentAction, Empty, Feedback, Field, Link, Page, Panel, Pill, ProjectPicker, Stat, useAction, useGet, useProject } from '../ui'
import type { Row } from '../ui'

function Claim({ c, onChange }: { c: Row; onChange: () => void }) {
  const [note, setNote] = useState('')
  const act = useAction()
  const decide = async (resolution: string) => { if (await act.run(() => api.patch(`/api/content/claims/${c.id}`, { resolution, note }))) { setNote(''); onChange() } }
  return <div className="stage"><div className="source-row"><div><b>{c.claim}</b><small>Scene {c.scene_index + 1}. {c.explanation}</small></div><div className="stage-actions"><Pill status={c.status} />{c.status !== 'unsupported' && <small>{Math.round(c.confidence * (c.confidence <= 1 ? 100 : 1))}% model confidence</small>}</div></div>
    {c.evidence.map((e: Row, i: number) => <div className="finding-row" key={i}><b>{e.relation === 'supports' ? 'Supports' : 'Contradicts'}</b><p>“{e.quote}”</p><Link href={e.url}>{e.title}</Link></div>)}
    {c.status !== 'supported' && (c.resolution ? <p className="limitation">Accepted by you: {c.resolution_note} <button className="text-button" onClick={() => decide('')}>Undo</button></p>
      : <details><summary>Keep this claim anyway</summary><div className="form"><Field name="Reason (at least 10 characters)" wide><input value={note} onChange={e => setNote(e.target.value)} /></Field><button className="secondary-button" disabled={act.busy || note.trim().length < 10} onClick={() => decide('accepted')}>Accept claim</button></div></details>)}
    <Feedback act={act} />
  </div>
}

export default function FactCheckWorkspace() {
  const { id, setId, projects, error } = useProject()
  const versions = useGet<Row[]>(id ? `/api/content/projects/${id}/scripts` : null)
  const latest = versions.data?.[0]
  const claims = useGet<Row>(latest ? `/api/content/scripts/${latest.id}/claims` : null)
  const [filter, setFilter] = useState('open')
  const rows: Row[] = claims.data?.claims ?? [], open = rows.filter(c => c.status !== 'supported' && !c.resolution)
  return <Page icon={<FileCheck2 size={23} />} title="Fact-check" intro="Every claim in the script is compared with the sources you collected.">
    <Panel><div className="form"><ProjectPicker value={id} projects={projects} onChange={setId} /></div><Feedback error={error || claims.error} />
      {id && versions.data && !latest && <Empty>This project has no script yet.</Empty>}
      {latest && <><p className="limitation">Script version {latest.version}. “Supported” means a matching quote exists in a source, not that the source is right.</p>
        {!latest.report_id && <Empty>This script is not linked to research, so it cannot be checked. Save it with a research report selected in Scripts.</Empty>}
        <AgentAction agent="fact_checker" primary disabled={!latest.report_id} onDone={() => claims.reload()} input={() => ({ project_id: id, script_version_id: latest.id })}>{rows.length ? 'Check again' : 'Check all claims'}</AgentAction></>}
    </Panel>
    {rows.length > 0 && <>
      <div className="stats-grid">{['supported', 'partial', 'conflicting', 'unsupported'].map(s => <Stat key={s} name={s[0].toUpperCase() + s.slice(1)} value={rows.filter(c => c.status === s).length} />)}</div>
      <Panel title={open.length ? `${open.length} claims need a decision` : 'Every claim is supported or accepted'} intro="Edit the script to remove a weak claim, or accept it with a reason." actions={<select aria-label="Show" value={filter} onChange={e => setFilter(e.target.value)}><option value="open">Needs a decision</option><option value="all">All claims</option></select>}>
        {(filter === 'open' ? open : rows).map(c => <Claim key={c.id} c={c} onChange={claims.reload} />)}
      </Panel></>}
  </Page>
}
