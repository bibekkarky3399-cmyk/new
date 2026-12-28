import json, os, statistics
from datetime import date, datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import func
from app.database.session import get_db
from app.models.analytics import VideoPerformance, StrategyMemory, AnalyticsReport
from app.models.publishing import YouTubeChannel
from app.analytics.schemas import (
    DateRangeRequest, RetentionSyncRequest, PerformanceImportRequest,
    StrategyAnalyzeRequest, WeeklyReportRequest, CsvImportRequest,
)

router = APIRouter(prefix='/api/analytics', tags=['analytics-learning'])

METRIC_FIELDS = {
    'views':'views','videoThumbnailImpressions':'impressions','videoThumbnailImpressionsClickRate':'ctr',
    'estimatedMinutesWatched':'watch_minutes','averageViewDuration':'average_view_duration',
    'subscribersGained':'subscribers_gained','subscribersLost':'subscribers_lost',
    'likes':'likes','comments':'comments','shares':'shares','estimatedRevenue':'estimated_revenue'
}

def _parse_period(start, end):
    try:
        a=date.fromisoformat(start); b=date.fromisoformat(end)
        if b<a or (b-a).days>365: raise ValueError()
        return a,b
    except ValueError: raise HTTPException(422,'Use ISO dates; end date must not precede start date and range must be <= 365 days.')

METRICS=('views','impressions','ctr','watch_minutes','average_view_duration','subscribers_gained','subscribers_lost','likes','comments','shares','estimated_revenue')

COUNTS=('views','impressions','subscribers_gained','subscribers_lost','likes','comments','shares')

def measured(x,field):
    """The recorded value, or None when it was never provided. An older row's zero is ambiguous, so it counts as unknown."""
    value=getattr(x,field)
    known=json.loads(x.measured_json) if x.measured_json else None
    return value if (field in known if known is not None else field=='views' or value) else None

def mark_measured(x,fields):
    known=json.loads(x.measured_json) if x.measured_json else [f for f in METRICS if measured(x,f) and x.id]
    x.measured_json=json.dumps(sorted({*known,*fields}))

def total(rows,field):
    values=[v for x in rows if (v:=measured(x,field)) is not None]
    return sum(values) if values else None

def average(rows,field):
    values=[v for x in rows if (v:=measured(x,field)) is not None]
    return statistics.mean(values) if values else None

def latest_per_video(rows):
    """One period per video. Stored periods overlap, so adding them up would count the same views again."""
    latest={}
    for x in sorted(rows,key=lambda r:(r.period_end,-int(r.period_start.replace('-','')))): latest[x.video_id]=x
    return list(latest.values())

def video_dict(x):
    return {'id':x.id,'video_id':x.video_id,'title':x.title,'published_at':x.published_at,'period_start':x.period_start,'period_end':x.period_end,**{f:measured(x,f) for f in METRICS},'traffic_sources':json.loads(x.traffic_sources_json or '{}'),'retention':json.loads(x.retention_json or '{}'),'packaging':json.loads(x.packaging_json or '{}'),'production_minutes':x.production_minutes or None,'data_source':x.data_source}

def _credentials(channel, db):
    from app.publishing.routes import _credentials as get_credentials
    return get_credentials(channel, db)

@router.get('/status')
def status(db:Session=Depends(get_db)):
    ch=db.query(YouTubeChannel).filter_by(connected=True).first()
    count=db.query(VideoPerformance).count()
    return {'channel_connected':bool(ch),'channel_id':ch.channel_id if ch else None,'stored_video_periods':count,'data_available':count>0,'note':'Analytics only includes metrics returned by YouTube or explicitly imported by the owner. Unavailable metrics remain unavailable.'}

