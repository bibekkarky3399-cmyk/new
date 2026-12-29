import { useCallback, useEffect, useState } from 'react'
import { Activity, BarChart3, Bell, Bot, Box, Brain, CalendarDays, Clapperboard, ClipboardCheck, Compass, Cpu, FileCheck2, FileText, Film, FolderSearch, HardDrive, Home, Image, LayoutTemplate, Library, Lightbulb, Menu, Mic, Radio, Search, Server, Settings, Share2, ShieldCheck, Sparkles, Workflow } from 'lucide-react'
import { api } from './api'
import { Empty, Field, Feedback, useAction, useGet, when } from './ui'
import type { Row } from './ui'
import Dashboard from './pages/Dashboard'
import WorkflowWorkspace from './pages/WorkflowWorkspace'
import ResearchWorkspace from './pages/ResearchWorkspace'
import IdeasWorkspace from './pages/IdeasWorkspace'
import ScriptsWorkspace from './pages/ScriptsWorkspace'
import FactCheckWorkspace from './pages/FactCheckWorkspace'
import FootageWorkspace from './pages/FootageWorkspace'
import ProductionWorkspace from './pages/ProductionWorkspace'
import PublishingWorkspace from './pages/PublishingWorkspace'
import PlatformsWorkspace from './pages/PlatformsWorkspace'
import PlanWorkspace from './pages/PlanWorkspace'
import AnalyticsWorkspace from './pages/AnalyticsWorkspace'
import AgentsWorkspace from './pages/AgentsWorkspace'
import MemoryWorkspace from './pages/MemoryWorkspace'
import ProvidersWorkspace from './pages/ProvidersWorkspace'
import SystemWorkspace from './pages/SystemWorkspace'
import SettingsWorkspace from './pages/SettingsWorkspace'
import AnimationWorkspace from './pages/AnimationWorkspace'
import AutomationWorkspace from './pages/AutomationWorkspace'
import ComplianceWorkspace from './pages/ComplianceWorkspace'
import ImagesWorkspace from './pages/ImagesWorkspace'
import LibraryWorkspace from './pages/LibraryWorkspace'
import ReadinessWorkspace from './pages/ReadinessWorkspace'
import SeoWorkspace from './pages/SeoWorkspace'
import StorageWorkspace from './pages/StorageWorkspace'
import StrategyWorkspace from './pages/StrategyWorkspace'
import ThumbnailsWorkspace from './pages/ThumbnailsWorkspace'
import VoiceWorkspace from './pages/VoiceWorkspace'

const sections = [
  { name: 'Dashboard', icon: Home, group: 'Control', view: Dashboard },
  { name: 'Workflows', icon: Activity, group: 'Control', view: WorkflowWorkspace },
  { name: 'Content plan', icon: CalendarDays, group: 'Control', view: PlanWorkspace },
  { name: 'Automation', icon: Workflow, group: 'Control', view: AutomationWorkspace },
  { name: 'Research', icon: FolderSearch, group: 'Create', view: ResearchWorkspace },
  { name: 'Strategy', icon: Compass, group: 'Create', view: StrategyWorkspace },
  { name: 'Ideas', icon: Lightbulb, group: 'Create', view: IdeasWorkspace },
  { name: 'Scripts', icon: FileText, group: 'Create', view: ScriptsWorkspace },
  { name: 'Fact-check', icon: FileCheck2, group: 'Create', view: FactCheckWorkspace },
  { name: 'Footage', icon: Film, group: 'Create', view: FootageWorkspace },
  { name: 'Voice', icon: Mic, group: 'Create', view: VoiceWorkspace },
  { name: 'Images', icon: Image, group: 'Create', view: ImagesWorkspace },
  { name: 'Animation', icon: Box, group: 'Create', view: AnimationWorkspace },
  { name: 'Production', icon: Clapperboard, group: 'Create', view: ProductionWorkspace },
  { name: 'Thumbnails', icon: LayoutTemplate, group: 'Create', view: ThumbnailsWorkspace },
  { name: 'Library', icon: Library, group: 'Create', view: LibraryWorkspace },
  { name: 'SEO', icon: Search, group: 'Channel', view: SeoWorkspace },
  { name: 'Compliance', icon: ShieldCheck, group: 'Channel', view: ComplianceWorkspace },
  { name: 'Publishing', icon: Radio, group: 'Channel', view: PublishingWorkspace },
  { name: 'Platforms', icon: Share2, group: 'Channel', view: PlatformsWorkspace },
  { name: 'Analytics', icon: BarChart3, group: 'Channel', view: AnalyticsWorkspace },
  { name: 'Agents', icon: Bot, group: 'Intelligence', view: AgentsWorkspace },
  { name: 'AI providers', icon: Cpu, group: 'Intelligence', view: ProvidersWorkspace },
  { name: 'Memory', icon: Brain, group: 'Intelligence', view: MemoryWorkspace },
  { name: 'Jobs & system', icon: Server, group: 'System', view: SystemWorkspace },
  { name: 'Storage', icon: HardDrive, group: 'System', view: StorageWorkspace },
  { name: 'Readiness', icon: ClipboardCheck, group: 'System', view: ReadinessWorkspace },
  { name: 'Settings', icon: Settings, group: 'System', view: SettingsWorkspace },
]
export type Go = (name: string) => void
const TITLES: Record<string, string> = { Production: 'Video editor' }

