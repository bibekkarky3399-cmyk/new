import json
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.database.session import get_db
from app.models.orchestration import WorkflowProject, WorkflowEvent, AgentRun, MemoryEntry
from app.models.publishing import UploadRequest
from app.models.production import ProductionProject, RenderJob
from app.orchestrator.registry import AGENTS, AGENT_BY_ID, STAGES, STAGE_BY_ID
from app.orchestrator.schemas import (
    WorkflowCreateRequest, StageUpdateRequest, AgentDispatchRequest, MemoryWriteRequest,
)

router = APIRouter(prefix='/api/orchestrator', tags=['orchestrator'])
APPROVAL_PHRASES = {
    'rights_verification': 'APPROVE RIGHTS CLEARANCE',
    'quality_control': 'APPROVE QUALITY CONTROL',
    'human_approval': 'APPROVE WORKFLOW RELEASE',
}

def _stage_list():
    return [{'id':sid,'name':name,'agent_id':agent,'status':'not_started','artifact_ref':'','notes':'','approved_by':'','approved_at':''} for sid,name,agent in STAGES]

def _workflow_dict(row):
    stages=row.stages_json or []
    done=sum(1 for s in stages if s['status'] in ('completed','approved','skipped'))
    return {'id':row.id,'title':row.title,'niche':row.niche,'source_idea_id':row.source_idea_id,'status':row.status,'stages':stages,'completed_stages':done,'total_stages':len(stages),'progress_percent':round(done/max(len(stages),1)*100,1),'created_at':row.created_at.isoformat() if row.created_at else None,'updated_at':row.updated_at.isoformat() if row.updated_at else None}

@router.get('/agents')
def list_agents():
    from app.orchestrator.runner import provider_status
    ps=provider_status()
    return {'mode':'provider_backed' if ps['configured'] else 'contract_harness','provider':ps,'execution_note':'Autonomous LLM execution enabled via configured provider.' if ps['configured'] else 'Agent contracts, permissions and task packets are operational. Set OPENAI_API_KEY or ANTHROPIC_API_KEY in .env to enable provider-backed execution.','agents':AGENTS}

@router.get('/provider-status')
def get_provider_status():
    from app.orchestrator.runner import provider_status
    return provider_status()

@router.post('/agents/{agent_id}/run')
def run_agent(agent_id:str,body:AgentDispatchRequest,db:Session=Depends(get_db)):
    from app.orchestrator.runner import execute_agent_contract
    agent=AGENT_BY_ID.get(agent_id)
    if not agent: raise HTTPException(404,'Unknown agent.')
    workflow_id=body.workflow_id
    if workflow_id is not None and not db.get(WorkflowProject,workflow_id):
        raise HTTPException(404,'Workflow not found.')
    data=body.input
    try:
        outcome=execute_agent_contract(agent,data)
    except Exception as exc:
        run=AgentRun(workflow_id=workflow_id,agent_id=agent_id,status='failed',input_json=data,output_json={'agent':agent,'execution':'failed'},error=str(exc)[:1000])
        db.add(run); db.commit(); db.refresh(run)
        raise HTTPException(502,f'Agent provider error: {type(exc).__name__}: {str(exc)[:240]}')
    run_status='completed' if outcome['mode']=='executed' else 'prepared'
    packet={'agent':agent,'workflow_id':workflow_id,'input':data,'execution':outcome['mode'],'provider':outcome.get('provider','none'),'model':outcome.get('model',''),'usage':outcome.get('usage',{}),'response':outcome.get('response','')}
    run=AgentRun(workflow_id=workflow_id,agent_id=agent_id,status=run_status,input_json=data,output_json=packet)
    db.add(run); db.commit(); db.refresh(run)
    return {'run_id':run.id,'status':run_status,'agent_id':agent_id,'result':packet,'message':outcome.get('message','Agent contract executed.')}

@router.post('/workflows')
def create_workflow(body:WorkflowCreateRequest,db:Session=Depends(get_db)):
    payload=body.model_dump()
    title=str(payload.get('title','')).strip()
    if not title: raise HTTPException(422,'Workflow title is required.')
    row=WorkflowProject(title=title[:240],niche=str(payload.get('niche','US military history and operations'))[:240],source_idea_id=str(payload.get('source_idea_id',''))[:80],stages_json=_stage_list())
    db.add(row); db.commit(); db.refresh(row)
    return _workflow_dict(row)

@router.get('/workflows')
def list_workflows(db:Session=Depends(get_db)):
    return [_workflow_dict(x) for x in db.query(WorkflowProject).order_by(WorkflowProject.id.desc()).all()]

