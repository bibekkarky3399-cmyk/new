import { useEffect, useState } from 'react'
import { Cpu } from 'lucide-react'
import { api } from '../api'
import { Check, Empty, Feedback, Field, Page, Panel, Pill, Stat, Tabs, label, money, num, useAction, useGet, when } from '../ui'
import type { Row } from '../ui'

const KINDS: Record<string, { name: string; url: string; hint: string }> = {
  ollama: { name: 'Ollama (local and free)', url: 'http://127.0.0.1:11434', hint: 'Runs on this computer. No key is needed and nothing leaves it.' },
  openai_compatible: { name: 'OpenAI-compatible service', url: 'https://api.openai.com/v1', hint: 'OpenAI, OpenRouter, Groq, LM Studio and other servers with the same interface.' },
  anthropic: { name: 'Anthropic Claude', url: 'https://api.anthropic.com', hint: 'Paid by use. Declined requests may be answered by a fallback Claude model.' },
}
const fresh = (kind: string): Row => ({ name: KINDS[kind].name.split(' (')[0], kind, base_url: KINDS[kind].url, api_key: '', default_model: '', enabled: true, timeout_seconds: kind === 'ollama' ? 600 : 180, max_retries: 2, requests_per_minute: 30, context_tokens: kind === 'ollama' ? 8192 : 128000, input_price: null, output_price: null })

function Editor({ p, onSaved, onCancel }: { p: Row; onSaved: (r: Row) => void; onCancel: () => void }) {
  const [f, setF] = useState<Row>(p), act = useAction(), set = (k: string, v: any) => setF(x => ({ ...x, [k]: v })), n = (k: string) => ({ type: 'number', value: f[k] ?? '', onChange: (e: any) => set(k, e.target.value === '' ? null : Number(e.target.value)) })
  const save = () => { const { name, kind, base_url, default_model, enabled, timeout_seconds, max_retries, requests_per_minute, context_tokens, input_price, output_price, api_key } = f; const body: Row = { name, kind, base_url, default_model, enabled, timeout_seconds, max_retries, requests_per_minute, context_tokens, input_price, output_price }; if (api_key) body.api_key = api_key; return p.id ? api.put(`/api/ai/providers/${p.id}`, body) : api.post('/api/ai/providers', body) }
  return <Panel title={p.id ? `Edit ${p.name}` : 'Add a provider'} intro={KINDS[f.kind].hint}><div className="form">
    <Field name="Type"><select value={f.kind} disabled={!!p.id} onChange={e => setF(fresh(e.target.value))}>{Object.entries(KINDS).map(([k, v]) => <option key={k} value={k}>{v.name}</option>)}</select></Field><Field name="Name"><input value={f.name} onChange={e => set('name', e.target.value)} /></Field><Field name="Address"><input value={f.base_url} onChange={e => set('base_url', e.target.value)} /></Field>
    <Field name="API key" hint={p.api_key_set ? `Saved: ${p.api_key_hint}. Leave empty to keep it.` : f.kind === 'ollama' ? 'Usually not needed.' : 'Stored encrypted on this computer.'}><input type="password" autoComplete="off" value={f.api_key ?? ''} onChange={e => set('api_key', e.target.value)} /></Field>
    <Field name="Default model" hint={f.kind === 'ollama' ? 'With 8 GB of video memory, choose a 7B to 8B model at 4-bit, for example qwen3:8b.' : f.kind === 'anthropic' ? 'Empty uses the app default. Test the connection to list models.' : 'Test the connection to list models.'}><input value={f.default_model} onChange={e => set('default_model', e.target.value)} /></Field></div>
    <details><summary>Limits and prices</summary><div className="form"><Field name="Timeout in seconds"><input {...n('timeout_seconds')} /></Field><Field name="Retries"><input {...n('max_retries')} /></Field><Field name="Requests per minute"><input {...n('requests_per_minute')} /></Field><Field name="Context size in tokens"><input {...n('context_tokens')} /></Field><Field name="Input price per million tokens (USD)" hint="Needed for spending limits when the price is not known"><input step="any" {...n('input_price')} /></Field><Field name="Output price per million tokens (USD)"><input step="any" {...n('output_price')} /></Field></div></details>
    <Check checked={f.enabled} onChange={v => set('enabled', v)}>Enabled</Check><div className="stage-actions"><button className="primary-button" disabled={act.busy || !f.name.trim()} onClick={async () => { const r = await act.run(save); if (r) onSaved(r) }}>Save</button><button className="secondary-button" onClick={onCancel}>Cancel</button></div><Feedback act={act} /></Panel>
}

