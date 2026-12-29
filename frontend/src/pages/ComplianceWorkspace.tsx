import { useEffect, useState } from 'react'
import { ShieldCheck } from 'lucide-react'
import { api } from '../api'
import { AgentAction, Check, Empty, Feedback, Field, JobProgress, Link, Meter, Page, Panel, Pick, Pill, ProjectPicker, SettingsForm, Tabs, label, num, useAction, useGet, useProject, when } from '../ui'
import type { Row } from '../ui'

const C = '/api/compliance'
const WORDS: Record<string, string> = { pass: 'Pass', warning: 'Warning', blocked: 'Blocked', needs_review: 'Needs your review' }

function CheckRow({ c, tick }: { c: Row; tick?: { on: boolean; set: (v: boolean) => void } }) {
  return <div className="stage"><div className="source-row"><div><b>{c.name}</b><small>{c.summary}</small></div><div className="stage-actions"><Pill status={c.status} text={WORDS[c.status]} /></div></div>
    {(c.findings?.length > 0 || c.fixes?.length > 0) && <details open={c.status !== 'pass'}><summary>Details</summary><ul className="data">{c.findings.map((f: string, i: number) => <li key={i}>{f}</li>)}{c.fixes.map((f: string, i: number) => <li key={`x${i}`}><b>What to do:</b> {f}</li>)}</ul><Link href={c.policy_url}>Official policy</Link></details>}
    {tick && <Check checked={tick.on} onChange={tick.set}>I read this item and take responsibility for it</Check>}</div>
}

/** The approval of one upload: every open compliance item is confirmed by itself, then the phrase is typed. */
export function UploadApproval({ x, button, busy, onApprove, onChange }: { x: Row; button: string; busy: boolean; onApprove: (body: Row) => void; onChange: () => void }) {
  const report = useGet<Row>(`${C}/uploads/${x.id}`), [ticks, setTicks] = useState<string[]>([]), [phrase, setPhrase] = useState(''), [by, setBy] = useState(''), act = useAction()
  useEffect(() => { if (report.data) setTicks(report.data.acknowledged) }, [report.data])
  useEffect(() => { report.reload() }, [x.error, x.title, x.description])
  const answer = async (v: Row) => { await act.run(() => api.patch(`/api/publishing/uploads/${x.id}`, v)); await report.reload(); onChange() }
  const r = report.data, open = r?.checks.filter((c: Row) => c.id !== 'human_approval' && ['warning', 'needs_review'].includes(c.status)) ?? []
  const left = open.filter((c: Row) => !ticks.includes(c.id)).length, blocked = r?.blocked.length ?? 0
  return <div className="stage-body"><Feedback act={act} error={report.error} />
    <div className="form"><Field name="Does it show realistic altered or AI-made people, places or events?" hint="YouTube shows a label when you answer Yes. It does not reduce reach or income."><select disabled={act.busy} value={x.synthetic_media === null ? '' : String(x.synthetic_media)} onChange={e => e.target.value && answer({ synthetic_media: e.target.value === 'true' })}><option value="">Choose an answer</option><option value="false">No</option><option value="true">Yes</option></select></Field>
      <Field name="Is it made for children?"><select disabled={act.busy} value={String(!!x.made_for_kids)} onChange={e => answer({ made_for_kids: e.target.value === 'true' })}><option value="false">No</option><option value="true">Yes</option></select></Field></div>
    {!r && !report.error && <Empty>Checking the video…</Empty>}
    {r?.checks.filter((c: Row) => c.id !== 'human_approval').map((c: Row) => <CheckRow key={c.id} c={c} tick={open.includes(c) ? { on: ticks.includes(c.id), set: v => setTicks(v ? [...ticks, c.id] : ticks.filter(t => t !== c.id)) } : undefined} />)}
    {r && <button className="text-button" onClick={() => act.run(async () => { report.setData(await api.get(`${C}/uploads/${x.id}?fresh=true`)) }, 'Checked again.')}>Check again</button>}
    {r && (blocked ? <Empty>{blocked} blocked {blocked === 1 ? 'item' : 'items'} must be fixed before you can approve.</Empty> : <form className="approval" onSubmit={e => { e.preventDefault(); onApprove({ confirmation: phrase, approved_by: by.trim(), acknowledged: ticks }) }}>
      <Field name="Your name"><input value={by} onChange={e => setBy(e.target.value)} autoComplete="name" /></Field><Field name={`Type: ${x.required_phrase}`}><input value={phrase} onChange={e => setPhrase(e.target.value)} autoComplete="off" /></Field>
      <button className="primary-button" disabled={busy || left > 0 || phrase !== x.required_phrase || !by.trim()}>{button}</button>{left > 0 && <small>Read and tick {left} more {left === 1 ? 'item' : 'items'} above.</small>}</form>)}
    <Empty>{r?.note}</Empty></div>
}

