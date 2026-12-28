import { useEffect, useState } from 'react'
import { Settings, ShieldCheck } from 'lucide-react'

const API = 'http://127.0.0.1:8000'

type Readiness = Record<string, any>

export default function SettingsWorkspace() {
  const [readiness, setReadiness] = useState<Readiness | null>(null)
  const [nicheName, setNicheName] = useState('')
  const [nicheDesc, setNicheDesc] = useState('')
  const [audienceText, setAudienceText] = useState('')
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')

  async function refresh() {
    try {
      const [r1, r2] = await Promise.all([
        fetch(`${API}/api/system/readiness`).then(r => r.json()),
        fetch(`${API}/api/intelligence/niche`).then(r => r.json()),
      ])
      setReadiness(r1)
      setNicheName(r2.name || '')
      setNicheDesc(r2.description || '')
      setAudienceText((r2.target_audience || []).join('\n'))
    } catch (e: any) {
      setError(e.message || 'Could not load system settings')
    }
  }

  useEffect(() => {
    refresh()
  }, [])

  async function saveNiche() {
    setError('')
    setNotice('')
    try {
      const target_audience = audienceText
        .split(/\r?\n/)
        .map(s => s.trim())
        .filter(Boolean)
      const r = await fetch(`${API}/api/intelligence/niche`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: nicheName,
          description: nicheDesc,
          target_audience,
        }),
      })
      const d = await r.json()
      if (!r.ok) throw new Error(d.detail || 'Could not update niche profile')
      setNotice('Niche profile saved.')
    } catch (e: any) {
      setError(e.message)
    }
  }

  const badge = (ok: boolean) => (
    <span className={`status-pill ${ok ? 'success' : 'pending'}`}>{ok ? 'Configured' : 'Not configured'}</span>
  )

  return (
    <div className="page-content subpage">
      <div className="eyebrow"><span className="eyebrow-line" /> SYSTEM &amp; CONFIGURATION</div>
      <div className="subpage-title">
        <div className="subpage-icon"><Settings size={23} /></div>
        <div>
          <h1>Settings &amp; readiness</h1>
          <p>Inspect local runtime dependencies, integration configuration flags, and active niche profile.</p>
        </div>
      </div>

      {error && <div className="error-banner">{error}</div>}
      {notice && <div className="success-banner">{notice}</div>}

      <div className="business-grid">
        <section className="panel">
          <h3>Runtime &amp; integration readiness</h3>
          <p className="limitation">Configure credentials in your local <code>.env</code> file (never stored in Studio Memory).</p>
          {readiness ? (
            <>
              <div className="source-row"><div><b>FFmpeg</b><small>Video encoding &amp; muxing</small></div>{badge(!!readiness.ffmpeg)}</div>
              <div className="source-row"><div><b>FFprobe</b><small>Stream validation before render/upload</small></div>{badge(!!readiness.ffprobe)}</div>
              <div className="source-row"><div><b>Google OAuth client JSON</b><small>GOOGLE_CLIENT_SECRETS_FILE exists on disk</small></div>{badge(!!readiness.youtube_oauth_configured)}</div>
              <div className="source-row"><div><b>OAuth token encryption key</b><small>GOOGLE_TOKEN_ENCRYPTION_KEY (Fernet)</small></div>{badge(!!readiness.token_encryption_configured)}</div>
              <div className="source-row"><div><b>Brave Search API key</b><small>Optional live web research</small></div>{badge(!!readiness.brave_search_configured)}</div>
              <div className="source-row"><div><b>YouTube Data API key</b><small>Optional competitor discovery</small></div>{badge(!!readiness.youtube_api_key_configured)}</div>
              <div className="source-row"><div><b>Storage directory</b><small>{readiness.storage_directory}</small></div><span className="status-pill success">Local</span></div>
              <div className="source-row"><div><b>Owner API auth</b><small>Set YTAI_OWNER_API_KEY in .env to require Bearer/X-API-Key</small></div>{badge(!!readiness.auth_enabled)}</div>
              <div className="source-row"><div><b>CSRF Origin check</b><small>Blocks untrusted cross-origin mutations</small></div>{badge(!!readiness.csrf_origin_check)}</div>
              <div className="source-row"><div><b>Database schema version</b><small>{readiness.migrations_applied ?? 0} tracked migration(s) applied</small></div><span className="status-pill success">{readiness.schema_version || 'unversioned'}</span></div>
              <div className="source-row"><div><b>Durable job queue</b><small>SQLite-backed jobs with startup recovery &amp; retries</small></div>{badge(!!readiness.durable_job_queue)}</div>
              <div className="source-row"><div><b>Whisper CLI</b><small>Optional local speech-to-SRT subtitle sync</small></div>{badge(!!readiness.whisper_available)}</div>
              <div className="source-row"><div><b>Agent runtime mode</b><small>{readiness.agent_execution}</small></div><span className={`status-pill ${readiness.agent_provider?.configured ? 'success' : 'pending'}`}>{readiness.specialized_agent_contracts} contracts</span></div>
            </>
          ) : (
            <p className="limitation">Loading readiness…</p>
          )}
        </section>

        <section className="panel">
          <h3>Active niche profile</h3>
          <p className="limitation">Used by Research and Idea Intelligence. Switching away from military history enables niche-aware idea generation.</p>
          <div className="intel-form">
            <label>Niche name</label>
            <input value={nicheName} onChange={e => setNicheName(e.target.value)} placeholder="e.g. US military history and operations" />
            <label>Description</label>
            <textarea rows={3} value={nicheDesc} onChange={e => setNicheDesc(e.target.value)} />
            <label>Target audience (one segment per line)</label>
            <textarea rows={4} value={audienceText} onChange={e => setAudienceText(e.target.value)} />
            <button className="primary-button" disabled={nicheName.trim().length < 2} onClick={saveNiche}>
              Save niche profile
            </button>
          </div>
        </section>
      </div>

      <section className="panel" style={{ marginTop: 14 }}>
        <div className="activity-note" style={{ marginTop: 0 }}>
          <ShieldCheck size={18} />
          <span><b>Security notice:</b> This release binds to loopback (<code>127.0.0.1</code>) and does not yet include user authentication or CSRF protection. Do not expose ports <code>8000</code> or <code>5173</code> to a LAN or public network.</span>
        </div>
      </section>
    </div>
  )
}
