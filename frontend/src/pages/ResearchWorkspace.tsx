import { useCallback, useState } from 'react'
import { FolderSearch } from 'lucide-react'
import { api } from '../api'
import { AgentAction, Check, Empty, Feedback, Field, Link, Page, Panel, Pill, Tabs, isoDay, label, lines, num, useAction, useGet, when } from '../ui'
import type { Row } from '../ui'

function Report({ id, onDeleted }: { id: number; onDeleted: () => void }) {
  const { data: r, error, reload } = useGet<Row>(`/api/intelligence/research/reports/${id}`)
  const act = useAction()
  if (!r) return <Panel>{error ? <Feedback error={error} /> : <Empty>Loading…</Empty>}</Panel>
  const s = r.synthesis ?? {}, source = (n: number) => r.sources.find((x: Row) => x.id === n)
  return <Panel title={`Report #${r.id}: ${r.topic}`} intro={`${r.retrieved_source_count} of ${r.source_count} sources could be read`} actions={<button className="danger-button" onClick={async () => { if (confirm('Delete this report and its sources?') && await act.run(() => api.del(`/api/intelligence/research/reports/${id}`))) onDeleted() }}>Delete</button>}>
    <Feedback act={act} />
    {s.findings ? <>
      <p>{s.summary}</p>
      <h4>Findings, each with a quote found word for word in its source</h4>
      {s.findings.map((f: Row, i: number) => <div className="finding-row" key={i}><p>{f.statement}</p><p className="muted">“{f.quote}”</p><Link href={source(f.source_id)?.url}>{source(f.source_id)?.title || 'Source'}</Link></div>)}
      {s.dropped_unverified_findings > 0 && <Empty>Removed because the quote was not in the source: {s.dropped_unverified_findings}.</Empty>}
      <h4>Conflicting information</h4>
      {s.conflicts?.length ? s.conflicts.map((c: Row, i: number) => <div className="finding-row" key={i}><p>{c.description}</p>{c.source_ids.map((n: number) => <div key={n}><Link href={source(n)?.url}>{source(n)?.title}</Link></div>)}</div>) : <Empty>The sources that were read do not contradict each other.</Empty>}
      {s.open_questions?.length > 0 && <><h4>Open questions</h4><ul className="data">{s.open_questions.map((q: string) => <li key={q}>{q}</li>)}</ul></>}
    </> : <>
      <Empty>Sources are collected but not analysed yet. The researcher reads them and extracts quoted findings and conflicts.</Empty>
      {r.findings.slice(0, 12).map((f: Row, i: number) => <div className="finding-row" key={i}><b>Unverified extract</b><p>{f.claim_candidate}</p><Link href={f.source_url}>Open source</Link></div>)}
    </>}
    <AgentAction agent="investigative_researcher" input={() => ({ topic: r.topic, research_question: r.question, report_id: r.id })} disabled={!r.retrieved_source_count} onDone={reload}>{s.findings ? 'Analyse again' : 'Analyse these sources'}</AgentAction>
    <details open><summary>Source register ({r.sources.length})</summary>{r.sources.map((x: Row) => <div className="source-row" key={x.id}><div><b>{x.title}</b><small>{x.publisher} · {label(x.authority_level)} · {label(x.retrieval_status)}</small></div><Link href={x.url}>Open source</Link></div>)}</details>
    {r.limitations.map((x: string) => <p className="limitation" key={x}>{x}</p>)}
  </Panel>
}