@router.get('/workflows/{workflow_id}')
def get_workflow(workflow_id:int,db:Session=Depends(get_db)):
    row=db.get(WorkflowProject,workflow_id)
    if not row: raise HTTPException(404,'Workflow not found.')
    return _workflow_dict(row)

@router.delete('/workflows/{workflow_id}')
def delete_workflow(workflow_id:int,db:Session=Depends(get_db)):
    row=db.get(WorkflowProject,workflow_id)
    if not row: raise HTTPException(404,'Workflow not found.')
    for ev in db.query(WorkflowEvent).filter_by(workflow_id=workflow_id).all():
        db.delete(ev)
    for run in db.query(AgentRun).filter_by(workflow_id=workflow_id).all():
        db.delete(run)
    db.delete(row); db.commit()
    return {'deleted':True,'id':workflow_id}

@router.patch('/workflows/{workflow_id}/stages/{stage_id}')
def update_stage(workflow_id:int,stage_id:str,body:StageUpdateRequest,db:Session=Depends(get_db)):
    payload=body.model_dump()
    row=db.get(WorkflowProject,workflow_id)
    if not row: raise HTTPException(404,'Workflow not found.')
    if stage_id not in STAGE_BY_ID: raise HTTPException(404,'Unknown workflow stage.')
    stages=[dict(s) for s in row.stages_json]
    idx=next(i for i,s in enumerate(stages) if s['id']==stage_id)
    status=str(payload.get('status',''))
    if status not in ('not_started','in_progress','blocked','completed','approved','skipped'):
        raise HTTPException(422,'Invalid stage status.')
    if status in ('in_progress','completed','approved'):
        incomplete=[s['name'] for s in stages[:idx] if s['status'] not in ('completed','approved','skipped')]
        if incomplete: raise HTTPException(409,f'Complete earlier stages first: {incomplete[0]}')
    phrase=APPROVAL_PHRASES.get(stage_id)
    if status=='approved' and not phrase:
        raise HTTPException(422,'Only rights, QC and human-release gates can use the approved status.')
    if status=='approved' and phrase:
        if payload.get('approval_phrase')!=phrase: raise HTTPException(403,f'Explicit approval required. Type exactly: {phrase}')
        approver=str(payload.get('approved_by','')).strip()
        if not approver: raise HTTPException(422,'approved_by is required for approval audit.')
        stages[idx]['approved_by']=approver
        from datetime import datetime,timezone
        stages[idx]['approved_at']=datetime.now(timezone.utc).isoformat()
    if status=='completed' and stage_id in ('rights_verification','quality_control','human_approval'):
        raise HTTPException(403,'This gate requires an explicit approved status and approval phrase.')
    if status=='skipped' and stage_id in ('rights_verification','video_rendering','quality_control','human_approval','youtube_publishing'):
        raise HTTPException(403,'Critical rights, render, QC, human approval and publishing stages cannot be skipped.')
    if status=='skipped' and not str(payload.get('notes','')).strip(): raise HTTPException(422,'A reason is required to skip a stage.')
    # Enforce concrete linked artifacts for stages that can be verified locally.
    ref=str(payload.get('artifact_ref','')).strip()
    linked_render=None
    if status in ('completed','approved') and stage_id in ('video_rendering','quality_control','human_approval'):
        try: linked_render=db.get(RenderJob,int(ref)) if ref else None
        except ValueError: linked_render=None
        if not linked_render or linked_render.status!='completed' or not linked_render.output_path or not (linked_render.validation_json or {}).get('passed'):
            raise HTTPException(409,'This stage requires a completed, FFprobe-validated render job ID in artifact_ref.')
    if status in ('completed','approved') and stage_id=='youtube_publishing':
        try: upload=db.get(UploadRequest,int(ref)) if ref else None
        except ValueError: upload=None
        if not upload or not upload.youtube_video_id or upload.upload_status!='uploaded': raise HTTPException(409,'Publishing can only be completed with an uploaded YouTube upload-request ID in artifact_ref.')
        if upload.approval_status!='approved': raise HTTPException(403,'The linked YouTube upload has no recorded human approval.')
    # Reopening or blocking a stage invalidates all downstream completion claims.
    if status in ('not_started','in_progress','blocked'):
        for downstream in stages[idx+1:]:
            downstream['status']='not_started'
            downstream['artifact_ref']=''
            downstream['approved_by']=''
            downstream['approved_at']=''
    stages[idx]['status']=status
    stages[idx]['artifact_ref']=ref
    stages[idx]['notes']=str(payload.get('notes',''))[:4000]
    row.stages_json=stages
    if all(s['status'] in ('completed','approved','skipped') for s in stages): row.status='completed'
    elif any(s['status']=='blocked' for s in stages): row.status='blocked'
    else: row.status='active'
    db.add(WorkflowEvent(workflow_id=row.id,stage_id=stage_id,action=status,actor=str(payload.get('approved_by') or payload.get('actor') or 'owner')[:160],notes=stages[idx]['notes']))
    db.commit(); db.refresh(row)
    return _workflow_dict(row)

