import { useEffect, useState } from 'react'
import { Settings } from 'lucide-react'
import type { Go } from '../App'
import { api } from '../api'
import { AgentAction, Check, Data, Empty, Feedback, Field, Page, Panel, Pill, SettingsForm, Tabs, label, lines, useAction, useGet } from '../ui'
import type { Row } from '../ui'
import { ConfigFields } from './WorkflowWorkspace'

const LISTS: [string, string][] = [['target_audience', 'Target audience'], ['viewer_interests', 'Viewer interests'], ['viewer_questions', 'Questions viewers ask'], ['recurring_problems', 'Recurring problems'], ['content_gaps', 'Content gaps'], ['competitor_channels', 'Competitor channels']]

/** Any settings group as raw JSON. The backend still validates every value. */
function Advanced() {
  const [group, setGroup] = useState('ai'), saved = useGet<Row>(`/api/settings/${group}`), [text, setText] = useState(''), act = useAction()
  useEffect(() => { if (saved.data) setText(JSON.stringify(saved.data, null, 2)) }, [saved.data])
  return <Panel title="Advanced: every setting" intro="Edit a whole group at once. Values that are not allowed are refused."><Field name="Group"><select value={group} onChange={e => setGroup(e.target.value)}>{['ai', 'automation', 'workflow', 'platforms', 'compliance', 'voice', 'brand', 'strategy', 'storage', 'notifications', 'interface'].map(g => <option key={g} value={g}>{label(g)}</option>)}</select></Field><Field name="Values"><textarea className="code" rows={16} value={text} onChange={e => setText(e.target.value)} /></Field><div className="stage-actions"><button className="primary-button" disabled={act.busy} onClick={() => act.run(async () => { let v; try { v = JSON.parse(text) } catch { throw new Error('This is not valid JSON.') } saved.setData(await api.put(`/api/settings/${group}`, v)) }, 'Saved.')}>Save</button><button className="danger-button" disabled={act.busy} onClick={async () => { if (confirm(`Set “${label(group)}” back to its defaults? The current values are kept in the audit history.`)) { await act.run(() => api.post(`/api/control/settings/${group}/reset`), 'Defaults restored.'); saved.reload() } }}>Reset</button></div><Feedback act={act} error={saved.error} /></Panel>
}

function Transfer() {
  const act = useAction(), [file, setFile] = useState<Row | null>(null), [plan, setPlan] = useState<Row | null>(null), advanced = useGet<Row>('/api/settings/interface')
  const save = () => act.run(async () => { const c = await api.get('/api/control/config'), a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([JSON.stringify(c, null, 2)], { type: 'application/json' })); a.download = `studio-settings-${new Date().toISOString().slice(0, 10)}.json`; a.click(); URL.revokeObjectURL(a.href) }, 'Saved to your downloads. It holds no API keys or sign-ins.')
  return <><Panel title="Export and import settings" intro="One file with settings, agents, workflows and service addresses. For projects and media, use a backup."><div className="form"><button className="secondary-button" disabled={act.busy} onClick={save}>Export settings</button><Field name="Import a settings file"><input type="file" accept="application/json,.json" onChange={async e => { const f = e.target.files?.[0]; e.target.value = ''; if (!f) return; await act.run(async () => { let c; try { c = JSON.parse(await f.text()) } catch { throw new Error('This is not a settings file.') } setPlan(await api.post('/api/control/config', { config: c, apply: false })); setFile(c) }) }} /></Field></div>
    {plan && <><h4>This would change</h4><Data value={plan} /><button className="primary-button" disabled={act.busy} onClick={async () => { if (await act.run(() => api.post('/api/control/config', { config: file, apply: true }), 'Imported. The database was backed up first.')) setPlan(null) }}>Apply these changes</button></>}<Feedback act={act} /></Panel>
    <SettingsForm group="notifications" title="Notifications" fields={[]}>{(s, set) => <>{[['error', 'Failures'], ['action', 'Something needs my decision'], ['info', 'Finished work and news']].map(([k, n]) => <Check key={k} checked={s.levels.includes(k)} onChange={v => set('levels', v ? [...s.levels, k] : s.levels.filter((x: string) => x !== k))}>{n}</Check>)}</>}</SettingsForm>
    <SettingsForm group="interface" title="Advanced mode" fields={[['advanced', 'Show every setting as editable values', 'check']]} onSaved={advanced.reload} />{advanced.data?.advanced && <Advanced />}</>
}

