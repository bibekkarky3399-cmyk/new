import { useEffect, useState } from 'react'
import { FileText, Plus, Save, Trash2 } from 'lucide-react'

const API = 'http://127.0.0.1:8000'

type Scene = {
  id: string
  title: string
  asset_id: number | null
  duration: number
  narration: string
  transition: 'cut' | 'fade'
  approved: boolean
}

type ProdProject = {
  id: number
  title: string
  format: string
  duration_type: string
  script: string
  timeline: {
    scenes?: Scene[]
    script_approved?: boolean
    subtitles_enabled?: boolean
    subtitle_style?: 'documentary' | 'clean'
    narration_path?: string | null
    narration_approved?: boolean
    music_path?: string | null
    music_approved?: boolean
    music_volume?: number
    fps?: number
    crf?: number
  }
  status: string
}

export default function ScriptsWorkspace() {
  const [projects, setProjects] = useState<ProdProject[]>([])
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [project, setProject] = useState<ProdProject | null>(null)
  const [scriptText, setScriptText] = useState('')
  const [scriptApproved, setScriptApproved] = useState(false)
  const [scenes, setScenes] = useState<Scene[]>([])
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function refresh() {
    try {
      const r = await fetch(`${API}/api/production/projects`)
      if (!r.ok) throw new Error('Could not load projects')
      const data: ProdProject[] = await r.json()
      setProjects(data)
      if (data.length && !selectedId) {
        selectProject(data[0])
      } else if (selectedId) {
        const fresh = data.find(p => p.id === selectedId)
        if (fresh) selectProject(fresh)
      }
    } catch (e: any) {
      setError(e.message || 'Backend unavailable')
    }
  }

  function selectProject(p: ProdProject) {
    setSelectedId(p.id)
    setProject(p)
    setScriptText(p.script || '')
    setScriptApproved(!!p.timeline?.script_approved)
    setScenes(p.timeline?.scenes || [])
    setNotice('')
    setError('')
  }

  useEffect(() => {
    refresh()
  }, [])

  function addScene() {
    const nextIdx = scenes.length + 1
    setScenes(prev => [
      ...prev,
      {
        id: `scene-${Date.now()}-${nextIdx}`,
        title: `Scene ${nextIdx}`,
        asset_id: null,
        duration: 15,
        narration: '',
        transition: 'cut',
        approved: false,
      },
    ])
  }

  function updateScene(idx: number, key: keyof Scene, val: any) {
    setScenes(prev => prev.map((s, i) => (i === idx ? { ...s, [key]: val } : s)))
  }

  function removeScene(idx: number) {
    setScenes(prev => prev.filter((_, i) => i !== idx))
  }

  async function saveScript() {
    if (!project) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const body = {
        ...project.timeline,
        scenes,
        script: scriptText,
        script_approved: scriptApproved,
        subtitles_enabled: project.timeline?.subtitles_enabled ?? true,
        subtitle_style: project.timeline?.subtitle_style ?? 'documentary',
        fps: project.timeline?.fps ?? 30,
        crf: project.timeline?.crf ?? 23,
      }
      const r = await fetch(`${API}/api/production/projects/${project.id}/timeline`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      })
      const d = await r.json()
      if (!r.ok) throw new Error(d.detail || 'Could not save script')
      setProject(d)
      setProjects(prev => prev.map(p => (p.id === d.id ? d : p)))
      setNotice('Script and scene outline saved to project timeline.')
    } catch (e: any) {
      setError(e.message || 'Save failed')
    } finally {
      setBusy(false)
    }
  }

  const wordCount = scriptText.trim() ? scriptText.trim().split(/\s+/).length : 0
  const estMinutes = (wordCount / 145).toFixed(1)

  return (
    <div className="page-content subpage">
      <div className="eyebrow"><span className="eyebrow-line" /> EDITORIAL SCRIPT STUDIO</div>
      <div className="subpage-title">
        <div className="subpage-icon"><FileText size={23} /></div>
        <div>
          <h1>Scripts &amp; scene outline</h1>
          <p>Draft, review, and approve documentary scripts synced directly with Production timelines.</p>
        </div>
      </div>

      {error && <div className="error-banner">{error}</div>}
      {notice && <div className="success-banner">{notice}</div>}

      <div className="production-grid">
        <section className="panel">
          <h3>Projects</h3>
          <div className="project-picker">
            {projects.length === 0 ? (
              <p className="limitation">No production projects yet. Create one or load demo projects in Production.</p>
            ) : (
              projects.map(p => (
                <button
                  key={p.id}
                  className={selectedId === p.id ? 'selected' : ''}
                  onClick={() => selectProject(p)}
                >
                  <b>{p.title}</b>
                  <small>{p.format} · {p.duration_type.replace('_', ' ')} · {p.timeline?.script_approved ? 'script approved' : 'draft'}</small>
                </button>
              ))
            )}
          </div>
          {project && (
            <div className="monet-status">
              <b>{wordCount} words · ~{estMinutes} min narration</b>
              <p>Estimated at 145 words/minute documentary pacing. Verify factual claims before approving.</p>
            </div>
          )}
        </section>

        <section className="panel">
          <div className="panel-heading">
            <div>
              <h3>{project ? project.title : 'Select a project'}</h3>
              <p>Changes persist to the project used by the FFmpeg Production engine.</p>
            </div>
            <button className="primary-button" disabled={!project || busy} onClick={saveScript}>
              <Save size={15} /> {busy ? 'Saving…' : 'Save script'}
            </button>
          </div>
          {project ? (
            <div className="approved-script-editor">
              <label>Documentary narration script</label>
              <textarea
                rows={10}
                value={scriptText}
                onChange={e => {
                  setScriptText(e.target.value)
                  setScriptApproved(false)
                }}
                placeholder="Write or paste the researched documentary script..."
              />
              <label className="script-approval">
                <input
                  type="checkbox"
                  checked={scriptApproved}
                  onChange={e => setScriptApproved(e.target.checked)}
                />
                I have fact-checked and approved this script for production
              </label>
            </div>
          ) : (
            <p className="limitation">Choose a project from the list to edit its script.</p>
          )}
        </section>
      </div>

      {project && (
        <section className="panel" style={{ marginTop: 14 }}>
          <div className="panel-heading">
            <div>
              <h3>Scene-by-scene narration outline ({scenes.length})</h3>
              <p>Each scene narration drives the generated SRT subtitles during rendering.</p>
            </div>
            <button className="secondary-button" onClick={addScene} style={{ margin: 0 }}>
              <Plus size={14} /> Add scene
            </button>
          </div>
          {scenes.length === 0 ? (
            <p className="limitation">No scenes yet. Click Add scene to plan the visual and narration sequence.</p>
          ) : (
            <div className="scene-list">
              {scenes.map((s, idx) => (
                <div className="scene-row" key={s.id}>
                  <div className="scene-number">{String(idx + 1).padStart(2, '0')}</div>
                  <div className="scene-fields">
                    <input value={s.title} onChange={e => updateScene(idx, 'title', e.target.value)} placeholder="Scene title" />
                    <input type="number" min="0.5" max="600" value={s.duration} onChange={e => updateScene(idx, 'duration', Number(e.target.value))} />
                    <select value={s.transition || 'cut'} onChange={e => updateScene(idx, 'transition', e.target.value)}>
                      <option value="cut">Cut</option>
                      <option value="fade">Fade</option>
                    </select>
                    <button className="asset-approve" onClick={() => removeScene(idx)} style={{ marginTop: 0 }}>
                      <Trash2 size={12} /> Remove
                    </button>
                    <textarea
                      value={s.narration || ''}
                      onChange={e => updateScene(idx, 'narration', e.target.value)}
                      placeholder="Narration / subtitle cue for this scene"
                    />
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      )}
    </div>
  )
}