def sync_period(start,end,db):
    """Fetch measured per-video results. Metrics the API does not return stay unknown."""
    _parse_period(start,end)
    ch=db.query(YouTubeChannel).filter_by(connected=True).first()
    if not ch: raise HTTPException(409,'Connect a YouTube channel before syncing analytics.')
    creds=_credentials(ch,db)
    try:
        from googleapiclient.discovery import build
        api=build('youtubeAnalytics','v2',credentials=creds,cache_discovery=False)
    except Exception as exc: raise HTTPException(503,'Google Analytics client is unavailable. Install backend requirements.') from exc
    collected={}; errors=[]
    # Metrics are fetched in compatible groups; unsupported metrics are recorded as unavailable.
    groups=[['views','estimatedMinutesWatched','averageViewDuration','subscribersGained','subscribersLost','likes','comments','shares'],['videoThumbnailImpressions','videoThumbnailImpressionsClickRate'],['estimatedRevenue']]
    for metrics in groups:
        try:
            res=api.reports().query(ids='channel==MINE',startDate=start,endDate=end,metrics=','.join(metrics),dimensions='video',sort='-'+metrics[0],maxResults=200).execute()
            headers=[h.get('name') for h in res.get('columnHeaders',[])]
            for raw in res.get('rows',[]):
                item=dict(zip(headers,raw)); vid=str(item.get('video',''))
                if vid: collected.setdefault(vid,{}).update(item)
        except Exception as exc: errors.append({'metrics':metrics,'reason':str(exc)[:300]})
    if not collected and errors: raise HTTPException(502,'YouTube Analytics returned no video metrics. Check date range, API access and channel activity.')
    # A click rate is a fraction in some API versions and a percentage in others; every value at or below 1 means fractions.
    rates=[float(x['videoThumbnailImpressionsClickRate']) for x in collected.values() if x.get('videoThumbnailImpressionsClickRate') is not None]
    scale=100 if rates and max(rates)<=1 else 1
    details={}
    try:
        yt=build('youtube','v3',credentials=creds,cache_discovery=False); ids=list(collected)
        for n in range(0,len(ids),50):
            for v in yt.videos().list(part='snippet',id=','.join(ids[n:n+50])).execute().get('items',[]): details[v['id']]=v['snippet']
    except Exception as exc: errors.append({'metrics':['titles'],'reason':str(exc)[:300]})
    for vid,item in collected.items():
        row=db.query(VideoPerformance).filter_by(channel_id=ch.channel_id,video_id=vid,period_start=start,period_end=end).first()
        if not row: row=VideoPerformance(channel_id=ch.channel_id,video_id=vid,period_start=start,period_end=end); db.add(row); db.flush()
        if vid in details: row.title=details[vid].get('title','')[:500]; row.published_at=details[vid].get('publishedAt','')[:40]
        got=[]
        for api_name,field in METRIC_FIELDS.items():
            if item.get(api_name) is not None:
                value=float(item[api_name])*(scale if field=='ctr' else 1)
                setattr(row,field,int(value) if isinstance(getattr(row,field),int) and value.is_integer() else value); got.append(field)
        mark_measured(row,got)
        row.data_source='youtube_analytics_api'; row.fetched_at=datetime.now(timezone.utc)
    db.commit()
    return {'saved_video_periods':len(collected),'period':{'start':start,'end':end},'source':'YouTube Analytics API','verified_api_data':True,'unavailable_metric_groups':errors,'note':'Metrics not returned by the API are shown as unavailable and are never estimated. YouTube data usually lags by two to three days.'}

@router.post('/sync')
def sync(body:DateRangeRequest, db:Session=Depends(get_db)):
    return sync_period(body.start_date,body.end_date,db)

@router.post('/import')
def import_performance(body:PerformanceImportRequest,db:Session=Depends(get_db)):
    payload=body.model_dump(exclude_none=True)
    required=['video_id','period_start','period_end']
    if any(not str(payload.get(k,'')).strip() for k in required): raise HTTPException(422,'video_id, period_start and period_end are required.')
    _parse_period(payload['period_start'],payload['period_end'])
    channel_id=str(payload.get('channel_id','manual'))
    row=db.query(VideoPerformance).filter_by(channel_id=channel_id,video_id=payload['video_id'],period_start=payload['period_start'],period_end=payload['period_end']).first()
    if not row: row=VideoPerformance(channel_id=channel_id,video_id=payload['video_id'],period_start=payload['period_start'],period_end=payload['period_end']); db.add(row); db.flush()
    numeric=['views','impressions','ctr','watch_minutes','average_view_duration','subscribers_gained','subscribers_lost','likes','comments','shares','estimated_revenue','production_minutes']
    for key in numeric:
        if key in payload and payload[key] is not None:
            value=float(payload[key])
            if value<0: raise HTTPException(422,f'{key} cannot be negative.')
            setattr(row,key,int(value) if key in ('views','impressions','subscribers_gained','subscribers_lost','likes','comments','shares') else value)
    mark_measured(row,[k for k in numeric if k in payload and k in METRICS])
    row.title=str(payload.get('title',row.title))[:500]; row.published_at=str(payload.get('published_at',''))
    row.traffic_sources_json=json.dumps(payload.get('traffic_sources',{})); row.retention_json=json.dumps(payload.get('retention',{})); row.packaging_json=json.dumps(payload.get('packaging',{})); row.data_source='manual_import'
    db.commit(); db.refresh(row)
    return video_dict(row)

