from datetime import datetime, timezone
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.orm import Session
from app.database.session import get_db
from app.models.orchestration import WorkflowProject, WorkflowEvent, AgentRun, MemoryEntry
from app.models.publishing import UploadRequest
from app.content import scripts
from app.models.intelligence import NicheProfile
from app.models.production import MediaAsset, ProductionProject, RenderJob
from app.orchestrator.registry import AGENTS, AGENT_BY_ID, STAGES, STAGE_BY_ID
from app.ai import gateway
from app.core import app_settings
from app.core.job_queue import PermanentError, dispatch, enqueue_job, request_cancel
from app.models.ai import AgentConfig, AIProvider
from app.system import trash
from app.orchestrator import agents, pipeline
from app.orchestrator.pipeline import WorkflowConfig
from app.orchestrator.registry import HUMAN_APPROVAL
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
    return {'id':row.id,'title':row.title,'niche':row.niche,'source_idea_id':row.source_idea_id,'status':row.status,'stages':stages,'completed_stages':done,'total_stages':len(stages),'progress_percent':round(done/max(len(stages),1)*100,1),'run_state':row.run_state or 'idle','config':WorkflowConfig.model_validate(row.config_json or {}).model_dump(),'context':row.context_json or {},'created_at':row.created_at.isoformat() if row.created_at else None,'updated_at':row.updated_at.isoformat() if row.updated_at else None}

@router.get('/agents')
def list_agents(db:Session=Depends(get_db)):
    ps=gateway.status()
    configs={c.agent_id:c for c in db.query(AgentConfig)}
    last={}
    for r in db.query(AgentRun).filter(AgentRun.status!='prepared').order_by(AgentRun.id.desc()).limit(500): last.setdefault(r.agent_id,r)
    def view(a):
        c=configs.get(a['id'])
        return {**a,'implemented':a['id'] in agents.IMPLEMENTATIONS,'enabled':c.enabled if c else True,'needs_human_approval':a['id'] in HUMAN_APPROVAL,'input_schema':agents.IMPLEMENTATIONS[a['id']][0].model_json_schema(),
                'config':{'provider_id':c.provider_id if c else None,'model':c.model if c else '','max_output_tokens':c.max_output_tokens if c else None,'instructions':c.instructions if c else ''},'last_run':agents.run_dict(last[a['id']]) if a['id'] in last else None}
    return {'mode':'provider_backed' if ps['configured'] else 'contract_harness','provider':ps,'execution_note':f"Agents run on {ps['provider_name']} ({ps['model']})." if ps['configured'] else ps['message'],'agents':[view(a) for a in AGENTS]}

class AgentConfigIn(BaseModel):
    enabled: bool = True
    provider_id: int | None = None
    model: str = Field(default='', max_length=160)
    max_output_tokens: int | None = Field(default=None, ge=256, le=64000)
    instructions: str = Field(default='', max_length=4000)

@router.put('/agents/{agent_id}/config')
def configure_agent(agent_id:str,body:AgentConfigIn,db:Session=Depends(get_db)):
    if agent_id not in AGENT_BY_ID: raise HTTPException(404,'Unknown agent.')
    if body.provider_id is not None and not db.get(AIProvider,body.provider_id): raise HTTPException(422,'That AI provider does not exist.')
    db.merge(AgentConfig(agent_id=agent_id,**body.model_dump())); db.commit()
    return {'agent_id':agent_id,**body.model_dump()}

@router.get('/provider-status')
def get_provider_status():
    return gateway.status()

def _bad_input(exc:ValidationError):
    return HTTPException(422,'; '.join(f"{'.'.join(map(str,e['loc'])) or 'input'}: {e['msg']}" for e in exc.errors()[:6]))

