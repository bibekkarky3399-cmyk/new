import { useState } from 'react'
import { Brain } from 'lucide-react'
import { api } from '../api'
import { Empty, Feedback, Field, Page, Panel, label, useAction, useGet, when } from '../ui'
import type { Row } from '../ui'

export default function MemoryWorkspace() {
  const items = useGet<Row[]>('/api/orchestrator/memory'), learned = useGet<Row[]>('/api/analytics/strategy/memory')
  const [f, setF] = useState({ category: 'channel_preference', key: '', value: '' }), act = useAction()
  const team = useGet<Row>('/api/orchestrator/agents').data?.agents ?? [], readers: Record<string, string[]> = { channel_preference: ['All agents'], general: ['All agents'] }
  team.forEach((a: Row) => a.memory.forEach((m: string) => { if (m !== 'channel_preferences') readers[m] = [...(readers[m] ?? []), a.name] }))
  return <Page icon={<Brain size={23} />} title="Memory" intro="Preferences you set, and lessons drawn from measured results.">
    <Panel title="Add an entry" intro="Do not store passwords or keys here."><div className="form"><Field name="Who should read it"><select value={f.category} onChange={e => setF({ ...f, category: e.target.value })}>{Object.entries(readers).map(([k, who]) => <option key={k} value={k}>{who.join(', ')} ({label(k).toLowerCase()})</option>)}</select></Field><Field name="Name"><input value={f.key} onChange={e => setF({ ...f, key: e.target.value })} /></Field><Field name="Content" wide><textarea value={f.value} onChange={e => setF({ ...f, value: e.target.value })} /></Field></div>
      <button className="primary-button" disabled={act.busy || !f.key.trim() || !f.value.trim()} onClick={async () => { if (await act.run(() => api.post('/api/orchestrator/memory', { ...f, source: 'owner', confidence: 1 }), 'Saved.')) { setF({ ...f, key: '', value: '' }); items.reload() } }}>Save</button><Feedback act={act} error={items.error} /></Panel>
    <Panel title="Your entries">{items.data?.length ? items.data.map(x => <div className="source-row" key={x.id}><div><b>{label(x.category)}: {x.key}</b><small>{x.value}</small></div><button className="danger-button" onClick={async () => { if (confirm(`Delete “${x.key}”?`)) { await act.run(() => api.del(`/api/orchestrator/memory/${x.id}`)); items.reload() } }}>Delete</button></div>) : <Empty>Nothing saved yet.</Empty>}</Panel>
    <Panel title="Learned from results" intro="Written by strategy analysis and the learning analyst.">{learned.data?.length ? learned.data.map(m => <div className="source-row" key={m.id}><div><b>{label(m.category)}</b><small>{m.statement}</small></div><small>{label(m.status)}, {m.sample_size} videos, {when(m.created_at)}</small></div>) : <Empty>No lessons yet. They need measured videos.</Empty>}</Panel>
  </Page>
}