const FIGURES: [string, string][] = [['subscribers', 'Subscribers'], ['public_watch_hours_365d', 'Qualified public watch hours, 365 days'], ['public_shorts_views_90d', 'Qualified public Shorts views, 90 days'], ['public_uploads_90d', 'Public uploads, 90 days']]
const yesNo: [string, string][] = [['', 'Not checked'], ['true', 'Yes'], ['false', 'No']]
function Tracker() {
  const t = useGet<Row>(`${C}/ypp`), act = useAction(), d = t.data
  const [m, setM] = useState<Row>({ ypp_status: 'unknown', verified_in_studio: false, strikes: '', two_step: '', advanced_features: '', adsense_linked: '', terms_accepted: '' })
  const flag = (v: string) => v === '' ? null : v === 'true'
  const save = () => api.post('/api/publishing/monetization/snapshot', { channel_country: d?.country ?? '', ypp_status: m.ypp_status, verified_in_studio: m.verified_in_studio, ...Object.fromEntries(FIGURES.map(([k]) => [k, Number(m[k] ?? 0)])), strikes: m.strikes === '' ? null : Number(m.strikes), two_step: flag(m.two_step), advanced_features: flag(m.advanced_features), adsense_linked: flag(m.adsense_linked), terms_accepted: flag(m.terms_accepted) })
  if (!d) return <Panel><Empty>{t.error || 'Loading…'}</Empty></Panel>
  return <><Panel title="Where the channel stands" intro={d.has_data ? `${d.figures_source}, ${when(d.captured_at)}. ${d.verified_in_studio ? 'You confirmed these figures in YouTube Studio.' : 'Not confirmed in YouTube Studio yet.'}` : 'No figures yet. Fetch them from YouTube or enter them below.'} actions={<><Pill status={d.accepted || d.ready_to_apply ? 'completed' : 'pending'} text={d.accepted ? 'In the Partner Program' : d.ready_to_apply ? 'Ready to apply' : 'Not eligible yet'} /><button className="secondary-button" disabled={act.busy} onClick={async () => { await act.run(() => api.post(`${C}/ypp/fetch`), 'Figures fetched from YouTube.'); t.reload() }}>Fetch from YouTube</button></>}>
    <Feedback act={act} />{d.source_notes.map((n: string) => <Empty key={n}>{n}</Empty>)}{d.blockers.length > 0 && <><h4>Still missing</h4><ul className="data">{d.blockers.map((b: string) => <li key={b}>{b}</li>)}</ul></>}<Empty>{d.note}</Empty></Panel>
    {d.tiers.map((x: Row) => <Panel key={x.id} title={x.name} intro={x.note} actions={<Pill status={x.available === false ? 'disabled' : x.numbers_met ? 'completed' : 'pending'} text={x.available === false ? `Not offered in ${d.country}` : x.available === null ? 'Availability not known' : x.numbers_met ? 'Numbers reached' : 'Numbers not reached'} />}>
      {[...x.all_of, ...x.one_of].map((g: Row, i: number) => <div key={g.key}>{i === x.all_of.length && x.one_of.length > 1 && <small className="muted">And one of these:</small>}<Meter percent={g.percent} text={`${g.name}: ${g.have === null ? 'no figure' : num(g.have, 0)} of ${num(g.need, 0)}${g.have === null ? '' : g.met ? '. Reached.' : `. ${num(g.remaining, 0)} to go.`}`} /></div>)}</Panel>)}
    <div className="two"><Panel title="Account requirements">{d.account.map((a: Row) => <div className="source-row" key={a.key}><div><b>{a.name}</b><small>{a.note}</small></div><Pill status={a.ok ? 'completed' : a.ok === false ? 'failed' : 'pending'} text={a.ok ? 'Yes' : a.ok === false ? 'No' : 'Not confirmed'} /></div>)}</Panel>
      <Panel title="Income features">{d.features.map((f: Row) => <div className="source-row" key={f.name}><div><b>{f.name}</b><small>{f.note}</small></div><Pill status={f.numbers_met ? 'completed' : 'pending'} text={f.numbers_met ? 'Numbers reached' : 'Not yet'} /></div>)}</Panel></div>
    <Panel title="What it would take" intro="Arithmetic from your figures, not a prediction.">{d.pace && <Empty>{typeof d.pace === 'string' ? d.pace : d.pace.note ?? ''}</Empty>}{d.scenarios.map((s: Row) => <div className="source-row" key={s.name}><div><b>{s.name}</b><small>{s.per_week && Object.entries(s.per_week).map(([k, v]) => `${num(v as number, 0)} ${k === 'shorts' ? 'Shorts views' : k}`).join(', ')}{s.per_week && ' per week. '}{s.note}</small></div><small>{s.date}</small></div>)}{!d.scenarios.length && <Empty>Enter your figures first.</Empty>}</Panel>
    <Panel title="Enter figures by hand" intro={`Copy them from YouTube Studio, under Earn. Windows: hours since ${d.windows.hours[0]}, Shorts since ${d.windows.shorts[0]}. Do not count paid advertising or watch time in the Shorts feed.`}><div className="form">{FIGURES.map(([k, n]) => <Field key={k} name={n}><input type="number" min={0} value={m[k] ?? ''} onChange={e => setM({ ...m, [k]: e.target.value })} /></Field>)}
      <Field name="Active strikes"><input type="number" min={0} max={3} value={m.strikes} onChange={e => setM({ ...m, strikes: e.target.value })} /></Field>{[['two_step', '2-Step Verification is on'], ['advanced_features', 'Advanced features are on'], ['adsense_linked', 'AdSense for YouTube is linked'], ['terms_accepted', 'Latest partner terms accepted']].map(([k, n]) => <Pick key={k} name={n} value={m[k]} options={yesNo} onChange={v => setM({ ...m, [k]: v })} />)}<Pick name="Partner Program status" value={m.ypp_status} options={['unknown', 'not_applied', 'applied', 'accepted', 'rejected']} onChange={v => setM({ ...m, ypp_status: v })} /></div>
      <Check checked={m.verified_in_studio} onChange={v => setM({ ...m, verified_in_studio: v })}>I read these figures in YouTube Studio</Check><button className="primary-button" disabled={act.busy || !m.subscribers} onClick={async () => { if (await act.run(save, 'Saved.')) t.reload() }}>Save figures</button></Panel>
    {d.history.length > 1 && <Panel title="History"><div className="table-scroll"><table className="data-table"><thead><tr><th>Date</th><th>Subscribers</th><th>Hours</th><th>Shorts views</th></tr></thead><tbody>{d.history.map((h: Row) => <tr key={h.at}><td>{when(h.at)}</td><td>{num(h.subscribers, 0)}</td><td>{num(h.hours, 0)}</td><td>{num(h.shorts, 0)}</td></tr>)}</tbody></table></div></Panel>}</>
}

