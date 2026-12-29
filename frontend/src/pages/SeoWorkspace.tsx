import { useEffect, useState } from 'react'
import { Search } from 'lucide-react'
import { api } from '../api'
import { AgentAction, Empty, Feedback, Field, Page, Panel, Pill, ProjectPicker, useAction, useGet, useProject } from '../ui'
import type { Row } from '../ui'

export default function SeoWorkspace() {
  const { id, setId, projects } = useProject(), packs = useGet<Row[]>(id ? `/api/content/projects/${id}/seo` : null), act = useAction(), [r, setR] = useState<Row | null>(null), [f, setF] = useState({ title: '', description: '', tags: '', thumbnail_text: '' })
  const use = (p: Row, title = p.title) => { setF(x => ({ ...x, title, description: p.description, tags: p.tags.join(', ') })); setR(null) }
  useEffect(() => { setR(null); if (packs.data?.[0]) use(packs.data[0]) }, [packs.data])
  const field = (k: keyof typeof f, name: string, long = false) => <Field name={name} wide={long || k === 'title'}>{long ? <textarea rows={8} value={f[k]} onChange={e => setF({ ...f, [k]: e.target.value })} /> : <input value={f[k]} onChange={e => setF({ ...f, [k]: e.target.value })} />}</Field>
  return <Page icon={<Search size={23} />} title="SEO studio" intro="Write titles and descriptions that match the video, then check them.">
    <Panel title="Project"><div className="form"><ProjectPicker value={id} projects={projects} onChange={setId} /></div>{id && <div className="two"><AgentAction agent="scriptwriter" onDone={() => packs.reload()} input={() => ({ task: 'seo', project_id: id })}>Write title, description and tags</AgentAction><AgentAction agent="seo_specialist" show onDone={() => packs.reload()} input={() => ({ project_id: id })}>Review intent and suggest title concepts</AgentAction></div>}</Panel>
    {id && <Panel title="Check" intro="The text here is a working copy. Publishing uses the saved versions below."><div className="form">{field('title', `Title (${f.title.length} of 100)`)}{field('description', `Description (${f.description.length} of 5,000)`, true)}{field('tags', 'Tags, separated by commas')}{field('thumbnail_text', 'Words on the thumbnail')}</div><button className="primary-button" disabled={act.busy || !f.title.trim()} onClick={() => act.run(async () => setR(await api.post('/api/growth/seo/report', { ...f, project_id: id, tags: f.tags.split(',').map(t => t.trim()).filter(Boolean) })))}>Check quality</button><Feedback act={act} />
      {r && <><Empty>{r.passed} of {r.total} checks passed. {r.note}</Empty>{r.checks.map((c: Row) => <div className="source-row" key={c.area}><div><b>{c.area}</b><small>{c.detail} {c.fix}</small></div><Pill status={c.ok ? 'completed' : 'pending'} text={c.ok ? 'Good' : 'Improve'} /></div>)}</>}</Panel>}
    {id && <Panel title="Saved versions">{packs.data?.length ? packs.data.map(p => <div className="finding-row" key={p.id}><b>{p.title}</b><p style={{ whiteSpace: 'pre-wrap' }}>{p.description}</p><small>{p.tags.join(', ')}</small><div className="stage-actions">{(p.title_options?.length ? p.title_options : [p.title]).map((t: string) => <button className="secondary-button" key={t} onClick={() => { use(p, t); window.scrollTo(0, 0) }}>Check “{t}”</button>)}</div></div>) : <Empty>{packs.error || 'Nothing written yet.'}</Empty>}</Panel>}</Page>
}
