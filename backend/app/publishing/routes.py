import hashlib, json, logging, os, re, secrets, shutil, subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import update
from sqlalchemy.orm import Session
from app.system import trash
from app.config import settings
from app.core import job_queue
from app.core.job_queue import PermanentError, RetryableError, current_job, enqueue_job, register_handler
from app.core.secrets import SecretError, decrypt, encrypt, redact
from app.database.session import SessionLocal, get_db
from app.models.publishing import OAuthState, YouTubeChannel, UploadRequest, MonetizationSnapshot, BusinessOpportunity, RevenueRecord, CostRecord
from app.publishing.schemas import (
    UploadCreateRequest, UploadApproveRequest, UploadReconcileRequest,
    PlaylistCreateRequest, MonetizationSnapshotRequest, OpportunityCreateRequest,
    RevenueCreateRequest, CostCreateRequest, PreflightRequest, UploadEditRequest, VideoEditRequest,
)

logger=logging.getLogger(__name__)
router=APIRouter(prefix='/api/publishing',tags=['publishing'])
MANAGE_SCOPE='https://www.googleapis.com/auth/youtube.force-ssl'  # playlists
SCOPES=['https://www.googleapis.com/auth/youtube.upload','https://www.googleapis.com/auth/youtube.readonly','https://www.googleapis.com/auth/yt-analytics.readonly','https://www.googleapis.com/auth/yt-analytics-monetary.readonly',MANAGE_SCOPE]

def _client_secrets():
    p=os.getenv('GOOGLE_CLIENT_SECRETS_FILE','').strip()
    return Path(p).expanduser() if p else None

def _load_google():
    try:
        from google_auth_oauthlib.flow import Flow
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaFileUpload
        return Flow, Credentials, build, MediaFileUpload
    except ImportError as exc: raise HTTPException(503,'Google API dependencies are not installed. Install backend requirements first.') from exc

def _credentials(channel, db):
    if not channel or not channel.connected: raise HTTPException(404,'No connected YouTube channel.')
    _, Credentials, _, _ = _load_google()
    try: info=json.loads(decrypt(channel.token_ciphertext))
    except SecretError as exc: raise HTTPException(409,'The saved YouTube sign-in cannot be decrypted on this computer. Connect the channel again.') from exc
    # Use the scopes the owner actually granted; asking for newer ones during a refresh is rejected by Google.
    creds=Credentials.from_authorized_user_info(info)
    if creds.expired and creds.refresh_token:
        from google.auth.exceptions import RefreshError, TransportError
        from google.auth.transport.requests import Request as GoogleRequest
        try: creds.refresh(GoogleRequest())
        except RefreshError as exc: raise HTTPException(409,'Google no longer accepts the saved sign-in. Connect the channel again.') from exc
        except TransportError as exc: raise HTTPException(503,'Google could not be reached. Check the internet connection.') from exc
        channel.token_ciphertext=encrypt(creds.to_json()); channel.token_updated_at=datetime.now(timezone.utc); db.commit()
    return creds

def _inside_storage(raw,name):
    from app.production.engine import storage_path
    try: return storage_path(raw)
    except ValueError as exc: raise HTTPException(400,f'{name}: {exc}') from exc

def _future(publish_at):
    try: dt=datetime.fromisoformat(publish_at.replace('Z','+00:00'))
    except ValueError: return False
    return dt.tzinfo is not None and dt>datetime.now(timezone.utc)

def _refuse_duplicate(db,digest,channel_id,own_id,allowed):
    """The same file on the same channel is almost always a mistake, and a second public copy cannot be undone quietly."""
    if allowed: return
    other=db.query(UploadRequest).filter(UploadRequest.file_sha256==digest,UploadRequest.channel_id==channel_id,UploadRequest.id!=(own_id or 0),UploadRequest.upload_status.in_(('uploading','uploaded','unknown'))).first()
    if other: raise HTTPException(409,f'This exact video is already {other.upload_status} as upload #{other.id}. Tick “Allow a second copy” when you prepare the upload if you really want another one.')

def _file_hash(path):
    p=_inside_storage(path,'Video')
    if p.suffix.lower()!='.mp4': raise HTTPException(400,'Only MP4 files can be uploaded by this workflow.')
    ffprobe=shutil.which('ffprobe')
    if not ffprobe: raise HTTPException(503,'FFprobe is required to validate an MP4 before upload.')
    probe=subprocess.run([ffprobe,'-v','error','-show_entries','format=format_name:stream=codec_type','-of','json',str(p)],capture_output=True,text=True,timeout=30)
    if probe.returncode: raise HTTPException(400,'The selected file is not a readable MP4. Validate/render it in Production first.')
    try:
        meta=json.loads(probe.stdout)
        fmt=meta.get('format',{}).get('format_name','')
        if 'mp4' not in fmt and 'mov' not in fmt: raise ValueError()
        if not any(x.get('codec_type')=='video' for x in meta.get('streams',[])): raise ValueError()
    except Exception: raise HTTPException(400,'The selected file does not contain a valid MP4 video stream.')
    h=hashlib.sha256()
    with p.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
    return p,h.hexdigest()

def _granted(channel,scope):
    try: return scope in (json.loads(decrypt(channel.token_ciphertext)).get('scopes') or [])
    except (SecretError,ValueError): return False

@router.get('/status')
def publishing_status(db:Session=Depends(get_db)):
    ch=db.query(YouTubeChannel).filter_by(connected=True).first()
    return {'connected':bool(ch),'channel':{'channel_id':ch.channel_id,'title':ch.title,'custom_url':ch.custom_url,'thumbnail_url':ch.thumbnail_url} if ch else None,'oauth_configured':bool(_client_secrets() and _client_secrets().is_file()),'encryption_configured':True,'playlist_access':_granted(ch,MANAGE_SCOPE) if ch else False,'note':'OAuth requires your own Google Cloud OAuth client and explicit consent.'}

