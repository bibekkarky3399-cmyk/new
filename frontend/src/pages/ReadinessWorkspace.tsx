import { useState } from 'react'
import { ClipboardCheck } from 'lucide-react'
import type { Go } from '../App'
import { api } from '../api'
import { Data, Empty, Feedback, JobProgress, Page, Panel, Pill, useAction, useGet } from '../ui'
import type { Row } from '../ui'

export default function ReadinessWorkspace({ go }: { go: Go }) {
  const r = useGet<Row>('/api/control/readiness'), act = useAction(), [job, setJob] = useState<number | null>(null), d = r.data
  return <Page icon={<ClipboardCheck size={23} />} title="Readiness" intro="What works on this computer, and what is still missing.">
    <Panel title={!d ? 'Checking…' : d.ready ? 'No critical problem' : `${d.critical} critical ${d.critical === 1 ? 'problem' : 'problems'}`} intro={d && `${d.warnings} warnings. Version ${d.version}.`} actions={<><button className="secondary-button" onClick={() => r.reload()}>Check again</button><button className="primary-button" disabled={act.busy} onClick={async () => { const x = await act.run(() => api.post('/api/control/self-test')); if (x) setJob(x.job_id) }}>Run the self-test</button></>}><Feedback act={act} error={r.error} />{job && <JobProgress key={job} id={job} onDone={r.reload} />}<Empty>The self-test draws, renders and checks a short video on this computer. It uses no paid service.</Empty>{d?.self_test && <details><summary>Last self-test</summary><Data value={d.self_test} /></details>}
      {d?.checks.map((c: Row, i: number) => <div className="source-row" key={i}><div><b>{c.name}</b><small>{c.area}. {c.detail}</small></div><div className="stage-actions"><Pill status={c.state} text={{ ok: 'OK', warning: 'Warning', critical: 'Critical' }[c.state as string]} />{c.page && c.state !== 'ok' && <button className="text-button" onClick={() => go(c.page)}>Open</button>}</div></div>)}</Panel></Page>
}