@router.post('/agents/{agent_id}/run')
def run_agent(agent_id:str,body:AgentDispatchRequest,background:BackgroundTasks,db:Session=Depends(get_db)):
    """Queue a real run. Without a model provider the task is only recorded, and the reply says so."""
    agent=AGENT_BY_ID.get(agent_id)
    if not agent: raise HTTPException(404,'Unknown agent.')
    if body.workflow_id is not None and not db.get(WorkflowProject,body.workflow_id): raise HTTPException(404,'Workflow not found.')
    ps=gateway.status()
    if not ps['configured']:
        run=AgentRun(workflow_id=body.workflow_id,agent_id=agent_id,status='prepared',input_json=body.input,output_json={'execution':'prepared_not_executed'}); db.add(run); db.commit()
        return {'run_id':run.id,'status':'prepared','agent_id':agent_id,'result':{'execution':'prepared_not_executed','provider':'none'},'message':ps['message']}
    try: run=agents.create_run(db,agent_id,body.input,body.workflow_id)
    except ValidationError as exc: raise _bad_input(exc)
    except PermanentError as exc: raise HTTPException(409,str(exc))
    job=enqueue_job(db,'agent_run',{'run_id':run.id},ref_id=run.id,max_attempts=2,idempotency_key=f'agent:{run.id}')
    dispatch(background,job)
    return {'run_id':run.id,'job_id':job.id,'status':'queued','agent_id':agent_id,'message':f"{agent['name']} is queued."}

def saved_niche(db):
    profile=db.query(NicheProfile).order_by(NicheProfile.id).first()
    return (profile.name if profile else '').strip()

@router.post('/workflows')
def create_workflow(body:WorkflowCreateRequest,db:Session=Depends(get_db)):
    payload=body.model_dump()
    title=str(payload.get('title','')).strip()
    if not title: raise HTTPException(422,'Workflow title is required.')
    niche=str(payload.get('niche') or '').strip() or saved_niche(db)
    if len(niche)<2: raise HTTPException(422,'Enter the subject area of this channel, or save it under Settings first.')
    row=WorkflowProject(title=title[:240],niche=niche[:200],source_idea_id=str(payload.get('source_idea_id',''))[:80],stages_json=_stage_list(),config_json={**app_settings.read('workflow').model_dump(),**body.config.model_dump(exclude_unset=True)},context_json={},run_state='idle')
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
    if pipeline.active_job(db,workflow_id): raise HTTPException(409,'Cancel the running workflow before deleting it.')
    item=trash.put(db,'workflow',row.title,[row,*db.query(WorkflowEvent).filter_by(workflow_id=workflow_id),*db.query(AgentRun).filter_by(workflow_id=workflow_id)])
    return {'deleted':True,'id':workflow_id,'trash_id':item.id}

@router.put('/workflows/{workflow_id}/config')
def update_workflow_config(workflow_id:int,body:WorkflowConfig,db:Session=Depends(get_db)):
    row=_editable(db,workflow_id)
    row.config_json=body.model_dump(); db.commit(); db.refresh(row)
    return _workflow_dict(row)

def _workflow(db,workflow_id):
    row=db.get(WorkflowProject,workflow_id)
    if not row: raise HTTPException(404,'Workflow not found.')
    return row

def _editable(db,workflow_id):
    row=_workflow(db,workflow_id)
    if pipeline.active_job(db,workflow_id): raise HTTPException(409,'The workflow is running. Pause it first.')
    return row

@router.post('/workflows/{workflow_id}/start')
def start_workflow(workflow_id:int,background:BackgroundTasks,db:Session=Depends(get_db)):
    """Start, resume or retry: always continues from the first unfinished stage."""
    row=_workflow(db,workflow_id)
    waiting=next((s for s in row.stages_json if s['status']=='awaiting_approval'),None)
    if waiting and waiting['id']!='youtube_publishing': raise HTTPException(409,f"“{waiting['name']}” is waiting for your decision.")
    dispatch(background,pipeline.start(db,row)); db.refresh(row)
    return _workflow_dict(row)

@router.post('/workflows/{workflow_id}/pause')
def pause_workflow(workflow_id:int,db:Session=Depends(get_db)):
    row=_workflow(db,workflow_id)
    if not pipeline.active_job(db,workflow_id): raise HTTPException(409,'The workflow is not running.')
    row.run_state='pausing'; db.commit(); db.refresh(row)
    return _workflow_dict(row)

