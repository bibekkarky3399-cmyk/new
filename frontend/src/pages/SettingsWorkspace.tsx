import { useEffect, useState } from 'react'
import { Settings } from 'lucide-react'
import type { Go } from '../App'
import { api } from '../api'
import { AgentAction, Empty, Feedback, Field, Page, Panel, Pill, lines, useAction, useGet } from '../ui'
import type { Row } from '../ui'
import { ConfigFields } from './WorkflowWorkspace'

const LISTS: [string, string][] = [['target_audience', 'Target audience'], ['viewer_interests', 'Viewer interests'], ['viewer_questions', 'Questions viewers ask'], ['recurring_problems', 'Recurring problems'], ['content_gaps', 'Content gaps'], ['competitor_channels', 'Competitor channels']]

export default function SettingsWorkspace({ go }: { go: Go }) {
  const ready = useGet<Row>('/api/system/readiness'), niche = useGet<Row>('/api/intelligence/niche'), defaults = useGet<Row>('/api/settings/workflow'), caps = useGet<Row>('/api/production/capabilities'), archives = useGet<Row[]>('/api/content/footage/providers')
  const [n, setN] = useState<Row | null>(null), [w, setW] = useState<Row | null>(null), saveN = useAction(), saveW = useAction()
  useEffect(() => { if (niche.data) setN({ ...niche.data, ...Object.fromEntries(LISTS.map(([k]) => [k, (niche.data![k] || []).join('\n')])) }) }, [niche.data])
  useEffect(() => setW(defaults.data), [defaults.data])
  const r = ready.data
  const checks: [string, string, boolean][] = r ? [
    ['AI model', r.agent_provider.configured ? `${r.agent_provider.provider_name}, ${r.agent_provider.model}` : r.agent_provider.message, r.agent_provider.configured],
    ['FFmpeg and FFprobe', 'Rendering and quality checks', r.ffmpeg && r.ffprobe], ['Narration voice', 'At least one voice service is installed', r.narration_available], ['Background worker', 'Runs jobs and recovers them after a restart', r.worker_running],
    ['Google OAuth client', r.youtube_oauth_env_set && !r.youtube_oauth_configured ? 'GOOGLE_CLIENT_SECRETS_FILE is set, but that file does not exist' : 'GOOGLE_CLIENT_SECRETS_FILE in .env. Needed for uploads and analytics', r.youtube_oauth_configured],
    ['Brave Search key', 'Optional. BRAVE_SEARCH_API_KEY in .env', r.brave_search_configured], ['YouTube Data API key', 'Optional. YOUTUBE_API_KEY in .env, for competitor search', r.youtube_api_key_configured], ['Whisper', 'Optional. Times subtitles from the audio', r.whisper_available],
    ['Owner sign-in', 'Optional on this computer, required for network access. YTAI_OWNER_API_KEY in .env', r.auth_enabled]] : []
  return <Page icon={<Settings size={23} />} title="Settings" intro="Channel profile, defaults for new workflows and installation checks.">
    <Panel title="Channel profile" intro="Used by research, ideas and scripts."><Feedback error={niche.error} />{n && <><div className="form"><Field name="Niche"><input value={n.name} onChange={e => setN({ ...n, name: e.target.value })} /></Field><Field name="Description" wide><textarea value={n.description} onChange={e => setN({ ...n, description: e.target.value })} /></Field>{LISTS.map(([k, name]) => <Field key={k} name={`${name}, one per line`}><textarea rows={5} value={n[k]} onChange={e => setN({ ...n, [k]: e.target.value })} /></Field>)}</div>
      <button className="primary-button" disabled={saveN.busy || n.name.trim().length < 2} onClick={() => saveN.run(() => api.put('/api/intelligence/niche', { name: n.name, description: n.description, ...Object.fromEntries(LISTS.map(([k]) => [k, lines(n[k])])) }), 'Channel profile saved.')}>Save profile</button><Feedback act={saveN} />
      <AgentAction agent="audience_researcher" show onDone={() => niche.reload()} input={() => ({ niche: n.name, channel_context: n.description, apply: true })}>Define audience with AI and save it here</AgentAction></>}</Panel>
    <Panel title="Defaults for new workflows">{w && <><ConfigFields c={w} set={(k, v) => setW({ ...w, [k]: v })} voices={caps.data?.tts ?? []} archives={archives.data ?? []} /><button className="primary-button" disabled={saveW.busy} onClick={() => saveW.run(() => api.put('/api/settings/workflow', w), 'Defaults saved.')}>Save defaults</button><Feedback act={saveW} /></>}</Panel>
    <Panel title="Installation" intro={r && `Version ${r.version}, Python ${r.python}, database schema ${r.schema_version}`} actions={<button className="secondary-button" onClick={() => go('AI providers')}>AI providers</button>}><Feedback error={ready.error} />{checks.map(([name, note, ok]) => <div className="source-row" key={name}><div><b>{name}</b><small>{note}</small></div><Pill status={ok ? 'enabled' : 'pending'} text={ok ? 'Ready' : 'Not set up'} /></div>)}{r && <Empty>Files are stored in {r.storage_directory}</Empty>}</Panel>
  </Page>
}