@router.post('/import/csv')
def import_csv(body:CsvImportRequest,db:Session=Depends(get_db)):
    import csv, io
    reader=csv.DictReader(io.StringIO(body.csv_text.strip()))
    if not reader.fieldnames:
        raise HTTPException(422,'CSV must include a header row (e.g. video_id,title,period_start,period_end,views,...).')
    imported=0; errors=[]
    num_fields=('views','impressions','ctr','watch_minutes','average_view_duration','subscribers_gained','subscribers_lost','likes','comments','shares','estimated_revenue','production_minutes')
    for line_no, raw in enumerate(reader, start=2):
        vid=(raw.get('video_id') or raw.get('Video ID') or '').strip()
        p_start=(raw.get('period_start') or body.default_period_start or '').strip()
        p_end=(raw.get('period_end') or body.default_period_end or '').strip()
        if not vid or not p_start or not p_end:
            errors.append({'row':line_no,'reason':'Missing video_id, period_start, or period_end.'}); continue
        try:
            _parse_period(p_start,p_end)
            values={}
            for k in num_fields:
                v=str(raw.get(k) or '').replace(',','').strip()
                if v:
                    val=float(v)
                    if not 0<=val<float('inf'): raise ValueError(f'{k} must be zero or more')
                    values[k]=int(val) if k in COUNTS else val
            # Nothing is stored until the whole line is valid, so a skipped line really is skipped.
            if not values: raise ValueError('The row has no metrics')
            row=db.query(VideoPerformance).filter_by(channel_id=body.channel_id,video_id=vid,period_start=p_start,period_end=p_end).first()
            if not row:
                row=VideoPerformance(channel_id=body.channel_id,video_id=vid,period_start=p_start,period_end=p_end); db.add(row); db.flush()
            title=(raw.get('title') or raw.get('Video title') or row.title or '').strip()
            row.title=title[:500]
            for k,val in values.items(): setattr(row,k,val)
            mark_measured(row,[k for k in values if k in METRICS])
            row.data_source='csv_import'
            imported+=1
        except (HTTPException,ValueError) as exc:
            errors.append({'row':line_no,'reason':str(getattr(exc,'detail',exc))[:180]})
    db.commit()
    return {'imported':imported,'skipped':len(errors),'errors':errors[:25]}

@router.get('/videos')
def videos(start_date:str|None=None,end_date:str|None=None,db:Session=Depends(get_db)):
    q=db.query(VideoPerformance)
    if start_date: q=q.filter(VideoPerformance.period_start>=start_date)
    if end_date: q=q.filter(VideoPerformance.period_end<=end_date)
    return [video_dict(x) for x in q.order_by(VideoPerformance.views.desc()).all()]

@router.get('/overview')
def overview(db:Session=Depends(get_db)):
    stored=db.query(VideoPerformance).all(); rows=latest_per_video(stored)
    if not rows: return {'video_count':0,'metrics':{},'comparisons':[],'message':'No analytics data yet. Connect a channel and sync YouTube Analytics, or import historical video metrics.'}
    totals={k:total(rows,k) for k in ['views','impressions','watch_minutes','subscribers_gained','subscribers_lost','likes','comments','shares','estimated_revenue']}
    totals['average_view_duration_seconds']=average(rows,'average_view_duration')
    totals['ctr_mean']=average(rows,'ctr')
    comparisons=sorted([video_dict(x) for x in rows],key=lambda x:x['views'] or 0,reverse=True)
    return {'video_count':len(rows),'period_count':len(stored),'metrics':totals,'comparisons':comparisons,'data_sources':sorted(set(x.data_source for x in rows)),'caveat':'Totals use the latest stored period of each video, so videos may cover different dates. Correlation does not establish causation.'}