/** Find anything by name. A project result also becomes the project that every page works on. */
function Finder({ go }: { go: Go }) {
  const [q, setQ] = useState(''), [found, setFound] = useState<Row[] | null>(null)
  useEffect(() => {
    if (q.trim().length < 2) { setFound(null); return }
    let live = true
    const t = window.setTimeout(() => api.get<Row[]>(`/api/control/search?q=${encodeURIComponent(q)}`).then(r => live && setFound(r)).catch(() => live && setFound([])), 250)
    return () => { live = false; window.clearTimeout(t) }
  }, [q])
  const pages = q.trim().length > 1 ? sections.filter(s => `${s.name} ${TITLES[s.name] ?? ''}`.toLowerCase().includes(q.trim().toLowerCase())) : []
  const open = (page: string, r?: Row) => { if (r?.kind === 'Project') sessionStorage.setItem('ytai.project', String(r.id)); if (r?.kind === 'Workflow') sessionStorage.setItem('ytai.workflow', String(r.id)); setQ(''); go(page) }
  return <div className="finder"><input type="search" aria-label="Search the studio" placeholder="Search" value={q} onChange={e => setQ(e.target.value)} onKeyDown={e => { if (e.key === 'Escape') setQ('') }} />
    {found && <div className="popover">{pages.map(p => <button key={p.name} onClick={() => open(p.name)}><b>{TITLES[p.name] ?? p.name}</b><small>Page</small></button>)}{found.map(r => <button key={`${r.kind}${r.id}`} onClick={() => open(r.page, r)}><b>{r.title}</b><small>{r.kind} #{r.id}</small></button>)}{!found.length && !pages.length && <Empty>Nothing found.</Empty>}</div>}</div>
}

function Notices({ go }: { go: Go }) {
  const n = useGet<Row>('/api/control/notifications', () => 15000), [open, setOpen] = useState(false)
  return <div className="finder"><button className="icon-button" aria-label={`Notifications, ${n.data?.unread ?? 0} unread`} aria-expanded={open} onClick={() => setOpen(!open)}><Bell size={18} />{n.data?.unread > 0 && <span className="nav-count">{n.data!.unread}</span>}</button>
    {open && <div className="popover right"><div className="stage-actions"><button className="text-button" onClick={async () => { await api.post('/api/control/notifications/read'); n.reload() }}>Mark all as read</button><button className="text-button" onClick={async () => { await api.del('/api/control/notifications'); n.reload() }}>Remove read ones</button></div>{n.data?.items.slice(0, 30).map((x: Row) => <button key={x.id} className={x.read ? 'read' : ''} onClick={async () => { setOpen(false); if (!x.read) { await api.post(`/api/control/notifications/read?notification_id=${x.id}`); n.reload() } if (x.page) go(x.page) }}><b>{x.title}</b><small>{x.body} {when(x.created_at)}</small></button>)}{!n.data?.items.length && <Empty>No notifications.</Empty>}</div>}</div>
}

const fromHash = () => {
  // Google returns to /?youtube=... after sign-in.
  if (new URLSearchParams(location.search).has('youtube')) return 'Publishing'
  const h = decodeURIComponent(location.hash.slice(1))
  return sections.some(s => s.name === h) ? h : 'Dashboard'
}

function Login({ onDone }: { onDone: () => void }) {
  const [key, setKey] = useState('')
  const act = useAction()
  return <main className="login"><form className="panel" onSubmit={async e => { e.preventDefault(); if (await act.run(() => api.post('/api/auth/login', { key }))) onDone() }}>
    <h1>YouTube AI Studio</h1><p className="limitation">Enter the owner key that is set as YTAI_OWNER_API_KEY in the .env file.</p>
    <Field name="Owner key"><input type="password" value={key} onChange={e => setKey(e.target.value)} autoComplete="current-password" autoFocus /></Field>
    <Feedback act={act} /><button className="primary-button" disabled={act.busy || !key}>Sign in</button>
  </form></main>
}

export default function App() {
  const [active, setActive] = useState(fromHash)
  const [menuOpen, setMenuOpen] = useState(false)
  const auth = useGet<Row>('/api/auth/status')
  const locked = !!auth.data?.required && !auth.data?.authenticated
  const health = useGet<Row>(auth.data && !locked ? '/api/dashboard/summary' : null, () => 5000)
  const channels = useGet<Row[]>(auth.data && !locked ? '/api/publishing/channels' : null)

  useEffect(() => {
    const move = () => setActive(fromHash())
    const out = () => auth.reload()
    window.addEventListener('hashchange', move); window.addEventListener('ytai:signed-out', out)
    return () => { window.removeEventListener('hashchange', move); window.removeEventListener('ytai:signed-out', out) }
  }, [auth.reload])
  const go: Go = useCallback(name => {
    if (location.search) history.replaceState(null, '', location.pathname)
    location.hash = encodeURIComponent(name); setActive(name); setMenuOpen(false); window.scrollTo(0, 0)
  }, [])

  if (locked) return <Login onDone={() => auth.reload()} />
  if (!auth.data && !auth.error) return null // sign-in state is not known yet
  const offline = !!(auth.error || health.error)
  const status = offline ? 'offline' : health.data ? 'online' : 'checking'
  const section = sections.find(s => s.name === active) ?? sections[0]
  const channel = channels.data?.find(c => c.connected)
  const attention = (health.data?.workflows_waiting ?? 0) + (health.data?.workflows_blocked ?? 0)
  const View = section.view as (p: { go: Go }) => JSX.Element

  return <div className="app-shell">
    <aside className={`sidebar ${menuOpen ? 'open' : ''}`}>
      <div className="brand"><div className="brand-mark"><Sparkles size={20} /></div><div><strong>YouTube AI Studio</strong><span>{health.data ? health.data.system_status : offline ? 'Backend offline' : 'Connecting'}</span></div></div>
      <button className="channel-card" onClick={() => go('Publishing')}><div><strong>{channel?.title || 'No channel connected'}</strong><span>{channel ? 'YouTube connected' : 'Connect under Publishing'}</span></div></button>
      <nav>{['Control', 'Create', 'Channel', 'Intelligence', 'System'].map(group => <div className="nav-group" key={group}><p className="nav-label">{group}</p>
        {sections.filter(s => s.group === group).map(({ name, icon: Icon }) => <button key={name} className={`nav-item ${active === name ? 'active' : ''}`} aria-current={active === name ? 'page' : undefined} onClick={() => go(name)}>
          <Icon size={17} /><span>{TITLES[name] ?? name}</span>
          {name === 'Workflows' && attention > 0 && <span className="nav-count" title="Workflows that need you">{attention}</span>}
          {name === 'Jobs & system' && health.data?.running_jobs > 0 && <span className="nav-count" title="Active jobs">{health.data!.running_jobs}</span>}
        </button>)}
      </div>)}</nav>
    </aside>
    {menuOpen && <div className="scrim" onClick={() => setMenuOpen(false)} />}
    <main className="main">
      <header className="topbar">
        <button className="mobile-menu" aria-label="Menu" onClick={() => setMenuOpen(!menuOpen)}><Menu size={20} /></button>
        <div className="breadcrumbs">{section.group} <span>/</span> <b>{TITLES[active] ?? active}</b></div>
        <div className="top-actions"><Finder go={go} /><Notices go={go} /><span className="updated-label"><span className={`status-dot ${status}`} /> {status === 'online' ? 'Backend connected' : status === 'offline' ? 'Backend offline' : 'Connecting'}</span>
          {auth.data?.required && <button className="text-button" onClick={async () => { await api.post('/api/auth/logout'); auth.reload() }}>Sign out</button>}</div>
      </header>
      {offline && <div className="page-content"><Feedback error={auth.error || health.error} /></div>}
      <View go={go} />
    </main>
  </div>
}