export default function SettingsWorkspace({ go }: { go: Go }) {
  const ready = useGet<Row>('/api/system/readiness'), niche = useGet<Row>('/api/intelligence/niche'), defaults = useGet<Row>('/api/settings/workflow'), caps = useGet<Row>('/api/production/capabilities'), archives = useGet<Row[]>('/api/content/footage/providers')
  const [n, setN] = useState<Row | null>(null), [w, setW] = useState<Row | null>(null), saveN = useAction(), saveW = useAction()
  useEffect(() => { if (niche.data) setN({ ...niche.data, ...Object.fromEntries(LISTS.map(([k]) => [k, (niche.data![k] || []).join('\n')])) }) }, [niche.data])
  useEffect(() => setW(defaults.data), [defaults.data])
  const r = ready.data, [tab, setTab] = useState('Channel')
  const checks: [string, string, boolean][] = r ? [
    ['AI model', r.agent_provider.configured ? `${r.agent_provider.provider_name}, ${r.agent_provider.model}` : r.agent_provider.message, r.agent_provider.configured],
    ['FFmpeg and FFprobe', 'Rendering and quality checks', r.ffmpeg && r.ffprobe], ['Narration voice', 'At least one voice service is installed', r.narration_available], ['Background worker', 'Runs jobs and recovers them after a restart', r.worker_running],
    ['Google OAuth client', r.youtube_oauth_env_set && !r.youtube_oauth_configured ? 'GOOGLE_CLIENT_SECRETS_FILE is set, but that file does not exist' : 'GOOGLE_CLIENT_SECRETS_FILE in .env. Needed for uploads and analytics', r.youtube_oauth_configured],
    ['Brave Search key', 'Optional. BRAVE_SEARCH_API_KEY in .env', r.brave_search_configured], ['YouTube Data API key', 'Optional. YOUTUBE_API_KEY in .env, for competitor search', r.youtube_api_key_configured],
    ['Owner sign-in', 'Optional on this computer, required for network access. YTAI_OWNER_API_KEY in .env', r.auth_enabled]] : []
  return <Page icon={<Settings size={23} />} title="Settings" intro="Channel profile, defaults for new workflows and installation checks."><Tabs tabs={['Channel', 'Workflow defaults', 'Transfer and notifications', 'Installation']} value={tab} onChange={setTab} />
    {tab === 'Channel' && <Panel title="Channel profile" intro="Used by research, ideas and scripts."><Feedback error={niche.error} />{n && <><div className="form"><Field name="Niche"><input value={n.name} onChange={e => setN({ ...n, name: e.target.value })} /></Field><Field name="Description" wide><textarea value={n.description} onChange={e => setN({ ...n, description: e.target.value })} /></Field>{LISTS.map(([k, name]) => <Field key={k} name={`${name}, one per line`}><textarea rows={5} value={n[k]} onChange={e => setN({ ...n, [k]: e.target.value })} /></Field>)}</div>
      <button className="primary-button" disabled={saveN.busy || n.name.trim().length < 2} onClick={() => saveN.run(() => api.put('/api/intelligence/niche', { name: n.name, description: n.description, ...Object.fromEntries(LISTS.map(([k]) => [k, lines(n[k])])) }), 'Channel profile saved.')}>Save profile</button><Feedback act={saveN} />
      <AgentAction agent="audience_researcher" show onDone={() => niche.reload()} input={() => ({ niche: n.name, channel_context: n.description, apply: true })}>Define audience with AI and save it here</AgentAction></>}</Panel>}
    {tab === 'Workflow defaults' && <Panel title="Defaults for new workflows">{w && <><ConfigFields c={w} set={(k, v) => setW({ ...w, [k]: v })} voices={caps.data?.tts ?? []} archives={archives.data ?? []} /><button className="primary-button" disabled={saveW.busy} onClick={() => saveW.run(() => api.put('/api/settings/workflow', w), 'Defaults saved.')}>Save defaults</button><Feedback act={saveW} /></>}</Panel>}{tab === 'Transfer and notifications' && <Transfer />}
    {tab === 'Installation' && <Panel title="Installation" intro={r && `Version ${r.version}, Python ${r.python}, database schema ${r.schema_version}`} actions={<button className="secondary-button" onClick={() => go('AI providers')}>AI providers</button>}><Feedback error={ready.error} />{checks.map(([name, note, ok]) => <div className="source-row" key={name}><div><b>{name}</b><small>{note}</small></div><Pill status={ok ? 'enabled' : 'pending'} text={ok ? 'Ready' : 'Not set up'} /></div>)}{r && <Empty>Files are stored in {r.storage_directory}</Empty>}</Panel>}
  </Page>
}