def _parse_int(value, field: str, default: int = 0) -> int:
    try:
        return int(default if value is None or value == '' else value)
    except (TypeError, ValueError):
        raise HTTPException(422, f'{field} must be a valid integer.')

def _run_strategy_analysis(payload: dict, db: Session, persist_memory: bool = True):
    min_sample = max(3, min(20, _parse_int(payload.get('minimum_video_sample', 5), 'minimum_video_sample', 5)))
    rows=db.query(VideoPerformance).all()
    distinct={x.video_id for x in rows}
    findings=[]
    if len(distinct)<min_sample:
        findings.append({'type':'insufficient_data','message':f'Only {len(distinct)} distinct videos have performance records; at least {min_sample} are required for pattern-level recommendations.','confidence':'low','action':'Collect more comparable video results before changing strategy.'})
    else:
        # Use latest period row per video to avoid counting duplicate snapshots repeatedly.
        latest={}
        for x in rows:
            if x.video_id not in latest or x.period_end>latest[x.video_id].period_end: latest[x.video_id]=x
        vals=list(latest.values()); med_views=statistics.median(x.views for x in vals); med_avd=statistics.median([x.average_view_duration for x in vals if x.average_view_duration>0]) if any(x.average_view_duration>0 for x in vals) else 0
        med_ctr=statistics.median([x.ctr for x in vals if measured(x,'ctr') is not None]) if any(measured(x,'ctr') is not None for x in vals) else None
        above=[x for x in vals if x.views>med_views]; below=[x for x in vals if x.views<med_views]
        findings.append({'type':'observed_pattern','message':f'{len(above)} videos are above the median views ({med_views:.0f}); {len(below)} are below.','confidence':'descriptive','action':'Review topic, audience, traffic mix and packaging for these groups; do not infer a single cause.'})
        if med_ctr is not None: findings.append({'type':'packaging_signal','message':f'Median recorded impressions CTR is {med_ctr:.2f}%.','confidence':'descriptive','action':'Compare titles and thumbnails within similar traffic sources and topic cohorts; avoid universal CTR targets.'})
        if med_avd: findings.append({'type':'retention_signal','message':f'Median average view duration is {med_avd:.1f} seconds.','confidence':'descriptive','action':'Inspect retention curves and opening segments before changing hooks or pacing.'})
        engagement=[]; conversion=[]; efficiency=[]
        for v in vals:
            if v.views>0:
                if all(measured(v,k) is not None for k in ('likes','comments','shares')): engagement.append((v.likes+v.comments+v.shares)/v.views*100)
                if measured(v,'subscribers_gained') is not None: conversion.append(v.subscribers_gained/v.views*100)
            if v.production_minutes>0:
                efficiency.append(v.views/(v.production_minutes/60))
        if engagement: findings.append({'type':'viewer_satisfaction_proxy','message':f'Median recorded likes + comments + shares per view is {statistics.median(engagement):.2f}%.','confidence':'descriptive','action':'Treat this as an interaction proxy, not a direct satisfaction measure; read comments and survey/context signals.'})
        if conversion: findings.append({'type':'subscriber_conversion','message':f'Median subscribers gained per 100 views is {statistics.median(conversion):.2f}.','confidence':'descriptive','action':'Compare audience promise and follow-up value across similar topics; do not assume causation.'})
        if efficiency: findings.append({'type':'production_efficiency','message':f'Median views per recorded production hour is {statistics.median(efficiency):.1f}.','confidence':'descriptive','action':'Compare efficiency alongside accuracy, rights clearance and quality review; do not optimize speed alone.'})
        annotated={}
        for v in vals:
            try: pack=json.loads(v.packaging_json or '{}')
            except Exception: pack={}
            for key in ('topic_cluster','title_style','thumbnail_style','hook_type','experiment_name','experiment_outcome'):
                value=pack.get(key)
                if value: annotated.setdefault(key,{}).setdefault(str(value),[]).append(v.video_id)
        for key,groups in annotated.items():
            usable={k:ids for k,ids in groups.items() if len(ids)>=2}
            if usable: findings.append({'type':f'annotation_pattern_{key}','message':f'Recorded {key} groups: '+', '.join(f'{k} (n={len(ids)})' for k,ids in usable.items()),'confidence':'descriptive','action':'Compare measured outcomes within comparable groups; annotation counts alone do not establish a successful pattern.'})
        findings.append({'type':'causality_warning','message':'Observational video comparisons cannot prove that title, thumbnail, topic or editing caused performance differences.','confidence':'high','action':'Use controlled, documented experiments and compare similar cohorts.'})
    report={'distinct_videos':len(distinct),'minimum_video_sample':min_sample,'findings':findings,'recommendations':[f['action'] for f in findings if f['type']!='causality_warning'],'strategy_change_authorized':False}
    if persist_memory:
        for f in findings:
            mem=StrategyMemory(category=f['type'],statement=f['message'],evidence_json=json.dumps({'distinct_videos':len(distinct)}),confidence=0.25 if f['confidence']=='low' else 0.6 if f['confidence']=='descriptive' else 0.9,sample_size=len(distinct),status='provisional' if f['confidence']!='high' else 'guardrail'); db.add(mem)
        db.commit()
    return report