function CheckProject() {
  const { id, setId, projects } = useProject(), act = useAction(), [r, setR] = useState<Row | null>(null), [f, setF] = useState<Row>({ title: '', description: '', synthetic: '' }), seo = useGet<Row>(id ? `/api/growth/seo/${id}/latest` : null)
  useEffect(() => { setR(null); setF({ title: seo.data?.title ?? '', description: seo.data?.description ?? '', synthetic: '' }) }, [id, seo.data])
  const run = () => act.run(async () => setR(await api.post(`${C}/preview`, { project_id: id, title: f.title, description: f.description, tags: seo.data?.tags ?? [], synthetic_media: f.synthetic === '' ? null : f.synthetic === 'true' })))
  return <Panel title="Check a project" intro="Run the same checks early, before you render. The final check runs again on the exact file you upload."><div className="form"><ProjectPicker value={id} projects={projects} onChange={setId} /><Field name="Title"><input value={f.title} onChange={e => setF({ ...f, title: e.target.value })} /></Field><Pick name="Realistic AI-made or altered content?" value={f.synthetic} options={yesNo} onChange={v => setF({ ...f, synthetic: v })} /><Field name="Description" wide><textarea value={f.description} onChange={e => setF({ ...f, description: e.target.value })} /></Field></div>
    <div className="stage-actions"><button className="primary-button" disabled={!id || act.busy} onClick={run}>Check</button></div>{id && <AgentAction agent="compliance_officer" show onDone={run} input={() => ({ project_id: id })}>Read the script for sensitive content with AI</AgentAction>}<Feedback act={act} />{r?.checks.map((c: Row) => <CheckRow key={c.id} c={c} />)}</Panel>
}