@router.get('/oauth/start')
def oauth_start(request:Request,db:Session=Depends(get_db)):
    path=_client_secrets()
    if not path or not path.is_file(): raise HTTPException(503,'Set GOOGLE_CLIENT_SECRETS_FILE to your Google OAuth Desktop/Web client JSON file.')
    Flow,_,_,_=_load_google()
    redirect_uri=os.getenv('GOOGLE_REDIRECT_URI','http://127.0.0.1:8000/api/publishing/oauth/callback')
    flow=Flow.from_client_secrets_file(str(path),scopes=SCOPES,redirect_uri=redirect_uri)
    state=secrets.token_urlsafe(32); flow.state=state
    url,_=flow.authorization_url(access_type='offline',include_granted_scopes='true',prompt='consent')
    # The PKCE verifier is created with the URL and must survive until the callback, which is another request.
    db.query(OAuthState).filter(OAuthState.expires_at<datetime.now(timezone.utc)).delete()
    db.add(OAuthState(state=state,expires_at=datetime.now(timezone.utc)+timedelta(minutes=10),code_verifier=getattr(flow,'code_verifier',None) or '')); db.commit()
    return {'authorization_url':url,'state_expires_in_seconds':600,'scopes':SCOPES}

@router.get('/oauth/callback')
def oauth_callback(state:str='',code:str|None=None,error:str|None=None,db:Session=Depends(get_db)):
    # The browser lands here from Google, so every outcome goes back to the app as a fixed code, never as raw JSON.
    try: outcome='access_denied' if error else _finish_oauth(state,code,db)
    except HTTPException as exc:
        logger.warning('OAuth sign-in failed: %s',exc.detail)
        outcome={400:'link_expired',404:'no_channel_on_account',503:'client_file_missing'}.get(exc.status_code,'google_error')
    return RedirectResponse(os.getenv('YTAI_FRONTEND_URL','').rstrip('/')+f'/?youtube={outcome}')

def _finish_oauth(state,code,db):
    st=db.query(OAuthState).filter_by(state=state).first()
    if not st or st.expires_at.replace(tzinfo=timezone.utc)<datetime.now(timezone.utc): raise HTTPException(400,'OAuth state is invalid or expired. Start connection again.')
    verifier=st.code_verifier; db.delete(st); db.commit()
    if not code: raise HTTPException(400,'Google returned no authorization code. Start connection again.')
    path=_client_secrets()
    if not path or not path.is_file(): raise HTTPException(503,'OAuth client secrets file is not configured.')
    Flow,_,build,_=_load_google(); redirect_uri=os.getenv('GOOGLE_REDIRECT_URI','http://127.0.0.1:8000/api/publishing/oauth/callback')
    flow=Flow.from_client_secrets_file(str(path),scopes=SCOPES,state=state,redirect_uri=redirect_uri)
    if verifier: flow.code_verifier=verifier
    os.environ['OAUTHLIB_RELAX_TOKEN_SCOPE']='1'  # Google may return previously granted scopes as well
    try: flow.fetch_token(code=code)
    except Exception as exc:
        logger.warning('OAuth token exchange failed: %s',type(exc).__name__)
        raise HTTPException(502,'Google did not complete the sign-in. Start connection again.') from exc
    creds=flow.credentials; yt=build('youtube','v3',credentials=creds,cache_discovery=False)
    try: data=yt.channels().list(part='snippet,statistics',mine=True).execute()
    except Exception as exc:
        logger.warning('Channel lookup failed: %s',type(exc).__name__)
        raise HTTPException(502,'Google signed you in, but the channel could not be read.') from exc
    items=data.get('items',[])
    if not items: raise HTTPException(404,'The authorized Google account has no accessible YouTube channel.')
    ch=items[0]; sn=ch.get('snippet',{}); cid=ch['id']; row=db.query(YouTubeChannel).filter_by(channel_id=cid).first()
    db.query(YouTubeChannel).filter(YouTubeChannel.channel_id!=cid).update({'connected':False})
    if not row: row=YouTubeChannel(channel_id=cid); db.add(row)
    row.title=sn.get('title',''); row.custom_url=sn.get('customUrl',''); row.thumbnail_url=sn.get('thumbnails',{}).get('default',{}).get('url',''); row.token_ciphertext=encrypt(creds.to_json()); row.connected=True; row.token_updated_at=datetime.now(timezone.utc); db.commit()
    return 'connected'

@router.post('/oauth/disconnect')
def disconnect(db:Session=Depends(get_db)):
    """Sign out of the channel in use. Other saved channels keep their sign-in."""
    revoked=None
    for ch in db.query(YouTubeChannel).filter_by(connected=True).all():
        if ch.token_ciphertext:
            try:
                import httpx
                info=json.loads(decrypt(ch.token_ciphertext)); token=info.get('refresh_token') or info.get('token')
                revoked=bool(token) and httpx.post('https://oauth2.googleapis.com/revoke',data={'token':token},timeout=10).status_code==200
            except Exception as exc:
                revoked=False; logger.warning('Google token revocation failed: %s',type(exc).__name__)
        ch.connected=False; ch.token_ciphertext=''
    db.commit(); return {'disconnected':True,'revoked_at_google':revoked,'note':'' if revoked is not False else 'The sign-in was deleted here, but Google could not confirm revocation. You can remove access at https://myaccount.google.com/permissions.'}

@router.get('/channels')
def channels(db:Session=Depends(get_db)):
    return [{'channel_id':c.channel_id,'title':c.title,'custom_url':c.custom_url,'thumbnail_url':c.thumbnail_url,'connected':c.connected,'signed_in':bool(c.token_ciphertext)} for c in db.query(YouTubeChannel).all()]

@router.post('/uploads')
def create_upload(body:UploadCreateRequest,db:Session=Depends(get_db)):
    payload=body.model_dump()
    required=['idempotency_key','video_path','title']
    if any(not str(payload.get(k,'')).strip() for k in required): raise HTTPException(422,'idempotency_key, video_path and title are required.')
    if db.query(UploadRequest).filter_by(idempotency_key=payload['idempotency_key']).first(): raise HTTPException(409,'Duplicate idempotency key. Reuse the existing upload request instead.')
    channel=db.query(YouTubeChannel).filter_by(connected=True).first()
    if not channel: raise HTTPException(409,'Connect a YouTube channel before preparing an upload.')
    p,digest=_file_hash(payload['video_path']); privacy=payload.get('privacy_status','private')
    if privacy not in ('private','unlisted','public'): raise HTTPException(422,'privacy_status must be private, unlisted or public.')
    publish_at=str(payload.get('publish_at') or '')
    if publish_at:
        if not _future(publish_at): raise HTTPException(422,'publish_at must be a future timezone-aware ISO 8601 timestamp.')
        if privacy!='private': raise HTTPException(422,'Scheduled YouTube videos must be uploaded as private with a future publishAt value.')
    _refuse_duplicate(db,digest,channel.channel_id,None,body.allow_duplicate)
    thumb=''
    if payload.get('thumbnail_path'):
        tp=_inside_storage(payload['thumbnail_path'],'Thumbnail')
        if tp.suffix.lower() not in ('.jpg','.jpeg','.png'): raise HTTPException(400,'Thumbnail must be JPG or PNG.')
        if tp.stat().st_size>2*1024*1024: raise HTTPException(400,'Thumbnail must be 2 MB or smaller.')
        thumb=str(tp)
    row=UploadRequest(idempotency_key=payload['idempotency_key'],channel_id=channel.channel_id,video_path=str(p),file_sha256=digest,title=payload['title'].strip(),description=payload.get('description',''),tags_json=json.dumps(payload.get('tags',[])),category_id=str(payload.get('category_id','27')),privacy_status=privacy,publish_at=publish_at,thumbnail_path=thumb,playlist_id=payload.get('playlist_id',''),allow_duplicate=body.allow_duplicate,synthetic_media=body.synthetic_media,made_for_kids=body.made_for_kids,captions_path=_captions(p,db) if body.captions else '',captions_language=body.captions_language,approval_status='pending',upload_status='awaiting_approval')
    db.add(row); db.commit(); db.refresh(row)
    return _upload_dict(row)