@router.post('/strategy/analyze')
def analyze_strategy(body: StrategyAnalyzeRequest, db: Session = Depends(get_db)):
    return _run_strategy_analysis(body.model_dump(), db, persist_memory=True)

@router.get('/strategy/memory')
def strategy_memory(db:Session=Depends(get_db)):
    return [{'id':x.id,'category':x.category,'statement':x.statement,'confidence':x.confidence,'sample_size':x.sample_size,'status':x.status,'created_at':x.created_at.isoformat() if x.created_at else None} for x in db.query(StrategyMemory).order_by(StrategyMemory.id.desc()).limit(100).all()]

@router.post('/reports/weekly')
def weekly_report(body:WeeklyReportRequest,db:Session=Depends(get_db)):
    payload=body.model_dump()
    raw_end = payload.get('end_date') or date.today().isoformat()
    try:
        end = date.fromisoformat(str(raw_end))
    except ValueError:
        raise HTTPException(422, 'end_date must be a valid ISO date (YYYY-MM-DD).')
    start=end-timedelta(days=6)
    # Only results measured inside this week belong in a weekly report. A 28-day row would overstate it about four times.
    inside=db.query(VideoPerformance).filter(VideoPerformance.period_start>=start.isoformat(),VideoPerformance.period_end<=end.isoformat()).all()
    longer=db.query(VideoPerformance).filter(VideoPerformance.period_end>=start.isoformat(),VideoPerformance.period_start<=end.isoformat()).count()-len(inside)
    rows=latest_per_video(inside)
    metrics={'videos':len(rows),'views':total(rows,'views'),'watch_minutes':total(rows,'watch_minutes'),'subscribers_gained':total(rows,'subscribers_gained'),'estimated_revenue':total(rows,'estimated_revenue'),'average_view_duration_seconds':average(rows,'average_view_duration')}
    best=sorted([{'video_id':x.video_id,'title':x.title,'views':measured(x,'views'),'ctr':measured(x,'ctr'),'average_view_duration':measured(x,'average_view_duration')} for x in rows],key=lambda x:x['views'] or 0,reverse=True)[:5]
    report={'period_start':start.isoformat(),'period_end':end.isoformat(),'metrics':metrics,'top_videos':best,'data_quality':'measured' if rows else 'no_data','limitations':[f'{longer} stored results cover longer or shifted periods and were left out. Sync {start.isoformat()} to {end.isoformat()} for this week.' if longer>0 else 'Only results stored for dates inside this week are included.','Viewer satisfaction and retention are not inferred from views alone.','Revenue is included only when returned or imported.']}
    rec=AnalyticsReport(report_type='weekly',period_start=start.isoformat(),period_end=end.isoformat(),title='Weekly channel performance',report_json=json.dumps(report)); db.add(rec); db.commit(); report['report_id']=rec.id
    return report