@router.post('/workflows/{workflow_id}/cancel')
def cancel_workflow(workflow_id:int,db:Session=Depends(get_db)):
    row=_workflow(db,workflow_id); job=pipeline.active_job(db,workflow_id)
    if not job: raise HTTPException(409,'The workflow is not running.')
    request_cancel(db,job); db.refresh(row)
    return _workflow_dict(row)

class DecisionIn(BaseModel):
    stage_id: str
    action: str = Field(pattern='^(approve|redo)$')
    actor: str = Field(default='owner', max_length=160)
    idea_rank: int | None = None

@router.post('/workflows/{workflow_id}/decide')
def decide(workflow_id:int,body:DecisionIn,background:BackgroundTasks,db:Session=Depends(get_db)):
    """Approve a reviewed stage and continue, or redo it. Phrase-protected gates are approved through the stage endpoint."""
    from app.orchestrator import builder
    row=_editable(db,workflow_id)
    stage=next((s for s in row.stages_json if s['id']==body.stage_id),None)
    if not stage: raise HTTPException(404,'Unknown workflow stage.')
    if body.action=='redo':
        if body.stage_id not in [s['id'] for s in row.stages_json if s['status']!='not_started']: raise HTTPException(409,'That stage has not run yet.')
        if any(s['id']=='youtube_publishing' and s['status'] in pipeline.DONE for s in row.stages_json) and body.stage_id not in ('analytics','learning'): raise HTTPException(409,'This video is already published. Create a new workflow for a new version.')
        sent=db.get(UploadRequest,(row.context_json or {}).get('upload_id') or 0)
        if sent and sent.upload_status in ('uploading','unknown'): raise HTTPException(409,f'Upload #{sent.id} may already be on YouTube. Check YouTube Studio and settle it under Publishing first.')
        db.add(WorkflowEvent(workflow_id=row.id,stage_id=body.stage_id,action='redo',actor=body.actor))
        pipeline.reset_from(db,row,body.stage_id)
    else:
        if stage['status']!='awaiting_approval': raise HTTPException(409,'That stage is not waiting for a decision.')
        if body.stage_id in APPROVAL_PHRASES: raise HTTPException(403,f'Explicit approval required. Type exactly: {APPROVAL_PHRASES[body.stage_id]}')
        if body.stage_id=='youtube_publishing': raise HTTPException(403,'Approve the upload itself with its confirmation phrase.')
        context=dict(row.context_json or {})
        if body.stage_id=='idea_selection':
            idea=next((x for x in context.get('ideas',[]) if x['rank']==body.idea_rank),None)
            if not idea: raise HTTPException(422,'Choose one of the listed ideas.')
            context['idea']=idea; row.context_json=context; db.commit()
            pipeline.set_stage(db,row,body.stage_id,'not_started','idea_chosen',body.actor,notes=idea['title'])
        else:
            if body.stage_id=='voice_generation':
                project=db.get(ProductionProject,context.get('project_id'))
                project.timeline_json={**project.timeline_json,'narration_approved':True}
                asset=db.get(MediaAsset,int(stage['artifact_ref'] or 0))
                if asset: asset.approved=True; asset.rights_basis+=f' Approved by {body.actor}.'
            if body.stage_id=='script_generation':
                context['approved_version_id']=scripts.latest(db,context['project_id']).id; row.context_json=context
            if stage.get('kind')=='visuals': builder.approve_visuals(db,row,body.actor)
            pipeline.set_stage(db,row,body.stage_id,'completed','approved',body.actor,notes=stage['notes'],approved_by=body.actor,approved_at=pipeline.now(),completed_at=pipeline.now())
    dispatch(background,pipeline.start(db,row)); db.refresh(row)
    return _workflow_dict(row)