def _captions(video,db):
    """The subtitles of the render, saved next to it as .srt when it was made."""
    srt=Path(video).with_suffix('.srt')
    if not srt.is_file(): raise HTTPException(409,'This video has no subtitle file. Turn subtitles on and render it again, or upload without captions.')
    return str(srt)

def _required_phrase(x): return 'APPROVE PUBLIC UPLOAD' if x.privacy_status=='public' or x.publish_at else 'APPROVE VIDEO UPLOAD'

def _upload_dict(x): return {'id':x.id,'idempotency_key':x.idempotency_key,'channel_id':x.channel_id,'video_path':x.video_path,'title':x.title,'description':x.description,'tags':json.loads(x.tags_json or '[]'),'thumbnail_path':x.thumbnail_path,'playlist_id':x.playlist_id,'approved_by':x.approved_by,'required_phrase':_required_phrase(x),'privacy_status':x.privacy_status,'publish_at':x.publish_at,'allow_duplicate':x.allow_duplicate,'synthetic_media':x.synthetic_media,'made_for_kids':x.made_for_kids,'captions':bool(x.captions_path),'captions_language':x.captions_language,'can_resume':bool(x.resume_uri) and x.upload_status=='unknown','youtube_url':f'https://youtu.be/{x.youtube_video_id}' if x.youtube_video_id else '','approval_status':x.approval_status,'upload_status':x.upload_status,'progress':x.progress,'youtube_video_id':x.youtube_video_id,'error':x.error,'created_at':x.created_at.isoformat() if x.created_at else None}

EDITABLE=('awaiting_approval','approved','failed')

@router.patch('/uploads/{upload_id}')
def edit_upload(upload_id:int,body:UploadEditRequest,db:Session=Depends(get_db)):
    row=db.get(UploadRequest,upload_id)
    if not row: raise HTTPException(404,'Upload request not found.')
    if row.upload_status not in EDITABLE: raise HTTPException(409,f'This upload is already {row.upload_status}.')
    values=body.model_dump(exclude_unset=True)
    privacy=values.get('privacy_status') or row.privacy_status; publish_at=values.get('publish_at',row.publish_at) or ''
    if publish_at and (not _future(publish_at) or privacy!='private'): raise HTTPException(422,'A scheduled video must be private and have a future time with a time zone.')
    if (asset_id:=values.pop('thumbnail_asset_id',None)) is not None:
        from app.models.production import MediaAsset
        asset=db.get(MediaAsset,asset_id); path=_inside_storage(asset.path,'Thumbnail') if asset else None
        if not path or path.suffix.lower() not in ('.jpg','.jpeg','.png') or path.stat().st_size>2*1024*1024: raise HTTPException(422,'Choose a JPG or PNG thumbnail of 2 MB or less.')
        row.thumbnail_path=str(path)
    if 'tags' in values: row.tags_json=json.dumps(values.pop('tags') or [])
    for k,v in values.items():
        if v is not None or k=='synthetic_media': setattr(row,k,v)
    row.publish_at=publish_at; row.approval_status='pending'; row.approved_at=None; row.upload_status='awaiting_approval'; db.commit(); db.refresh(row)
    return _upload_dict(row)

@router.get('/uploads')
def list_uploads(db:Session=Depends(get_db)): return [_upload_dict(x) for x in db.query(UploadRequest).order_by(UploadRequest.id.desc()).all()]

@router.post('/uploads/{upload_id}/approve')
def approve_upload(upload_id:int,body:UploadApproveRequest,db:Session=Depends(get_db)):
    payload=body.model_dump()
    row=db.get(UploadRequest,upload_id)
    if not row: raise HTTPException(404,'Upload request not found.')
    required=_required_phrase(row)
    if row.upload_status in ('uploading','uploaded','unknown'): raise HTTPException(409,f'This upload is already {row.upload_status}.')
    if payload.get('confirmation')!=required: raise HTTPException(400,f'Type exactly: {required}')
    if not str(payload.get('approved_by','')).strip(): raise HTTPException(422,'approved_by is required for the audit trail.')
    if row.publish_at and not _future(row.publish_at): raise HTTPException(409,'The scheduled time has passed. Delete this request and prepare a new one.')
    _,digest=_file_hash(row.video_path)
    if digest!=row.file_sha256: raise HTTPException(409,'Video file changed after request creation. Create a new upload request and approve it again.')
    if body.synthetic_media is not None: row.synthetic_media=body.synthetic_media
    if body.made_for_kids is not None: row.made_for_kids=body.made_for_kids
    db.commit()
    from app.compliance import checks as gate
    report=gate.run_for_upload(db,row)
    report.acknowledged_json=sorted({*(report.acknowledged_json or []),*body.acknowledged}); report.reviewed_by=payload['approved_by'].strip()[:160]; db.commit()
    if problem:=gate.problem(report): raise HTTPException(409,problem)
    row.approval_status='approved'; row.approval_phrase=required; row.approved_by=payload['approved_by'].strip(); row.approved_at=datetime.now(timezone.utc); row.upload_status='approved'; db.commit(); db.refresh(row); return _upload_dict(row)

def _reopen(row,db,status,message):
    """An approval that no longer holds goes back to the owner instead of leaving a request nobody can approve."""
    row.approval_status='pending'; row.approved_at=None; row.upload_status='awaiting_approval'; row.error=message; db.commit()
    raise HTTPException(status,message)

