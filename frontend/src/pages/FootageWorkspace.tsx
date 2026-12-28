import { useEffect, useState } from 'react'
import { Film, Trash2 } from 'lucide-react'

const API = 'http://127.0.0.1:8000'

type MediaAsset = {
  id: number
  name: string
  path: string
  media_type: string
  duration: number | null
  rights_status: string
  rights_basis: string
  source_url: string
  attribution: string
  approved: boolean
}

export default function FootageWorkspace() {
  const [assets, setAssets] = useState<MediaAsset[]>([])
  const [filterType, setFilterType] = useState('all')
  const [filterRights, setFilterRights] = useState('all')
  const [query, setQuery] = useState('')
  const [name, setName] = useState('')
  const [path, setPath] = useState('')
  const [mediaType, setMediaType] = useState('video')
  const [rightsStatus, setRightsStatus] = useState('public_domain')
  const [rightsBasis, setRightsBasis] = useState('')
  const [sourceUrl, setSourceUrl] = useState('')
  const [attribution, setAttribution] = useState('')
  const [approved, setApproved] = useState(false)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')

  async function refresh() {
    try {
      const r = await fetch(`${API}/api/production/assets`)
      if (!r.ok) throw new Error('Could not load media library')
      setAssets(await r.json())
    } catch (e: any) {
      setError(e.message || 'Backend unavailable')
    }
  }

  useEffect(() => {
    refresh()
  }, [])

  async function registerAsset() {
    setError('')
    setNotice('')
    try {
      const r = await fetch(`${API}/api/production/assets`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name,
          path,
          media_type: mediaType,
          rights_status: rightsStatus,
          rights_basis: rightsBasis,
          source_url: sourceUrl,
          attribution,
          approved,
        }),
      })
      const d = await r.json()
      if (!r.ok) throw new Error(d.detail || 'Could not register asset')
      setNotice(approved ? 'Asset registered and approved.' : 'Asset registered as unapproved pending rights verification.')
      setName('')
      setPath('')
      setSourceUrl('')
      setAttribution('')
      setApproved(false)
      refresh()
    } catch (e: any) {
      setError(e.message)
    }
  }

  async function approveAsset(id: number) {
    if (!rightsBasis.trim()) {
      setError('Enter a specific rights basis in the registration form above before approving.')
      return
    }
    setError('')
    try {
      const r = await fetch(`${API}/api/production/assets/${id}/approve`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ rights_status: rightsStatus, rights_basis: rightsBasis }),
      })
      const d = await r.json()
      if (!r.ok) throw new Error(d.detail || 'Approval failed')
      setNotice(`Asset #${id} approved.`)
      refresh()
    } catch (e: any) {
      setError(e.message)
    }
  }

  async function removeAsset(id: number) {
    if (!window.confirm('Remove this media asset record from the library? (The local file on disk is kept.)')) return
    setError('')
    try {
      const r = await fetch(`${API}/api/production/assets/${id}`, { method: 'DELETE' })
      const d = await r.json()
      if (!r.ok) throw new Error(d.detail || 'Delete failed')
      setNotice(`Asset #${id} removed from library.`)
      refresh()
    } catch (e: any) {
      setError(e.message)
    }
  }

  const filtered = assets.filter(a => {
    if (filterType !== 'all' && a.media_type !== filterType) return false
    if (filterRights !== 'all' && a.rights_status !== filterRights) return false
    if (query.trim() && !`${a.name} ${a.path} ${a.source_url} ${a.rights_basis}`.toLowerCase().includes(query.trim().toLowerCase())) {
      return false
    }
    return true
  })

  return (
    <div className="page-content subpage">
      <div className="eyebrow"><span className="eyebrow-line" /> ARCHIVE &amp; RIGHTS LIBRARY</div>
      <div className="subpage-title">
        <div className="subpage-icon"><Film size={23} /></div>
        <div>
          <h1>Footage &amp; media rights</h1>
          <p>Catalogue archival footage, audio, and images with asset-level provenance and reuse clearance.</p>
        </div>
      </div>

      {error && <div className="error-banner">{error}</div>}
      {notice && <div className="success-banner">{notice}</div>}

      <section className="panel" style={{ marginBottom: 14 }}>
        <h3>Register local media asset</h3>
        <p className="limitation">Files must live inside the configured <code>storage/</code> directory.</p>
        <div className="publish-form">
          <label>Asset name<input value={name} onChange={e => setName(e.target.value)} placeholder="e.g. NARA Archival Clip 01" /></label>
          <label>Local file path inside storage/<input value={path} onChange={e => setPath(e.target.value)} placeholder="C:\\YouTubeAIStudio\\storage\\media\\clip.mp4" /></label>
          <label>Source URL (optional)<input value={sourceUrl} onChange={e => setSourceUrl(e.target.value)} placeholder="https://www.archives.gov/..." /></label>
          <label>Media type
            <select value={mediaType} onChange={e => setMediaType(e.target.value)}>
              <option value="video">Video</option>
              <option value="audio">Audio</option>
              <option value="image">Image</option>
            </select>
          </label>
          <label>Rights status
            <select value={rightsStatus} onChange={e => setRightsStatus(e.target.value)}>
              <option value="public_domain">Public domain (verified)</option>
              <option value="licensed">Licensed</option>
              <option value="permission_granted">Permission granted</option>
              <option value="fair_use_review">Fair use — review required</option>
              <option value="unverified">Unverified</option>
            </select>
          </label>
          <label>Rights basis / license reference<input value={rightsBasis} onChange={e => setRightsBasis(e.target.value)} placeholder="Public domain record ID or license reference" /></label>
          <label>Attribution line (optional)<input value={attribution} onChange={e => setAttribution(e.target.value)} placeholder="Credit text carried into .rights.json sidecar" /></label>
        </div>
        <label className="script-approval">
          <input type="checkbox" checked={approved} onChange={e => setApproved(e.target.checked)} />
          I verified reuse rights and approve this asset for production rendering
        </label>
        <button className="primary-button" disabled={!name.trim() || !path.trim()} onClick={registerAsset}>
          Register asset
        </button>
      </section>

      <section className="panel">
        <div className="panel-heading">
          <div>
            <h3>Catalogued assets ({filtered.length} / {assets.length})</h3>
            <p>Filter by media type, rights clearance, or keyword.</p>
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <input value={query} onChange={e => setQuery(e.target.value)} placeholder="Search assets…" style={{ padding: '7px 10px', borderRadius: 7, border: '1px solid #2a3952', background: '#0d1728', color: '#e9effa', fontSize: 11 }} />
            <select value={filterType} onChange={e => setFilterType(e.target.value)} style={{ padding: '7px 10px', borderRadius: 7, border: '1px solid #2a3952', background: '#0d1728', color: '#e9effa', fontSize: 11 }}>
              <option value="all">All types</option>
              <option value="video">Video</option>
              <option value="audio">Audio</option>
              <option value="image">Image</option>
            </select>
            <select value={filterRights} onChange={e => setFilterRights(e.target.value)} style={{ padding: '7px 10px', borderRadius: 7, border: '1px solid #2a3952', background: '#0d1728', color: '#e9effa', fontSize: 11 }}>
              <option value="all">All rights</option>
              <option value="public_domain">Public domain</option>
              <option value="licensed">Licensed</option>
              <option value="permission_granted">Permission granted</option>
              <option value="fair_use_review">Fair use review</option>
              <option value="unverified">Unverified</option>
            </select>
          </div>
        </div>

        {filtered.length === 0 ? (
          <p className="limitation">No matching assets. Register local media above or load demo projects in Production.</p>
        ) : (
          filtered.map(a => (
            <div className="source-row" key={a.id}>
              <div>
                <b>{a.name} · {a.media_type}</b>
                <small>{a.rights_status} · {a.approved ? 'approved' : 'not approved'}{a.duration ? ` · ${a.duration.toFixed(1)}s` : ''}</small>
                <small>{a.rights_basis || 'No rights basis recorded'}</small>
                {a.source_url && <a href={a.source_url} target="_blank" rel="noreferrer">Open source provenance ↗</a>}
              </div>
              <div className="stage-actions">
                {!a.approved && (
                  <button className="secondary-button" style={{ margin: 0 }} onClick={() => approveAsset(a.id)}>
                    Approve
                  </button>
                )}
                <button className="asset-approve" style={{ marginTop: 0 }} onClick={() => removeAsset(a.id)}>
                  <Trash2 size={12} />
                </button>
              </div>
            </div>
          ))
        )}
      </section>
    </div>
  )
}