@router.post('/reports/next-batch')
def next_batch(body:StrategyAnalyzeRequest,db:Session=Depends(get_db)):
    analysis=_run_strategy_analysis(body.model_dump(),db,persist_memory=False)
    report={'based_on_video_count':analysis['distinct_videos'],'recommendations':analysis['recommendations'],'findings':analysis['findings'],'strategy_change_authorized':False,'note':'Recommendations are provisional. The engine does not automatically alter channel strategy. Run the Strategy Planner agent for a plan based on measured lessons.'}
    rec=AnalyticsReport(report_type='next_batch',period_start='',period_end='',title='Next-batch strategy recommendations',report_json=json.dumps(report)); db.add(rec); db.commit(); report['report_id']=rec.id
    return report

@router.get('/reports')
def reports(db:Session=Depends(get_db)):
    return [{'id':x.id,'type':x.report_type,'title':x.title,'period_start':x.period_start,'period_end':x.period_end,'created_at':x.created_at.isoformat() if x.created_at else None,'report':json.loads(x.report_json)} for x in db.query(AnalyticsReport).order_by(AnalyticsReport.id.desc()).limit(50).all()]

@router.post('/traffic-sources/sync')
def sync_traffic_sources(body:DateRangeRequest,db:Session=Depends(get_db)):
    payload=body.model_dump()
    start=payload.get('start_date',''); end=payload.get('end_date','')
    _parse_period(start,end)
    ch=db.query(YouTubeChannel).filter_by(connected=True).first()
    if not ch: raise HTTPException(409,'Connect a YouTube channel before syncing traffic sources.')
    creds=_credentials(ch,db)
    try:
        from googleapiclient.discovery import build
        api=build('youtubeAnalytics','v2',credentials=creds,cache_discovery=False)
        result=api.reports().query(ids='channel==MINE',startDate=start,endDate=end,metrics='views,estimatedMinutesWatched',dimensions='insightTrafficSourceType',sort='-views').execute()
        headers=[h.get('name') for h in result.get('columnHeaders',[])]
        rows=[dict(zip(headers,r)) for r in result.get('rows',[])]
        report={'source':'YouTube Analytics API','verified_api_data':True,'period_start':start,'period_end':end,'traffic_sources':rows,'note':'Traffic-source rows are channel-level and are not attributed to individual videos.'}
        db.add(AnalyticsReport(report_type='traffic_sources',period_start=start,period_end=end,title='Traffic source report',report_json=json.dumps(report))); db.commit()
        return report
    except Exception as exc: raise HTTPException(502,'YouTube Analytics traffic-source report unavailable for this channel or period.') from exc

@router.post('/retention/sync')
def sync_video_retention(body:RetentionSyncRequest,db:Session=Depends(get_db)):
    payload=body.model_dump()
    video_id=str(payload.get('video_id','')).strip(); start=payload.get('start_date',''); end=payload.get('end_date','')
    if not video_id: raise HTTPException(422,'video_id is required.')
    _parse_period(start,end)
    ch=db.query(YouTubeChannel).filter_by(connected=True).first()
    if not ch: raise HTTPException(409,'Connect a YouTube channel before syncing audience retention.')
    creds=_credentials(ch,db)
    try:
        from googleapiclient.discovery import build
        api=build('youtubeAnalytics','v2',credentials=creds,cache_discovery=False)
        result=api.reports().query(ids='channel==MINE',startDate=start,endDate=end,metrics='audienceWatchRatio,relativeRetentionPerformance',dimensions='elapsedVideoTimeRatio',filters=f'video=={video_id}',sort='elapsedVideoTimeRatio').execute()
        headers=[h.get('name') for h in result.get('columnHeaders',[])]
        rows=[dict(zip(headers,r)) for r in result.get('rows',[])]
        row=db.query(VideoPerformance).filter_by(channel_id=ch.channel_id,video_id=video_id,period_start=start,period_end=end).first()
        if not row: row=VideoPerformance(channel_id=ch.channel_id,video_id=video_id,period_start=start,period_end=end); db.add(row)
        row.retention_json=json.dumps({'source':'YouTube Analytics API','rows':rows}); row.data_source='youtube_analytics_api'; mark_measured(row,[]); db.commit()
        return {'video_id':video_id,'period_start':start,'period_end':end,'retention':rows,'verified_api_data':True,'note':'Retention curve returned by YouTube Analytics. Compare only videos with similar format and duration.'}
    except Exception as exc: raise HTTPException(502,'Audience-retention report unavailable. YouTube may not expose this report for the selected video/date range.') from exc