function Provider({ p, reload, onEdit }: { p: Row; reload: () => void; onEdit: () => void }) {
  const act = useAction(), [models, setModels] = useState<string[]>([])
  return <Panel title={p.name} intro={`${p.base_url} · ${p.default_model || 'default model'}`} actions={<Pill status={!p.enabled ? 'disabled' : p.last_test_ok === null ? 'pending' : p.last_test_ok ? 'connected' : 'failed'} text={!p.enabled ? 'Off' : p.last_test_ok === null ? 'Not tested' : p.last_test_ok ? 'Connected' : 'Test failed'} />}>
    {p.last_test_message && <Empty>{p.last_test_message} {when(p.last_test_at)}</Empty>}{p.key_problem && <Feedback error={p.key_problem} />}
    <div className="stage-actions"><button className="secondary-button" disabled={act.busy} onClick={async () => { const r = await act.run(() => api.post(`/api/ai/providers/${p.id}/test`)); if (r) { setModels(r.models); reload() } }}>{act.busy ? 'Working…' : 'Test connection'}</button><button className="secondary-button" onClick={onEdit}>Edit</button>{p.kind === 'ollama' && <button className="secondary-button" disabled={act.busy || !p.default_model} onClick={() => act.run(() => api.post(`/api/ai/providers/${p.id}/unload`), 'Model removed from video memory.')}>Free video memory</button>}<button className="danger-button" onClick={async () => { if (confirm(`Delete ${p.name} and its key?`)) { await act.run(() => api.del(`/api/ai/providers/${p.id}`)); reload() } }}>Delete</button></div>
    {models.length > 0 && <details open><summary>{models.length} models</summary><div className="log">{models.join('\n').split('\n').map(m => <div key={m}>{m}</div>)}</div></details>}<Feedback act={act} /></Panel>
}