def start_upload(row,db):
    """Check every safeguard, then claim the request so it can only ever be sent once."""
    if row.upload_status=='unknown': raise HTTPException(409,'Upload outcome is unknown. Check YouTube Studio and reconcile the video ID before retrying to avoid a duplicate public upload.')
    if row.approval_status!='approved' or not row.approved_at: raise HTTPException(403,'Human approval is required before upload.')
    # A scheduled video becomes public by itself, so its approval is as short-lived as a public one.
    if (row.privacy_status=='public' or row.publish_at) and (datetime.now(timezone.utc)-row.approved_at.replace(tzinfo=timezone.utc)).total_seconds()>600: _reopen(row,db,403,'Public-upload approval expired after 10 minutes. Review and approve again immediately before upload.')
    if row.publish_at and not _future(row.publish_at): _reopen(row,db,409,'The scheduled time has passed. Delete this request and prepare a new one.')
    from app.production.engine import release_problem
    if problem:=release_problem(row.video_path,db): _reopen(row,db,409,f'{problem} Fix the rights record or render again before uploading.')
    from app.compliance import checks as gate
    if problem:=gate.problem(gate.run_for_upload(db,row)): _reopen(row,db,409,problem)
    _,digest=_file_hash(row.video_path)
    if digest!=row.file_sha256: raise HTTPException(409,'Video changed after approval; prepare and approve a new request.')
    if not db.query(YouTubeChannel).filter_by(channel_id=row.channel_id,connected=True).first(): raise HTTPException(409,'The channel for this upload is not connected.')
    _refuse_duplicate(db,row.file_sha256,row.channel_id,row.id,row.allow_duplicate)
    claimed=db.execute(update(UploadRequest).where(UploadRequest.id==row.id,UploadRequest.upload_status.in_(('approved','failed'))).values(upload_status='uploading',progress=0,error='')).rowcount
    db.commit(); db.refresh(row)
    if not claimed: raise HTTPException(409,f'This upload is already {row.upload_status}.')

def _definite_failure(exc):
    """True when YouTube answered with a rejection, so no video can exist."""
    status=getattr(getattr(exc,'resp',None),'status',None)
    return status is not None and 400<=int(status)<500 and int(status) not in (408,)

def perform_upload(upload_id,resume=False):
    """Send one claimed upload. An interrupted transfer becomes 'unknown' and is never restarted automatically.
    With `resume`, YouTube is asked how much of the same upload session arrived, so no second video can appear."""
    with SessionLocal() as db:
        row=db.get(UploadRequest,upload_id)
        if not row: raise PermanentError('Upload request not found.')
        if row.youtube_video_id: return _upload_dict(row)
        if row.upload_status!='uploading': raise PermanentError(f'Upload is {row.upload_status}, not ready to send.')
        def fail(status,message):
            row.upload_status=status; row.error=redact(message)[:2000]
            if status=='failed': row.approval_status='pending'; row.approved_at=None  # one approval covers one attempt
            db.commit(); raise PermanentError(row.error)
        try:
            creds=_credentials(db.query(YouTubeChannel).filter_by(channel_id=row.channel_id,connected=True).first(),db)
            _,_,build,MediaFileUpload=_load_google(); yt=build('youtube','v3',credentials=creds,cache_discovery=False)
            body={'snippet':{'title':row.title,'description':row.description,'tags':json.loads(row.tags_json),'categoryId':row.category_id},'status':{'privacyStatus':row.privacy_status,'selfDeclaredMadeForKids':row.made_for_kids,'containsSyntheticMedia':bool(row.synthetic_media)}}
            if row.publish_at: body['status']['publishAt']=row.publish_at
            media=MediaFileUpload(row.video_path,chunksize=8*1024*1024,resumable=True)
            request=yt.videos().insert(part='snippet,status',body=body,media_body=media)
            if resume:
                request.resumable_uri=decrypt(row.resume_uri); request._in_error_state=True  # makes the client ask for the received range first
        except HTTPException as exc: fail('unknown' if resume else 'failed',str(exc.detail))
        except Exception as exc: fail('unknown' if resume else 'failed',f'The upload could not start: {exc}')
        try:
            response=None
            while response is None:
                chunk_status,response=request.next_chunk(num_retries=5)
                if (uri:=getattr(request,'resumable_uri',None)) and isinstance(uri,str) and not row.resume_uri: row.resume_uri=encrypt(uri); db.commit()
                if chunk_status is not None:
                    row.progress=max(0,min(99,int(chunk_status.progress()*100))); db.commit()
                    if (ctx:=current_job()) and not ctx.cancelled(): ctx.progress(row.progress,'Uploading to YouTube')
            row.youtube_video_id=response['id']; row.upload_status='uploaded'; row.progress=100; row.resume_uri=''; db.commit()
        except Exception as exc:
            if _definite_failure(exc):
                row.resume_uri=''
                # An expired session does not prove that no video was made, so a resumed upload stays unsettled.
                fail('unknown' if resume else 'failed',f'YouTube rejected the upload: {exc}'+(' Check YouTube Studio, then settle this upload.' if resume else ''))
            fail('unknown',f'YouTube upload outcome is unknown ({type(exc).__name__}: {exc}). Check YouTube Studio and reconcile before retrying; automatic retry is blocked to prevent duplicate uploads.')
        problems=[]
        if row.thumbnail_path:
            try: yt.thumbnails().set(videoId=row.youtube_video_id,media_body=MediaFileUpload(row.thumbnail_path)).execute()
            except Exception as exc: problems.append(f'thumbnail: {exc}')
        if row.playlist_id:
            try: yt.playlistItems().insert(part='snippet',body={'snippet':{'playlistId':row.playlist_id,'resourceId':{'kind':'youtube#video','videoId':row.youtube_video_id}}}).execute()
            except Exception as exc: problems.append(f'playlist: {exc}')
        if row.captions_path:
            try: yt.captions().insert(part='snippet',body={'snippet':{'videoId':row.youtube_video_id,'language':row.captions_language,'name':'','isDraft':False}},media_body=MediaFileUpload(row.captions_path,mimetype='application/octet-stream')).execute()
            except Exception as exc: problems.append(f'captions: {exc}')
        if problems: row.error=redact('The video uploaded, but a follow-up step failed. '+'; '.join(problems))[:2000]; db.commit()
        db.refresh(row); return _upload_dict(row)

