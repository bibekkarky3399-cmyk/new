import { useState } from 'react'
import { Bot } from 'lucide-react'
import type { Go } from '../App'
import { api } from '../api'
import { AgentAction, Check, Data, Empty, Feedback, Field, Page, Panel, Pill, Tabs, label, lines, money, num, useAction, useGet, when } from '../ui'
import type { Row } from '../ui'

const typeOf = (p: Row) => p.type ?? p.anyOf?.find((x: Row) => x.type !== 'null')?.type
/** Build the input form from the agent's own schema, so it can never drift from the backend. */
function InputForm({ schema, value, onChange }: { schema: Row; value: Row; onChange: (v: Row) => void }) {
  const projects = useGet<Row[]>(schema.properties.project_id ? '/api/production/projects' : null), reports = useGet<Row[]>(schema.properties.report_id ? '/api/intelligence/research/reports' : null)
  return <div className="form">{Object.entries<Row>(schema.properties).map(([k, p]) => {
    const t = typeOf(p), v = value[k] ?? '', set = (x: any) => { const n = { ...value }; if (x === undefined) delete n[k]; else n[k] = x; onChange(n) }, name = label(k) + (schema.required?.includes(k) ? ' (required)' : '')
    if (t === 'array' && p.items?.$ref || t === 'array' && p.items?.type === 'object') return null
    if (k === 'project_id') return <Field key={k} name={name}><select value={v} onChange={e => set(e.target.value ? Number(e.target.value) : undefined)}><option value="">Choose</option>{projects.data?.map(x => <option key={x.id} value={x.id}>#{x.id} {x.title}</option>)}</select></Field>
    if (k === 'report_id' && reports.data) return <Field key={k} name={name}><select value={v} onChange={e => set(e.target.value ? Number(e.target.value) : undefined)}><option value="">None</option>{reports.data.map(x => <option key={x.id} value={x.id}>#{x.id} {x.topic}</option>)}</select></Field>
    if (t === 'boolean') return <Check key={k} checked={value[k] ?? p.default ?? false} onChange={set}>{name}</Check>
    if (p.enum) return <Field key={k} name={name}><select value={value[k] ?? p.default ?? ''} onChange={e => set(e.target.value)}>{p.enum.map((x: string) => <option key={x} value={x}>{label(x)}</option>)}</select></Field>
    if (t === 'array') return <Field key={k} name={`${name}, one per line`} wide hint={p.items?.enum ? `Allowed: ${p.items.enum.join(', ')}` : undefined}><textarea defaultValue={(value[k] ?? p.default ?? []).join('\n')} onChange={e => set(lines(e.target.value))} /></Field>
    if (t === 'integer' || t === 'number') return <Field key={k} name={name}><input type="number" step={t === 'number' ? 'any' : 1} value={v} placeholder={p.default !== undefined && p.default !== null ? String(p.default) : ''} onChange={e => set(e.target.value === '' ? undefined : Number(e.target.value))} /></Field>
    return <Field key={k} name={name} hint={p.description}><input value={v} placeholder={p.default || ''} onChange={e => set(e.target.value || undefined)} /></Field>
  })}</div>
}

function Agent({ a, providers, configured, onChange }: { a: Row; providers: Row[]; configured: boolean; onChange: () => void }) {
  const [input, setInput] = useState<Row>({}), [c, setC] = useState<Row>({ enabled: a.enabled, ...a.config })
  const act = useAction()
  const missing = (a.input_schema.required ?? []).filter((k: string) => input[k] === undefined)
  return <Panel title={a.name} intro={a.responsibility} actions={<>{a.needs_human_approval && <Pill status="pending" text="Results need your approval" />}<Pill status={!a.enabled ? 'disabled' : configured ? 'enabled' : 'blocked'} text={!a.enabled ? 'Switched off' : configured ? 'Ready' : 'Needs an AI model'} /></>}>
    <small className="muted">{a.last_run ? <>Last run {when(a.last_run.created_at)}: {label(a.last_run.status)}{a.last_run.error && `. ${a.last_run.error}`}</> : 'Never run'}</small>
    <details><summary>Run</summary><InputForm schema={a.input_schema} value={input} onChange={setInput} /><AgentAction agent={a.id} show primary disabled={missing.length > 0 || !a.enabled} input={() => input} onDone={onChange}>Run agent</AgentAction></details>
    <details><summary>Settings</summary><Check checked={c.enabled} onChange={v => setC({ ...c, enabled: v })}>Agent may run</Check><div className="form"><Field name="AI provider"><select value={c.provider_id ?? ''} onChange={e => setC({ ...c, provider_id: e.target.value ? Number(e.target.value) : null })}><option value="">Automatic, by task difficulty</option>{providers.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></Field><Field name="Model"><input value={c.model} placeholder="Provider default" onChange={e => setC({ ...c, model: e.target.value })} /></Field><Field name="Longest answer in tokens"><input type="number" min={256} max={64000} value={c.max_output_tokens ?? ''} placeholder="Automatic" onChange={e => setC({ ...c, max_output_tokens: e.target.value ? Number(e.target.value) : null })} /></Field><Field name="Standing instructions" wide><textarea value={c.instructions} onChange={e => setC({ ...c, instructions: e.target.value })} /></Field></div>
      <button className="secondary-button" disabled={act.busy} onClick={async () => { if (await act.run(() => api.put(`/api/orchestrator/agents/${a.id}/config`, c), 'Settings saved.')) onChange() }}>Save</button><Feedback act={act} /></details>
    <details><summary>What it may use</summary><Data value={{ tools: a.tools, inputs: a.inputs, outputs: a.outputs }} /></details>
  </Panel>
}

function History() {
  const runs = useGet<Row[]>('/api/orchestrator/agents/runs', l => l.some(r => ['queued', 'running'].includes(r.status)) && 2000), [open, setOpen] = useState<number | null>(null), run = useGet<Row>(open ? `/api/orchestrator/agents/runs/${open}` : null)
  return <Panel title="Execution history">{runs.data?.length ? runs.data.map(r => <div className="stage" key={r.id}><div className="source-row"><div><b>#{r.id} {label(r.agent_id)}</b><small>{when(r.created_at)}{r.workflow_id && `, workflow #${r.workflow_id}`}{r.model && `, ${r.model}`}, {num(r.input_tokens + r.output_tokens)} tokens, {money(r.cost_usd)}</small>{r.error && <small className="error-text">{r.error}</small>}</div><div className="stage-actions"><Pill status={r.status} /><button className="secondary-button" onClick={() => setOpen(open === r.id ? null : r.id)}>{open === r.id ? 'Close' : 'Details'}</button></div></div>
    {open === r.id && run.data && <div className="stage-body"><h4>Input</h4><Data value={run.data.input} /><h4>Result</h4><Data value={run.data.output} /><h4>Tools used</h4><Data value={run.data.tool_calls} /></div>}</div>) : <Empty>{runs.error || 'No agent has run yet.'}</Empty>}</Panel>
}

export default function AgentsWorkspace({ go }: { go: Go }) {
  const { data, error, reload } = useGet<Row>('/api/orchestrator/agents'), providers = useGet<Row[]>('/api/ai/providers'), [tab, setTab] = useState('Agents')
  return <Page icon={<Bot size={23} />} title="Agents" intro={data?.execution_note ?? 'Twelve specialists with fixed inputs, outputs and tools.'} actions={data && !data.provider.configured && <button className="primary-button" onClick={() => go('AI providers')}>Set up a model</button>}>
    <Feedback error={error} /><Tabs tabs={['Agents', 'History']} value={tab} onChange={setTab} />
    {tab === 'History' ? <History /> : <div className="two">{data?.agents.map((a: Row) => <Agent key={a.id} a={a} configured={data.provider.configured || !!a.config.provider_id} providers={providers.data ?? []} onChange={reload} />)}</div>}
  </Page>
}