function Limits({ providers }: { providers: Row[] }) {
  const saved = useGet<Row>('/api/settings/ai'), [s, setS] = useState<Row | null>(null), act = useAction()
  useEffect(() => { setS(saved.data) }, [saved.data])
  if (!s) return <Panel><Empty>{saved.error || 'Loading…'}</Empty></Panel>
  const field = (k: string, name: string, step: any = 1) => <Field name={name}><input type="number" min={0} step={step} value={s[k]} onChange={e => setS({ ...s, [k]: Number(e.target.value) })} /></Field>
  return <><Panel title="Limits" intro="Checked before every model call. A call that could go over a limit is not made."><div className="form">{field('max_cost_usd_per_day', 'Spending per day (USD)', 0.1)}{field('max_cost_usd_per_month', 'Spending per month (USD)', 1)}{field('max_calls_per_day', 'Calls per day')}{field('max_tokens_per_day', 'Tokens per day', 1000)}{field('max_calls_per_workflow', 'Calls per workflow')}{field('max_output_tokens', 'Longest answer in tokens')}{field('cache_days', 'Reuse identical answers for (days)')}<Field name="Keep local model loaded" hint="For example 2m, or 0 to free video memory at once"><input value={s.ollama_keep_alive} onChange={e => setS({ ...s, ollama_keep_alive: e.target.value })} /></Field></div><Check checked={s.allow_unpriced_models} onChange={v => setS({ ...s, allow_unpriced_models: v })}>Allow cloud models whose price is unknown. The dollar limits cannot protect you for those; call and token limits still apply.</Check></Panel>
    <Panel title="Model by task difficulty" intro="Light is for extraction, standard for most agents, heavy for synthesis. Empty uses the first enabled provider."><div className="form">{['light', 'standard', 'heavy'].map(t => <div key={t}><Field name={label(t)}><select value={s[t].provider_id ?? ''} onChange={e => setS({ ...s, [t]: { ...s[t], provider_id: e.target.value ? Number(e.target.value) : null } })}><option value="">Automatic</option>{providers.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></Field><Field name="Model"><input value={s[t].model} placeholder="Provider default" onChange={e => setS({ ...s, [t]: { ...s[t], model: e.target.value } })} /></Field></div>)}</div></Panel>
    <div className="stage-actions"><button className="primary-button" disabled={act.busy} onClick={() => act.run(() => api.put('/api/settings/ai', s), 'Limits saved.')}>Save</button><button className="secondary-button" disabled={act.busy} onClick={() => act.run(() => api.del('/api/ai/cache'), r => `${r.deleted} saved answers deleted.`)}>Clear answer cache</button></div><Feedback act={act} /></>
}

function Usage() {
  const { data: u, error } = useGet<Row>('/api/ai/usage')
  if (!u) return <Panel><Empty>{error || 'Loading…'}</Empty></Panel>
  return <><div className="stats-grid"><Stat name="Spent today" value={money(u.today.cost_usd)} note={`Limit $${u.limits.max_cost_usd_per_day}`} /><Stat name="Spent this month" value={money(u.month.cost_usd)} note={`Limit $${u.limits.max_cost_usd_per_month}`} /><Stat name="Tokens today" value={num(u.today.tokens, 0)} note={`${u.today.calls} calls`} /><Stat name="Calls saved by cache" value={u.cache_hits_month} note="This month" /></div>
    {u.calls_with_unknown_price_month > 0 && <Empty>{u.calls_with_unknown_price_month} calls used a model with no known price, so spending is understated. Enter its prices under Providers.</Empty>}
    <Panel title="This month by task">{u.by_task.length ? <div className="table-scroll"><table className="data-table"><thead><tr><th>Task</th><th>Model</th><th>Calls</th><th>Tokens in</th><th>Tokens out</th><th>Cost</th></tr></thead><tbody>{u.by_task.map((t: Row) => <tr key={t.task + t.model}><td>{label(t.task)}</td><td>{t.model}</td><td>{t.calls}</td><td>{num(t.input_tokens, 0)}</td><td>{num(t.output_tokens, 0)}</td><td>{money(t.cost_usd)}</td></tr>)}</tbody></table></div> : <Empty>No model calls this month.</Empty>}</Panel>
    <Panel title="Latest calls">{u.recent.slice(0, 40).map((c: Row) => <div className="source-row" key={c.id}><div><b>{label(c.task)}</b><small>{when(c.at)}, {c.model}, {num(c.latency_ms / 1000)}s{c.error && `. ${c.error}`}</small></div><Pill status={c.status} /></div>)}{!u.recent.length && <Empty>None yet.</Empty>}</Panel></>
}

export default function ProvidersWorkspace() {
  const list = useGet<Row[]>('/api/ai/providers'), [tab, setTab] = useState('Providers'), [edit, setEdit] = useState<Row | null>(null)
  return <Page icon={<Cpu size={23} />} title="AI providers" intro="Choose which models the agents use, and how much they may spend."><Tabs tabs={['Providers', 'Limits and models', 'Usage and cost']} value={tab} onChange={setTab} />
    {tab === 'Limits and models' ? <Limits providers={list.data ?? []} /> : tab === 'Usage and cost' ? <Usage /> : <>
      {edit ? <Editor key={edit.id ?? 'new'} p={edit} onCancel={() => setEdit(null)} onSaved={() => { setEdit(null); list.reload() }} /> : <button className="primary-button" style={{ marginBottom: 14 }} onClick={() => setEdit(fresh('ollama'))}>Add provider</button>}
      <Feedback error={list.error} />{list.data?.map(p => <Provider key={p.id} p={p} reload={list.reload} onEdit={() => setEdit(p)} />)}{list.data?.length === 0 && !edit && <Empty>No provider yet. Ollama is free and runs on your graphics card. Cloud providers need an API key.</Empty>}</>}
  </Page>
}