def _on_upload_stale(payload,final):
    with SessionLocal.begin() as db:
        row=db.get(UploadRequest,int(payload['upload_id']))
        if row and row.upload_status=='uploading':
            if payload.get('_cancelled'): row.upload_status='approved'; row.error='Cancelled before anything was sent.'
            else: mark_interrupted(db,row.id)

def mark_interrupted(db,upload_id):
    row=db.get(UploadRequest,upload_id or 0)
    if row and row.upload_status=='uploading': row.upload_status='unknown'; row.error='The application stopped during this upload. Check YouTube Studio and reconcile before retrying.'

def sweep_interrupted():
    """After a crash no running job may own an 'uploading' row any more. Its outcome is unknown, never 'still uploading'."""
    from app.core.job_queue import ACTIVE, DurableJob
    from app.models.orchestration import WorkflowProject
    with SessionLocal.begin() as db:
        owned=set()
        for j in db.query(DurableJob).filter(DurableJob.status.in_(ACTIVE),DurableJob.job_type.in_(('youtube_upload','workflow_run'))):
            if j.job_type=='youtube_upload': owned.add(j.ref_id)
            elif w:=db.get(WorkflowProject,j.ref_id or 0): owned.add((w.context_json or {}).get('upload_id'))
        for row in db.query(UploadRequest).filter_by(upload_status='uploading').all():
            if row.id not in owned: mark_interrupted(db,row.id)

register_handler('youtube_upload',lambda payload:perform_upload(int(payload['upload_id']),bool(payload.get('resume'))),lane='upload',on_stale=_on_upload_stale)

@router.post('/uploads/{upload_id}/upload')
def upload_video(upload_id:int,db:Session=Depends(get_db)):
    row=db.get(UploadRequest,upload_id)
    if not row: raise HTTPException(404,'Upload request not found.')
    if row.youtube_video_id: return _upload_dict(row)
    start_upload(row,db)
    job=enqueue_job(db,'youtube_upload',{'upload_id':row.id},ref_id=row.id,max_attempts=1,idempotency_key=f'upload:{row.id}')
    if not job_queue.worker.running:
        job_queue.run_job_by_id(job.id); db.refresh(row)
        if row.upload_status!='uploaded': raise HTTPException(502,row.error)
    return {**_upload_dict(row),'job_id':job.id}

@router.post('/uploads/{upload_id}/resume')
def resume_upload(upload_id:int,db:Session=Depends(get_db)):
    """Continue the same YouTube upload session after an interruption. Nothing is sent twice."""
    row=db.get(UploadRequest,upload_id)
    if not row: raise HTTPException(404,'Upload request not found.')
    if row.upload_status!='unknown' or not row.resume_uri: raise HTTPException(409,'This upload has no interrupted session to continue. Check YouTube Studio and settle it instead.')
    _,digest=_file_hash(row.video_path)
    if digest!=row.file_sha256: raise HTTPException(409,'The video file changed, so the interrupted upload cannot continue.')
    if not row.approved_at: raise HTTPException(403,'Human approval is required before upload.')
    claimed=db.execute(update(UploadRequest).where(UploadRequest.id==row.id,UploadRequest.upload_status=='unknown').values(upload_status='uploading',error='')).rowcount; db.commit()
    if not claimed: raise HTTPException(409,'This upload is already being handled.')
    job=enqueue_job(db,'youtube_upload',{'upload_id':row.id,'resume':True},ref_id=row.id,max_attempts=1,idempotency_key=f'upload:{row.id}')
    if not job_queue.worker.running: job_queue.run_job_by_id(job.id)
    db.refresh(row); return {**_upload_dict(row),'job_id':job.id}

def _youtube(db):
    creds=_credentials(db.query(YouTubeChannel).filter_by(connected=True).first(),db); _,_,build,_=_load_google()
    return build('youtube','v3',credentials=creds,cache_discovery=False)

@router.get('/videos/{video_id}')
def read_video(video_id:str,db:Session=Depends(get_db)):
    """The current title, text and visibility of a video on the connected channel."""
    if not re.fullmatch(r'[A-Za-z0-9_-]{5,64}',video_id): raise HTTPException(422,'That is not a video ID.')
    try: items=_youtube(db).videos().list(part='snippet,status,processingDetails',id=video_id).execute().get('items',[])
    except HTTPException: raise
    except Exception as exc: raise HTTPException(502,redact(f'YouTube did not answer: {exc}')[:400]) from exc
    if not items: raise HTTPException(404,'YouTube does not show this video on your channel.')
    v=items[0]; sn=v['snippet']; st=v.get('status',{})
    return {'video_id':video_id,'title':sn.get('title',''),'description':sn.get('description',''),'tags':sn.get('tags',[]),'privacy_status':st.get('privacyStatus',''),'publish_at':st.get('publishAt'),'upload_status':st.get('uploadStatus',''),'rejection_reason':st.get('rejectionReason') or st.get('failureReason') or '','synthetic_media':st.get('containsSyntheticMedia'),'url':f'https://youtu.be/{video_id}'}

@router.put('/videos/{video_id}')
def edit_video(video_id:str,body:VideoEditRequest,db:Session=Depends(get_db)):
    if not re.fullmatch(r'[A-Za-z0-9_-]{5,64}',video_id): raise HTTPException(422,'That is not a video ID.')
    yt=_youtube(db)
    try: items=yt.videos().list(part='snippet,status',id=video_id).execute().get('items',[])
    except Exception as exc: raise HTTPException(502,redact(f'YouTube did not answer: {exc}')[:400]) from exc
    if not items: raise HTTPException(404,'YouTube does not show this video on your channel.')
    sn,st=items[0]['snippet'],items[0]['status']
    if body.privacy_status=='public' and st.get('privacyStatus')!='public' and body.confirmation!='MAKE VIDEO PUBLIC': raise HTTPException(403,'Type exactly: MAKE VIDEO PUBLIC')
    # Fields left out of an update are reset by YouTube, so everything it returned is sent back with the changes.
    snippet={**{k:sn[k] for k in ('categoryId','defaultLanguage','defaultAudioLanguage') if k in sn},'title':body.title,'description':body.description,'tags':body.tags}
    status={**{k:st[k] for k in ('embeddable','license','publicStatsViewable','selfDeclaredMadeForKids','containsSyntheticMedia') if k in st},'privacyStatus':body.privacy_status}
    if st.get('publishAt') and body.privacy_status=='private': status['publishAt']=st['publishAt']
    try: yt.videos().update(part='snippet,status',body={'id':video_id,'snippet':snippet,'status':status}).execute()
    except Exception as exc: raise HTTPException(502,redact(f'YouTube rejected the change: {exc}')[:400]) from exc
    from app.core.audit import audit
    audit('video.edited',video_id,f'visibility {body.privacy_status}')
    return {'video_id':video_id,**body.model_dump(exclude={'confirmation'}),'url':f'https://youtu.be/{video_id}'}