function Trends() {
  const [query, setQuery] = useState(''), [found, setFound] = useState<Row | null>(null)
  const [o, setO] = useState({ topic: '', source: 'Google Trends export', period: isoDay().slice(0, 7), value: '' })
  const act = useAction(), save = useAction()
  const seen = useGet<Row[]>('/api/intelligence/trends/observations'), kept = useGet<Row[]>('/api/intelligence/competitors'), niche = useGet<Row>('/api/intelligence/niche')
  const videos = found?.competing_videos
  return <>
    <Panel title="Assess topics" intro="The trend analyst compares measured page views, competing videos and your own observations. It marks interest as unknown when nothing was measured.">
      <AgentAction agent="trend_analyst" primary show disabled={!niche.data} input={() => ({ niche: niche.data!.name, topic: query })}>Assess {query ? `“${query}”` : 'topics for my niche'}</AgentAction>
    </Panel>
    <Panel title="Competing videos" intro="Needs a YouTube Data API key. Results show competition, not search volume.">
      <form className="form" onSubmit={async e => { e.preventDefault(); const r = await act.run(() => api.get(`/api/intelligence/trends/discover?query=${encodeURIComponent(query)}`)); if (r) setFound(r) }}>
        <Field name="Topic"><input value={query} onChange={e => setQuery(e.target.value)} /></Field><button className="secondary-button" disabled={act.busy || query.trim().length < 2}>{act.busy ? 'Searching…' : 'Search YouTube'}</button>
      </form><Feedback act={act} />
      {videos && !videos.items?.length && <Empty>{videos.message || `No results (${label(videos.status)}).`}</Empty>}
      {videos?.items?.map((v: Row) => <div className="source-row" key={v.url}><div><b>{v.title}</b><small>{v.channel} · {v.published_at} · {num(v.view_count, 0)} views</small></div><div className="stage-actions"><Link href={v.url}>Watch</Link><button className="secondary-button" onClick={async () => { await act.run(() => api.post('/api/intelligence/competitors/import', { video_title: v.title, channel_title: v.channel, video_url: v.url, published_at: v.published_at || '', view_count: v.view_count, source: 'youtube_api' }), 'Saved for comparison.'); kept.reload() }}>Keep</button></div></div>)}
      {!!kept.data?.length && <details><summary>Kept videos ({kept.data.length})</summary>{kept.data.map(v => <div className="source-row" key={v.id}><div><b>{v.video_title}</b><small>{v.channel_title} · {num(v.view_count, 0)} views</small></div><Link href={v.video_url}>Watch</Link></div>)}</details>}
    </Panel>
    <Panel title="Record a demand observation" intro="For figures you read elsewhere, such as a Google Trends export.">
      <form className="form" onSubmit={async e => { e.preventDefault(); if (await save.run(() => api.post('/api/intelligence/trends/observations', { ...o, signal_type: 'interest_index', value: o.value === '' ? null : Number(o.value), notes: 'Entered by the owner.' }), 'Observation saved.')) { setO({ ...o, value: '' }); seen.reload() } }}>
        <Field name="Topic"><input value={o.topic} onChange={e => setO({ ...o, topic: e.target.value })} /></Field><Field name="Source"><input value={o.source} onChange={e => setO({ ...o, source: e.target.value })} /></Field>
        <Field name="Period"><input value={o.period} onChange={e => setO({ ...o, period: e.target.value })} /></Field><Field name="Value"><input type="number" step="any" value={o.value} onChange={e => setO({ ...o, value: e.target.value })} /></Field>
        <button className="secondary-button" disabled={save.busy || !o.topic.trim() || !o.period.trim()}>Save</button>
      </form><Feedback act={save} />
      {seen.data?.slice(0, 20).map(x => <div className="source-row" key={x.id}><div><b>{x.topic}: {x.value ?? 'no value'}</b><small>{x.source} · {x.period}</small></div><small>{when(x.created_at)}</small></div>)}
    </Panel>
  </>
}

export default function ResearchWorkspace() {
  const [tab, setTab] = useState('Research'), [topic, setTopic] = useState(''), [question, setQuestion] = useState(''), [urls, setUrls] = useState(''), [starters, setStarters] = useState(false), [open, setOpen] = useState<number | null>(null)
  const reports = useGet<Row[]>('/api/intelligence/research/reports'), ready = useGet<Row>('/api/system/readiness')
  const act = useAction()
  const done = useCallback((run: Row) => { reports.reload(); api.get(`/api/orchestrator/agents/runs/${run.id}`).then(r => setOpen(r.output.report_id)).catch(() => {}) }, [reports.reload])
  return <Page icon={<FolderSearch size={23} />} title="Research" intro="Collect sources, extract quoted findings and see where sources disagree.">
    <Tabs tabs={['Research', 'Trends and competition']} value={tab} onChange={setTab} />
    {tab !== 'Research' ? <Trends /> : <>
      <Panel title="New research">
        {ready.data && !ready.data.brave_search_configured && <Empty>No web search key is set, so open encyclopedia search and your own links are used. Add BRAVE_SEARCH_API_KEY to .env for full web search.</Empty>}
        <div className="form">
          <Field name="Topic" wide><input value={topic} onChange={e => setTopic(e.target.value)} placeholder="What should be researched?" /></Field>
          <Field name="Question to answer" wide><textarea value={question} onChange={e => setQuestion(e.target.value)} /></Field>
          <Field name="Your own source links, one per line" wide><textarea value={urls} onChange={e => setUrls(e.target.value)} placeholder="https://" /></Field>
        </div>
        <AgentAction agent="investigative_researcher" primary disabled={topic.trim().length < 3} onDone={done} input={() => ({ topic, research_question: question, source_urls: lines(urls) })}>Research with AI</AgentAction>
        <details><summary>Collect sources without AI</summary>
          <Check checked={starters} onChange={setStarters}>Also list the official military archives as starting points</Check>
          <button className="secondary-button" disabled={act.busy || topic.trim().length < 3} onClick={async () => { const r = await act.run(() => api.post('/api/intelligence/research', { topic, research_question: question, source_urls: lines(urls), include_starter_sources: starters, search_web: true }), 'Sources collected.'); if (r) { reports.reload(); setOpen(r.id) } }}>{act.busy ? 'Collecting…' : 'Collect sources'}</button><Feedback act={act} />
        </details>
      </Panel>
      {open && <Report key={open} id={open} onDeleted={() => { setOpen(null); reports.reload() }} />}
      <Panel title="Research history">{reports.data?.length ? reports.data.map(r => <div className="source-row" key={r.id}><div><b>#{r.id} {r.topic}</b><small>{r.source_count} sources · {when(r.created_at)}</small></div><div className="stage-actions"><Pill status={r.status} /><button className="secondary-button" onClick={() => setOpen(r.id)}>Open</button></div></div>) : <Empty>{reports.error || 'No research yet.'}</Empty>}</Panel>
    </>}
  </Page>
}