function Policies() {
  const p = useGet<Row>(`${C}/policies`), act = useAction(), [job, setJob] = useState<number | null>(null)
  return <><Panel title="Policy library" intro="The rules these checks use, with the official page of each." actions={<button className="secondary-button" disabled={act.busy} onClick={async () => { const r = await act.run(() => api.post(`${C}/policies/check`)); if (r) setJob(r.job_id) }}>Read the official pages now</button>}><Feedback act={act} error={p.error} />{job && <JobProgress id={job} onDone={p.reload} />}
    {p.data?.policies.map((x: Row) => <div className="stage" key={x.key}><div className="source-row"><div><b>{x.name}</b><small>{x.message}</small><small>Rules written down {x.reviewed}. {x.source}{x.checked_at && ` Page read ${when(x.checked_at)}.`}{x.confirmed_at && ` You confirmed it ${when(x.confirmed_at)}.`}</small></div><div className="stage-actions"><Pill status={x.state} text={{ current: 'Unchanged', changed: 'Changed', unread: 'Not read yet', unreachable: 'Could not be read' }[x.state as string]} /><Link href={x.url}>Open</Link><button className="secondary-button" onClick={async () => { if (confirm('You read the official page and the rules below still match it?')) { await act.run(() => api.post(`${C}/policies/${x.key}/confirm`), 'Confirmed.'); p.reload() } }}>Confirm</button></div></div><details><summary>Rules</summary><ul className="data">{x.rules.map((r: string) => <li key={r}>{r}</li>)}</ul></details></div>)}</Panel>
    <SettingsForm group="compliance" title="Compliance settings" fields={[['country', 'Channel country, two letters', 'text', 'Nepal is NP'], ['policy_check_days', 'Read the policy pages every (days)', 'number', '0 turns the automatic check off']]}>{(s, set) => <div className="form"><Pick name="Early access tier in this country" value={s.expanded_tier_available === null ? '' : String(s.expanded_tier_available)} options={[['', 'Use the stored list'], ['true', 'Offered'], ['false', 'Not offered']]} onChange={v => set('expanded_tier_available', v === '' ? null : v === 'true')} /></div>}</SettingsForm></>
}

function Reports() {
  const r = useGet<Row[]>(`${C}/reports`), [open, setOpen] = useState<number | null>(null)
  return <Panel title="Reports of uploads">{r.data?.length ? r.data.map(x => <div className="stage" key={x.id}><div className="source-row"><div><b>Report #{x.id}, upload #{x.upload_id}</b><small>{when(x.created_at)}{x.reviewed_by && `, reviewed by ${x.reviewed_by}`}{x.acknowledged.length > 0 && `. Accepted: ${x.acknowledged.map(label).join(', ')}`}</small></div><div className="stage-actions"><Pill status={x.status} text={WORDS[x.status]} /><button className="secondary-button" onClick={() => setOpen(open === x.id ? null : x.id)}>{open === x.id ? 'Close' : 'Open'}</button></div></div>{open === x.id && x.checks.map((c: Row) => <CheckRow key={c.id} c={c} />)}</div>) : <Empty>{r.error || 'No upload has been checked yet.'}</Empty>}</Panel>
}

export default function ComplianceWorkspace() {
  const [tab, setTab] = useState('Progress')
  return <Page icon={<ShieldCheck size={23} />} title="Compliance" intro="Progress towards monetization, and the checks every video must pass. YouTube makes the final decision."><Tabs tabs={['Progress', 'Check a project', 'Policies', 'Reports']} value={tab} onChange={setTab} />{tab === 'Progress' ? <Tracker /> : tab === 'Check a project' ? <CheckProject /> : tab === 'Policies' ? <Policies /> : <Reports />}</Page>
}