@router.post('/workflows/{workflow_id}/thumbnail/{asset_id}')
def choose_thumbnail(workflow_id:int,asset_id:int,db:Session=Depends(get_db)):
    row=_editable(db,workflow_id); context=dict(row.context_json or {})
    if asset_id not in context.get('thumbnail_ids',[]): raise HTTPException(422,'Choose one of this workflow\'s thumbnails.')
    if context.get('upload_id'): raise HTTPException(409,'The upload request already exists. Redo publishing to change its thumbnail.')
    context['thumbnail_id']=asset_id; row.context_json=context; db.commit(); db.refresh(row)
    return _workflow_dict(row)

@router.patch('/workflows/{workflow_id}/stages/{stage_id}')
def update_stage(workflow_id:int,stage_id:str,body:StageUpdateRequest,background:BackgroundTasks,db:Session=Depends(get_db)):
    payload=body.model_dump()
    row=_editable(db,workflow_id)
    stages=[dict(s) for s in row.stages_json]
    if stage_id not in [s['id'] for s in stages]: raise HTTPException(404,'Unknown workflow stage.')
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
        stages[idx]['approved_at']=datetime.now(timezone.utc).isoformat()
    if status=='completed' and stage_id in ('rights_verification','quality_control','human_approval'):
        raise HTTPException(403,'This gate requires an explicit approved status and approval phrase.')
    if status=='skipped' and stage_id in ('rights_verification','video_rendering','quality_control','human_approval','youtube_publishing'):
        raise HTTPException(403,'Critical rights, render, QC, human approval and publishing stages cannot be skipped.')
    if stages[idx].get('kind')=='compliance' and status in ('skipped','completed'): raise HTTPException(403,'The monetization check cannot be skipped or marked by hand.')
    if status=='skipped' and not str(payload.get('notes','')).strip(): raise HTTPException(422,'A reason is required to skip a stage.')
    # Enforce concrete linked artifacts for stages that can be verified locally.
    ref=str(payload.get('artifact_ref','')).strip() or stages[idx].get('artifact_ref','')
    automated=row.run_state=='awaiting_approval' and stages[idx]['status']=='awaiting_approval'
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
    stages[idx]['notes']=(str(payload.get('notes','')) or (stages[idx]['notes'] if automated else ''))[:4000]
    if status in ('completed','approved'): stages[idx]['completed_at']=datetime.now(timezone.utc).isoformat()
    row.stages_json=stages
    if all(s['status'] in ('completed','approved','skipped') for s in stages): row.status='completed'
    elif any(s['status']=='blocked' for s in stages): row.status='blocked'
    else: row.status='active'
    db.add(WorkflowEvent(workflow_id=row.id,stage_id=stage_id,action=status,actor=str(payload.get('approved_by') or payload.get('actor') or 'owner')[:160],notes=stages[idx]['notes']))
    db.commit(); db.refresh(row)
    if automated and status=='approved':
        if stage_id=='rights_verification': pipeline.on_rights_approved(db,row,stages[idx]['approved_by'])
        # The owner's own workflows can end with an approval; then there is nothing left to start.
        if row.status=='completed': row.run_state='idle'; db.commit()
        else: dispatch(background,pipeline.start(db,row))
        db.refresh(row)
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
    return {'run_id':run.id,'status':run.status,'agent_id':agent_id,'task_packet':packet,'message':'Task contract prepared. Use Run to execute it.'}

@router.get('/agents/runs')
def list_agent_runs(agent_id:str|None=None,workflow_id:int|None=None,limit:int=100,db:Session=Depends(get_db)):
    q=db.query(AgentRun)
    if agent_id: q=q.filter_by(agent_id=agent_id)
    if workflow_id: q=q.filter_by(workflow_id=workflow_id)
    return [agents.run_dict(x) for x in q.order_by(AgentRun.id.desc()).limit(max(1,min(limit,500)))]

@router.get('/agents/runs/{run_id}')
def get_agent_run(run_id:int,db:Session=Depends(get_db)):
    row=db.get(AgentRun,run_id)
    if not row: raise HTTPException(404,'Agent run not found.')
    return agents.run_dict(row,full=True)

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
    trash.put(db,'saved note',row.key,[row])
    return {'deleted':True,'id':entry_id}