@router.post('/channels/{channel_id}/select')
def select_channel(channel_id:str,db:Session=Depends(get_db)):
    row=db.query(YouTubeChannel).filter_by(channel_id=channel_id).first()
    if not row: raise HTTPException(404,'Channel not found.')
    if not row.token_ciphertext: raise HTTPException(409,'The sign-in of this channel was removed. Connect it again.')
    if db.query(UploadRequest).filter_by(upload_status='uploading').count(): raise HTTPException(409,'Wait until the running upload has finished.')
    db.query(YouTubeChannel).filter(YouTubeChannel.channel_id!=channel_id).update({'connected':False}); row.connected=True; db.commit()
    return {'channel_id':row.channel_id,'title':row.title,'connected':True}

@router.delete('/uploads/{upload_id}')
def delete_upload(upload_id:int,db:Session=Depends(get_db)):
    row=db.get(UploadRequest,upload_id)
    if not row: raise HTTPException(404,'Upload request not found.')
    if row.upload_status in ('uploading','uploaded','unknown'): raise HTTPException(409,f'An upload that is {row.upload_status} is kept as a record and cannot be deleted.')
    trash.put(db,'upload draft',row.title,[row])
    return {'deleted':True,'id':upload_id}

@router.post('/uploads/{upload_id}/reconcile')
def reconcile_upload(upload_id:int,body:UploadReconcileRequest,db:Session=Depends(get_db)):
    row=db.get(UploadRequest,upload_id)
    if not row: raise HTTPException(404,'Upload request not found.')
    if body.not_uploaded:
        if row.upload_status!='unknown': raise HTTPException(409,'Only uploads with an unknown outcome can be reconciled.')
        row.upload_status='awaiting_approval'; row.approval_status='pending'; row.approved_at=None; row.error='Owner confirmed in YouTube Studio that no video was created. Approve again to retry.'; db.commit(); return _upload_dict(row)
    video_id=body.youtube_video_id.strip()
    if not video_id: raise HTTPException(422,'youtube_video_id is required after checking YouTube Studio.')
    if not re.fullmatch(r'[A-Za-z0-9_-]{5,64}', video_id):
        raise HTTPException(422,'youtube_video_id must contain only letters, digits, underscores, or hyphens (5-64 chars).')
    if row.upload_status!='unknown': raise HTTPException(409,'Only uploads with an unknown outcome can be reconciled.')
    row.youtube_video_id=video_id; row.upload_status='uploaded'; row.progress=100; row.error='Manually reconciled by owner after checking YouTube Studio.'; db.commit(); db.refresh(row); return _upload_dict(row)

@router.get('/quota')
def quota(): return {'status':'not_retrievable_via_standard_channel_api','upload_quota_note':'Check Google Cloud Console > APIs & Services > YouTube Data API v3 quotas. A successful videos.insert upload uses the dedicated upload quota bucket; daily limits are project-specific.','console_url':'https://console.cloud.google.com/apis/api/youtube.googleapis.com/quotas'}

@router.get('/playlists')
def playlists(db:Session=Depends(get_db)):
    ch=db.query(YouTubeChannel).filter_by(connected=True).first(); creds=_credentials(ch,db); _,_,build,_=_load_google(); yt=build('youtube','v3',credentials=creds,cache_discovery=False)
    data=yt.playlists().list(part='snippet,status',mine=True,maxResults=50).execute()
    return [{'id':x['id'],'title':x['snippet']['title'],'privacy_status':x.get('status',{}).get('privacyStatus')} for x in data.get('items',[])]

@router.post('/playlists')
def create_playlist(body:PlaylistCreateRequest,db:Session=Depends(get_db)):
    payload=body.model_dump()
    title=str(payload.get('title','')).strip()
    if not title: raise HTTPException(422,'Playlist title is required.')
    ch=db.query(YouTubeChannel).filter_by(connected=True).first(); creds=_credentials(ch,db); _,_,build,_=_load_google(); yt=build('youtube','v3',credentials=creds,cache_discovery=False)
    if not _granted(ch,MANAGE_SCOPE): raise HTTPException(403,'Reconnect the channel to allow playlist changes. The current sign-in does not include that permission.')
    result=yt.playlists().insert(part='snippet,status',body={'snippet':{'title':title,'description':payload.get('description','')},'status':{'privacyStatus':payload.get('privacy_status','private')}}).execute()
    return {'id':result['id'],'title':result['snippet']['title']}

def _to_int(value, field: str, default: int = 0) -> int:
    try:
        return int(default if value is None or value == '' else value)
    except (TypeError, ValueError):
        raise HTTPException(422, f'{field} must be a valid integer.')

def _to_float(value, field: str, default: float = 0.0) -> float:
    try:
        return float(default if value is None or value == '' else value)
    except (TypeError, ValueError):
        raise HTTPException(422, f'{field} must be a valid number.')

@router.post('/monetization/snapshot')
def save_snapshot(body:MonetizationSnapshotRequest,db:Session=Depends(get_db)):
    payload=body.model_dump()
    channel_id=str(payload.get('channel_id','manual')).strip() or 'manual'
    row=MonetizationSnapshot(channel_id=channel_id,channel_country=str(payload.get('channel_country','')).upper()[:2],subscribers=max(0,_to_int(payload.get('subscribers',0),'subscribers')),public_watch_hours_365d=max(0,_to_float(payload.get('public_watch_hours_365d',0),'public_watch_hours_365d')),public_shorts_views_90d=max(0,_to_int(payload.get('public_shorts_views_90d',0),'public_shorts_views_90d')),public_uploads_90d=max(0,_to_int(payload.get('public_uploads_90d',0),'public_uploads_90d')),ypp_status=payload.get('ypp_status','unknown'),verified_in_studio=bool(payload.get('verified_in_studio',False)),details_json={'source':'Entered by you',**{k:payload[k] for k in ('strikes','two_step','advanced_features','adsense_linked','terms_accepted') if payload[k] is not None}},notes=payload.get('notes',''))
    if row.ypp_status not in ('unknown','not_applied','applied','accepted','rejected'): raise HTTPException(422,'Invalid YPP status.')
    db.add(row); db.commit(); db.refresh(row); return _snapshot_dict(row)