@router.get('/workflows/{workflow_id}/events')
def workflow_events(workflow_id:int,db:Session=Depends(get_db)):
    if not db.get(WorkflowProject,workflow_id): raise HTTPException(404,'Workflow not found.')
    return [{'id':x.id,'stage_id':x.stage_id,'action':x.action,'actor':x.actor,'notes':x.notes,'created_at':x.created_at.isoformat() if x.created_at else None} for x in db.query(WorkflowEvent).filter_by(workflow_id=workflow_id).order_by(WorkflowEvent.id.asc()).all()]

@router.post('/agents/{agent_id}/dispatch')
def dispatch_agent(agent_id:str,body:AgentDispatchRequest,db:Session=Depends(get_db)):
    payload=body.model_dump()
    agent=AGENT_BY_ID.get(agent_id)
    if not agent: raise HTTPException(404,'Unknown agent.')
    workflow_id = payload.get('workflow_id')
    if workflow_id is not None and workflow_id != '':
        try:
            workflow_id = int(workflow_id)
        except (TypeError, ValueError):
            raise HTTPException(422, 'workflow_id must be a valid integer.')
        if not db.get(WorkflowProject, workflow_id):
            raise HTTPException(404, 'Workflow not found.')
    else:
        workflow_id = None
    data=payload.get('input',{})
    if not isinstance(data,dict): raise HTTPException(422,'Agent input must be a JSON object.')
    # Prepared task contract only: never imply model reasoning or execution without a configured provider/worker.
    packet={'agent':agent,'workflow_id':workflow_id,'input':data,'required_inputs':agent['inputs'],'expected_outputs':agent['outputs'],'tool_allowlist':agent['tools'],'memory_allowlist':agent['memory'],'execution':'prepared_not_executed'}
    run=AgentRun(workflow_id=workflow_id,agent_id=agent_id,status='prepared',input_json=data,output_json=packet)
    db.add(run); db.commit(); db.refresh(run)
    return {'run_id':run.id,'status':run.status,'agent_id':agent_id,'task_packet':packet,'message':'Task contract prepared. Configure a model provider and durable worker before autonomous execution.'}

@router.get('/agents/runs')
def list_agent_runs(db:Session=Depends(get_db)):
    return [{'id':x.id,'workflow_id':x.workflow_id,'agent_id':x.agent_id,'status':x.status,'created_at':x.created_at.isoformat() if x.created_at else None,'output':x.output_json} for x in db.query(AgentRun).order_by(AgentRun.id.desc()).limit(100).all()]

@router.post('/memory')
def write_memory(body:MemoryWriteRequest,db:Session=Depends(get_db)):
    payload=body.model_dump()
    category=str(payload.get('category','general')).strip(); key=str(payload.get('key','')).strip(); value=str(payload.get('value','')).strip()
    if not key or not value: raise HTTPException(422,'Memory key and value are required.')
    try:
        confidence = float(payload.get('confidence', 1.0))
    except (TypeError, ValueError):
        raise HTTPException(422, 'confidence must be a number between 0 and 1.')
    if not 0<=confidence<=1: raise HTTPException(422,'confidence must be between 0 and 1.')
    row=MemoryEntry(category=category[:60],key=key[:240],value=value,source=str(payload.get('source','owner'))[:120],confidence=confidence)
    db.add(row); db.commit(); db.refresh(row)
    return {'id':row.id,'category':row.category,'key':row.key,'value':row.value,'source':row.source,'confidence':row.confidence}

@router.get('/memory')
def read_memory(category:str|None=None,db:Session=Depends(get_db)):
    q=db.query(MemoryEntry)
    if category: q=q.filter_by(category=category)
    return [{'id':x.id,'category':x.category,'key':x.key,'value':x.value,'source':x.source,'confidence':x.confidence,'created_at':x.created_at.isoformat() if x.created_at else None} for x in q.order_by(MemoryEntry.id.desc()).limit(500).all()]

@router.delete('/memory/{entry_id}')
def delete_memory(entry_id:int,db:Session=Depends(get_db)):
    row=db.get(MemoryEntry,entry_id)
    if not row: raise HTTPException(404,'Memory entry not found.')
    db.delete(row); db.commit()
    return {'deleted':True,'id':entry_id}