EXPANDED_YPP_COUNTRIES={'DZ','AS','AR','AW','AU','AT','BH','BY','BE','BM','BO','BA','BR','BG','CA','KY','CL','CO','CR','HR','CY','CZ','DK','DO','EC','EG','SV','EE','FI','FR','GF','PF','DE','GR','GP','GU','GT','HN','HK','HU','IS','IN','ID','IE','IL','IT','JP','JO','KE','KW','LV','LB','LI','LT','LU','MK','MY','MT','MA','MX','NL','NZ','NI','NG','MP','NO','OM','PA','PG','PE','PH','PL','PT','PR','PY','QA','RO','SA','SN','RS','SG','SK','SI','ZA','KR','ES','SE','CH','TW','TH','TR','TC','UG','AE','GB','US','UY','VI','VN'}

def _snapshot_dict(s):
    country=(s.channel_country or '').upper()
    expanded_available=country in EXPANDED_YPP_COUNTRIES
    early=expanded_available and s.subscribers>=500 and s.public_uploads_90d>=3 and (s.public_watch_hours_365d>=3000 or s.public_shorts_views_90d>=3000000)
    from app.compliance.ypp import full_rule
    from datetime import date
    rule=full_rule(date.today())  # the published thresholds rise on 1 February 2027
    ads=s.subscribers>=rule['subscribers'] and (s.public_watch_hours_365d>=rule['hours'] or s.public_shorts_views_90d>=rule['shorts'])
    note='Threshold signals are not an eligibility determination. Verify valid public metrics, policy compliance and the Earn tab in YouTube Studio.'
    if country=='NP': note+=' Nepal is listed for the standard YouTube Partner Program, but is not currently listed for the expanded 500-subscriber early-access tier; do not use that tier for a Nepal-based channel.'
    elif not country: note+=' Set the channel country to evaluate whether the expanded early-access tier is available.'
    return {'id':s.id,'channel_id':s.channel_id,'channel_country':country,'expanded_ypp_available':expanded_available,'subscribers':s.subscribers,'public_watch_hours_365d':s.public_watch_hours_365d,'public_shorts_views_90d':s.public_shorts_views_90d,'public_uploads_90d':s.public_uploads_90d,'ypp_status':s.ypp_status,'verified_in_studio':s.verified_in_studio,'early_threshold_signal':early,'ads_threshold_signal':ads,'monetization_claim':'accepted_and_verified' if s.ypp_status=='accepted' and s.verified_in_studio else 'not_verified','note':note}

@router.get('/monetization/status')
def monetization_status(db:Session=Depends(get_db)):
    s=db.query(MonetizationSnapshot).order_by(MonetizationSnapshot.id.desc()).first()
    return _snapshot_dict(s) if s else {'ypp_status':'unknown','monetization_claim':'not_verified','early_threshold_signal':False,'ads_threshold_signal':False,'note':'No channel eligibility snapshot recorded. Connect channel and enter verified YouTube Studio Earn-tab metrics.'}

@router.post('/opportunities')
def add_opportunity(body:OpportunityCreateRequest,db:Session=Depends(get_db)):
    payload=body.model_dump()
    typ=payload.get('type','sponsorship')
    if typ not in ('youtube_ads','affiliate','sponsorship','digital_product','service','membership'): raise HTTPException(422,'Unsupported opportunity type.')
    name=str(payload.get('name','')).strip()
    if not name: raise HTTPException(422,'Opportunity name is required.')
    x=BusinessOpportunity(type=typ,name=name,partner=payload.get('partner',''),status=payload.get('status','prospecting'),estimated_value=_to_float(payload.get('estimated_value',0),'estimated_value'),clicks=max(0,_to_int(payload.get('clicks',0),'clicks')),conversions=max(0,_to_int(payload.get('conversions',0),'conversions')),currency=payload.get('currency','USD'),url=payload.get('url',''),notes=payload.get('notes',''),channel_id=payload.get('channel_id',''))
    db.add(x); db.commit(); db.refresh(x); return _opp_dict(x)

def _opp_dict(x): return {'id':x.id,'type':x.type,'name':x.name,'partner':x.partner,'status':x.status,'estimated_value':x.estimated_value,'clicks':x.clicks,'conversions':x.conversions,'conversion_rate':round((x.conversions/x.clicks*100),2) if x.clicks else None,'currency':x.currency,'url':x.url,'notes':x.notes,'channel_id':x.channel_id}
@router.get('/opportunities')
def list_opportunities(db:Session=Depends(get_db)): return [_opp_dict(x) for x in db.query(BusinessOpportunity).order_by(BusinessOpportunity.id.desc()).all()]

@router.delete('/opportunities/{opp_id}')
def delete_opportunity(opp_id:int,db:Session=Depends(get_db)):
    row=db.get(BusinessOpportunity,opp_id)
    if not row: raise HTTPException(404,'Opportunity not found.')
    trash.put(db,'opportunity',getattr(row,'title','') or getattr(row,'name','') or f'Opportunity {opp_id}',[row])
    return {'deleted':True,'id':opp_id}

@router.post('/revenue')
def add_revenue(body:RevenueCreateRequest,db:Session=Depends(get_db)):
    payload=body.model_dump()
    x=RevenueRecord(platform=body.platform,source=payload.get('source','manual'),amount=_to_float(payload.get('amount',0),'amount'),currency=payload.get('currency','USD'),period=payload.get('period',''),video_id=payload.get('video_id',''),campaign=payload.get('campaign',''),evidence=payload.get('evidence','manual'),notes=payload.get('notes',''),channel_id=payload.get('channel_id',''))
    if x.amount<0: raise HTTPException(422,'Revenue amount cannot be negative.')
    db.add(x); db.commit(); db.refresh(x); return _revenue_dict(x)
def _revenue_dict(x): return {'id':x.id,'source':x.source,'platform':x.platform,'amount':x.amount,'currency':x.currency,'period':x.period,'video_id':x.video_id,'campaign':x.campaign,'evidence':x.evidence,'notes':x.notes}
@router.get('/revenue')
def list_revenue(db:Session=Depends(get_db)): return [_revenue_dict(x) for x in db.query(RevenueRecord).order_by(RevenueRecord.id.desc()).all()]

@router.delete('/revenue/{rev_id}')
def delete_revenue(rev_id:int,db:Session=Depends(get_db)):
    row=db.get(RevenueRecord,rev_id)
    if not row: raise HTTPException(404,'Revenue record not found.')
    trash.put(db,'revenue record',f'Revenue {rev_id}',[row])
    return {'deleted':True,'id':rev_id}

@router.post('/costs')
def add_cost(body:CostCreateRequest,db:Session=Depends(get_db)):
    payload=body.model_dump()
    x=CostRecord(category=payload.get('category','production'),amount=_to_float(payload.get('amount',0),'amount'),currency=payload.get('currency','USD'),period=payload.get('period',''),video_id=payload.get('video_id',''),description=payload.get('description',''))
    if x.amount<0: raise HTTPException(422,'Cost amount cannot be negative.')
    db.add(x); db.commit(); db.refresh(x); return {'id':x.id,'category':x.category,'amount':x.amount,'currency':x.currency,'period':x.period,'video_id':x.video_id,'description':x.description}
@router.get('/costs')
def list_costs(db:Session=Depends(get_db)):
    return [{'id':x.id,'category':x.category,'amount':x.amount,'currency':x.currency,'period':x.period,'video_id':x.video_id,'description':x.description} for x in db.query(CostRecord).order_by(CostRecord.id.desc()).all()]

@router.delete('/costs/{cost_id}')
def delete_cost(cost_id:int,db:Session=Depends(get_db)):
    row=db.get(CostRecord,cost_id)
    if not row: raise HTTPException(404,'Cost record not found.')
    trash.put(db,'cost record',f'Cost {cost_id}',[row])
    return {'deleted':True,'id':cost_id}

@router.get('/business-summary')
def business_summary(db:Session=Depends(get_db)):
    from sqlalchemy import func
    rev=db.query(RevenueRecord.currency,func.sum(RevenueRecord.amount)).group_by(RevenueRecord.currency).all(); costs=db.query(CostRecord.currency,func.sum(CostRecord.amount)).group_by(CostRecord.currency).all()
    return {'revenue_by_currency':{c:float(v or 0) for c,v in rev},'cost_by_currency':{c:float(v or 0) for c,v in costs},'published_uploads':db.query(UploadRequest).filter(UploadRequest.youtube_video_id!='').count(),'opportunities':db.query(BusinessOpportunity).count(),'revenue_records':db.query(RevenueRecord).count(),'cost_records':db.query(CostRecord).count(),'note':'Totals are grouped by currency; no cross-currency conversion is performed.'}


@router.post('/preflight')
def preflight_check(body:PreflightRequest):
    checks=[]
    title=body.title.strip()
    desc=body.description.strip()
    checks.append({'check':'title_length','passed':3<=len(title)<=100,'value':len(title),'note':'YouTube titles must be 1-100 characters (3+ recommended).'})
    checks.append({'check':'description_length','passed':len(desc)<=5000,'value':len(desc),'note':'YouTube descriptions must be <= 5000 characters.'})
    hashtags=re.findall(r'#[A-Za-z0-9_]+',desc)
    checks.append({'check':'hashtag_count','passed':len(hashtags)<=15,'value':len(hashtags),'note':'Keep hashtags <= 15 (YouTube ignores all hashtags above 15).'})
    tag_chars=sum(len(t) for t in body.tags)
    checks.append({'check':'tags_length','passed':tag_chars<=500,'value':tag_chars,'note':'Combined tags must stay <= 500 characters.'})
    if body.publish_at:
        sched_ok=False
        try:
            dt=datetime.fromisoformat(body.publish_at.replace('Z','+00:00'))
            sched_ok=dt.tzinfo is not None and dt>datetime.now(timezone.utc) and body.privacy_status=='private'
        except ValueError: pass
        checks.append({'check':'schedule_valid','passed':sched_ok,'value':body.publish_at,'note':'Scheduled publish_at requires a future timezone-aware timestamp and private visibility.'})
    if body.video_path.strip():
        try:
            vp,digest=_file_hash(body.video_path)
            sidecar=vp.with_suffix('.rights.json')
            has_sidecar=sidecar.is_file()
            checks.append({'check':'media_valid_mp4','passed':True,'value':digest[:12],'note':'MP4 verified inside storage with FFprobe.'})
            checks.append({'check':'rights_sidecar_present','passed':has_sidecar,'value':has_sidecar,'note':'Render .rights.json sidecar confirms asset provenance.'})
        except HTTPException as exc:
            checks.append({'check':'media_valid_mp4','passed':False,'value':exc.detail,'note':'Video failed local storage/FFprobe validation.'})
    checks.append({'check':'public_human_approval_reminder','passed':True,'value':body.privacy_status,'note':'Public uploads always require explicit approval phrase and SHA-256 match.'})
    all_ok=all(c['passed'] for c in checks)
    return {'ready':all_ok,'passed_count':sum(1 for c in checks if c['passed']),'total_checks':len(checks),'checks':checks}

@router.get('/analytics/revenue')
def analytics_revenue(start_date:str,end_date:str,db:Session=Depends(get_db)):
    try:
        from datetime import date
        a=date.fromisoformat(start_date); b=date.fromisoformat(end_date)
        if b<a or (b-a).days>365: raise ValueError()
    except ValueError: raise HTTPException(422,'Use valid ISO dates; end_date must be after start_date and range <= 365 days.')
    ch=db.query(YouTubeChannel).filter_by(connected=True).first(); creds=_credentials(ch,db)
    try:
        from googleapiclient.discovery import build
        api=build('youtubeAnalytics','v2',credentials=creds,cache_discovery=False)
        result=api.reports().query(ids='channel==MINE',startDate=start_date,endDate=end_date,metrics='estimatedRevenue,views,estimatedMinutesWatched',dimensions='day',sort='day').execute()
        headers=[x.get('name') for x in result.get('columnHeaders',[])]
        rows=[dict(zip(headers,row)) for row in result.get('rows',[])]
        return {'source':'YouTube Analytics API','verified_api_data':True,'currency':'USD (estimatedRevenue metric)', 'rows':rows,'note':'Estimated revenue is reported by YouTube Analytics and may be adjusted; this is not a final payment statement.'}
    except Exception as exc: raise HTTPException(502,'YouTube Analytics request failed. Confirm the channel permissions and yt-analytics-monetary.readonly scope.') from exc
