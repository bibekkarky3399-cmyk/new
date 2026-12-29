def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"

def test_dashboard_summary(client):
    response = client.get("/api/dashboard/summary")
    assert response.status_code == 200
    assert response.json()["projects"] == 0

def test_create_and_list_project(client):
    created = client.post("/api/projects", json={"title": "First documentary", "description": "Initial test project"})
    assert created.status_code == 201
    assert created.json()["title"] == "First documentary"
    listed = client.get("/api/projects")
    assert listed.status_code == 200
    assert len(listed.json()) == 1

def test_reject_blank_project_title(client):
    response = client.post("/api/projects", json={"title": "   "})
    assert response.status_code == 422

def test_intelligence_niche_profile(client):
    response = client.get("/api/intelligence/niche")
    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "" and data["target_audience"] == []  # no niche is assumed for a new channel
    assert data["target_audience"] == []


def test_research_report_persists_official_source_register(client):
    response = client.post("/api/intelligence/research", json={
        "topic": "The Doolittle Raid",
        "research_question": "What do official records show?",
        "source_urls": [],
        "include_starter_sources": True,
        "search_web": False,
    })
    assert response.status_code == 200
    data = response.json()
    assert data["source_count"] >= 6
    assert any("archives.gov" in item["url"] for item in data["sources"])
    saved = client.get(f"/api/intelligence/research/reports/{data['id']}")
    assert saved.status_code == 200
    assert saved.json()["topic"] == "The Doolittle Raid"


def test_idea_engine_generates_100_ranked_ideas_and_saves_batch(client):
    response = client.post("/api/intelligence/ideas/generate", json={
        "niche": "US military history and operations",
        "topic_seed": "",
        "count": 100,
    })
    assert response.status_code == 200
    data = response.json()
    assert data["count"] == 100
    assert len(data["shortlist"]) == 20
    assert len(data["production_candidates"]) == 5
    assert data["ideas"][0]["rank"] == 1
    assert data["ideas"][0]["search_demand_status"] == "not_measured"
    saved = client.get(f"/api/intelligence/ideas/batches/{data['batch_id']}")
    assert saved.status_code == 200
    assert len(saved.json()["ideas"]) == 100


def test_trend_endpoint_does_not_claim_search_volume(client):
    response = client.get("/api/intelligence/trends/discover?query=Vietnam%20War")
    assert response.status_code == 200
    data = response.json()
    assert data["current_interest"]["status"] == "not_measured"
    assert data["historical_interest"]["status"] == "not_available"
    saved = client.post("/api/intelligence/trends/observations", json={
        "topic": "Vietnam War", "source": "Google Trends export", "signal_type": "interest_index",
        "value": 62, "period": "2025-01", "notes": "Test fixture only"
    })
    assert saved.status_code == 200
    updated = client.get("/api/intelligence/trends/discover?query=Vietnam%20War").json()
    assert updated["historical_interest"]["status"] == "observations_available"

def test_production_capabilities_report_ffmpeg_and_export_profiles(client):
    response = client.get('/api/production/capabilities')
    assert response.status_code == 200
    data = response.json()
    assert data['formats']['landscape'] == [1920, 1080]
    assert data['formats']['vertical'] == [1080, 1920]
    assert 'edge_tts_optional' in data['tts_providers']


def test_production_demo_installs_rights_documented_projects(client):
    response = client.post('/api/production/samples/install')
    assert response.status_code == 200
    data = response.json()
    assert len(data['projects']) == 2
    assert {p['format'] for p in data['projects']} == {'landscape', 'vertical'}
    assert all(a['approved'] and a['rights_status'] == 'permission_granted' for a in data['assets'])
    assert 'synthetic' in data['note'].lower()


def test_production_render_is_blocked_until_scene_is_approved(client):
    sample = client.post('/api/production/samples/install').json()
    project = sample['projects'][0]
    timeline = project['timeline']
    timeline['scenes'][0]['approved'] = False
    saved = client.put(f"/api/production/projects/{project['id']}/timeline", json=timeline)
    assert saved.status_code == 200
    render = client.post(f"/api/production/projects/{project['id']}/render")
    assert render.status_code == 400
    assert 'not approved' in render.json()['detail'].lower()

def test_production_render_is_blocked_without_script_approval(client):
    sample = client.post('/api/production/samples/install').json()
    project = sample['projects'][0]
    timeline = project['timeline']
    timeline['script_approved'] = False
    saved = client.put(f"/api/production/projects/{project['id']}/timeline", json=timeline)
    assert saved.status_code == 200
    render = client.post(f"/api/production/projects/{project['id']}/render")
    assert render.status_code == 400
    assert 'script has not been approved' in render.json()['detail'].lower()

def test_production_render_requires_narration_review_and_audio_rights(client):
    sample = client.post('/api/production/samples/install').json()
    project = sample['projects'][0]
    timeline = project['timeline']
    timeline['narration_approved'] = False
    saved = client.put(f"/api/production/projects/{project['id']}/timeline", json=timeline)
    assert saved.status_code == 200
    render = client.post(f"/api/production/projects/{project['id']}/render")
    assert render.status_code == 400
    assert 'narration' in render.json()['detail'].lower()


def test_publishing_status_and_monetization_are_not_assumed(client):
    status=client.get('/api/publishing/status')
    assert status.status_code==200 and status.json()['connected'] is False
    monet=client.get('/api/publishing/monetization/status').json()
    assert monet['monetization_claim']=='not_verified'

def test_public_upload_requires_explicit_human_approval(client,tmp_path):
    from app.database.session import SessionLocal
    from app.models.publishing import YouTubeChannel
    from app.production.engine import STORAGE
    upload_dir=STORAGE/'test_uploads'; upload_dir.mkdir(parents=True,exist_ok=True)
    import shutil, subprocess
    video=upload_dir/'sample.mp4'
    subprocess.run([shutil.which('ffmpeg'),'-y','-f','lavfi','-i','color=c=black:s=320x240:d=1','-c:v','libx264','-pix_fmt','yuv420p','-movflags','+faststart',str(video)],check=True,capture_output=True)
    db=SessionLocal(); db.add(YouTubeChannel(channel_id='UC_TEST',title='Test channel',token_ciphertext='encrypted-placeholder')); db.commit(); db.close()
    created=client.post('/api/publishing/uploads',json={'idempotency_key':'test-approval-1','video_path':str(video),'title':'Test upload','privacy_status':'public'})
    assert created.status_code==200
    upload_id=created.json()['id']
    blocked=client.post(f'/api/publishing/uploads/{upload_id}/upload')
    assert blocked.status_code==403
    bad=client.post(f'/api/publishing/uploads/{upload_id}/approve',json={'confirmation':'yes','approved_by':'Owner'})
    assert bad.status_code==400
    approved=client.post(f'/api/publishing/uploads/{upload_id}/approve',json={'confirmation':'APPROVE PUBLIC UPLOAD','approved_by':'Owner','acknowledged': ['originality','reused','copyright','advertiser','metadata','disclosure','technical'], 'synthetic_media': False})
    assert approved.status_code==200 and approved.json()['approval_status']=='approved'
    duplicate=client.post('/api/publishing/uploads',json={'idempotency_key':'test-approval-1','video_path':str(video),'title':'Test upload'})
    assert duplicate.status_code==409

def test_monetization_snapshot_and_business_tracking(client):
    saved=client.post('/api/publishing/monetization/snapshot',json={'channel_id':'manual','channel_country':'US','subscribers':600,'public_uploads_90d':3,'public_watch_hours_365d':3200,'ypp_status':'unknown'})
    assert saved.status_code==200 and saved.json()['early_threshold_signal'] is True
    assert saved.json()['monetization_claim']=='not_verified'
    opp=client.post('/api/publishing/opportunities',json={'type':'sponsorship','name':'Demo sponsor','estimated_value':500})
    assert opp.status_code==200
    rev=client.post('/api/publishing/revenue',json={'source':'affiliate','amount':25,'period':'2026-12'})
    cost=client.post('/api/publishing/costs',json={'category':'ai_api','amount':4,'period':'2026-12'})
    assert rev.status_code==200 and cost.status_code==200
    summary=client.get('/api/publishing/business-summary').json()
    assert summary['opportunities']==1 and summary['revenue_records']==1 and summary['cost_records']==1


def test_nepal_channel_does_not_show_expanded_ypp_early_tier(client):
    data=client.post('/api/publishing/monetization/snapshot',json={'channel_id':'UC_NP','channel_country':'NP','subscribers':600,'public_uploads_90d':3,'public_watch_hours_365d':3200}).json()
    assert data['expanded_ypp_available'] is False
    assert data['early_threshold_signal'] is False
    assert 'Nepal' in data['note']


def test_affiliate_opportunity_tracks_clicks_and_conversions(client):
    response=client.post('/api/publishing/opportunities',json={'type':'affiliate','name':'History books campaign','clicks':200,'conversions':12,'estimated_value':100})
    assert response.status_code==200
    assert response.json()['conversion_rate']==6.0

def test_analytics_status_and_empty_overview(client):
    assert client.get('/api/analytics/status').status_code == 200
    overview = client.get('/api/analytics/overview').json()
    assert overview['video_count'] == 0
    assert 'No analytics data yet' in overview['message']

def test_import_historical_video_performance_and_compare(client):
    payload = {'video_id':'abc123','title':'Test documentary','period_start':'2026-01-01','period_end':'2026-01-31','views':1200,'impressions':15000,'ctr':5.2,'watch_minutes':8400,'average_view_duration':420,'subscribers_gained':24,'production_minutes':600}
    saved = client.post('/api/analytics/import', json=payload)
    assert saved.status_code == 200
    assert saved.json()['views'] == 1200
    overview = client.get('/api/analytics/overview').json()
    assert overview['video_count'] == 1
    assert overview['metrics']['views'] == 1200
    assert client.get('/api/analytics/videos').json()[0]['data_source'] == 'manual_import'

def test_strategy_engine_does_not_recommend_changes_with_insufficient_sample(client):
    client.post('/api/analytics/import', json={'video_id':'only-one','period_start':'2026-01-01','period_end':'2026-01-07','views':100})
    result = client.post('/api/analytics/strategy/analyze', json={'minimum_video_sample':5})
    assert result.status_code == 200
    assert result.json()['strategy_change_authorized'] is False
    assert result.json()['findings'][0]['type'] == 'insufficient_data'
    assert client.get('/api/analytics/strategy/memory').status_code == 200

def test_weekly_and_next_batch_reports_are_persisted(client):
    client.post('/api/analytics/import', json={'video_id':'week1','title':'Weekly video','period_start':'2026-12-19','period_end':'2026-12-25','views':500,'watch_minutes':3000})
    weekly = client.post('/api/analytics/reports/weekly', json={'end_date':'2026-12-25'})
    assert weekly.status_code == 200 and weekly.json()['metrics']['views'] == 500
    next_batch = client.post('/api/analytics/reports/next-batch', json={'minimum_video_sample':5})
    assert next_batch.status_code == 200 and next_batch.json()['strategy_change_authorized'] is False
    reports = client.get('/api/analytics/reports').json()
    assert len(reports) == 2


def test_orchestrator_registry_exposes_specialized_agent_contracts(client):
    data=client.get('/api/orchestrator/agents').json()
    assert data['mode']=='contract_harness'
    assert len(data['agents']) >= 12
    assert any(a['id']=='fact_checker' for a in data['agents'])
    assert all(a['tools'] and a['memory'] for a in data['agents'])


def test_workflow_sequencing_and_explicit_approval_gates(client):
    created=client.post('/api/orchestrator/workflows',json={'title':'Doolittle Raid documentary','niche':'History'})
    assert created.status_code==200
    wid=created.json()['id']
    blocked=client.patch(f'/api/orchestrator/workflows/{wid}/stages/audience_definition',json={'status':'in_progress'})
    assert blocked.status_code==409
    first=client.patch(f'/api/orchestrator/workflows/{wid}/stages/channel_setup',json={'status':'completed','notes':'Channel connected and reviewed.'})
    assert first.status_code==200
    # Advance preceding stages to reach the rights gate.
    for stage in ['audience_definition','topic_discovery','research','idea_generation','idea_selection','script_generation','fact_checking','footage_research']:
        response=client.patch(f'/api/orchestrator/workflows/{wid}/stages/{stage}',json={'status':'completed','notes':'Reviewed in test.'})
        assert response.status_code==200, response.text
    denied=client.patch(f'/api/orchestrator/workflows/{wid}/stages/rights_verification',json={'status':'approved','approval_phrase':'yes','approved_by':'Owner'})
    assert denied.status_code==403
    approved=client.patch(f'/api/orchestrator/workflows/{wid}/stages/rights_verification',json={'status':'approved','approval_phrase':'APPROVE RIGHTS CLEARANCE','approved_by':'Owner','notes':'Rights basis checked.'})
    assert approved.status_code==200
    events=client.get(f'/api/orchestrator/workflows/{wid}/events').json()
    assert len(events)==10


def test_agent_dispatch_prepares_auditable_task_packet_not_fake_execution(client):
    response=client.post('/api/orchestrator/agents/fact_checker/dispatch',json={'input':{'script':'Claim: sample'}})
    assert response.status_code==200
    data=response.json()
    assert data['status']=='prepared'
    assert data['task_packet']['execution']=='prepared_not_executed'
    assert 'source_compare' in data['task_packet']['tool_allowlist']


def test_persistent_memory_round_trip(client):
    saved=client.post('/api/orchestrator/memory',json={'category':'channel_preference','key':'narration','value':'Restrained documentary narration','confidence':1.0})
    assert saved.status_code==200
    found=client.get('/api/orchestrator/memory?category=channel_preference').json()
    assert len(found)==1 and found[0]['value']=='Restrained documentary narration'


def test_publishing_rejects_files_outside_application_storage(client,tmp_path):
    from app.database.session import SessionLocal
    from app.models.publishing import YouTubeChannel
    external=tmp_path/'outside.mp4'; external.write_bytes(b'not a real video')
    db=SessionLocal(); db.add(YouTubeChannel(channel_id='UC_TEST_PATH',title='Test',token_ciphertext='placeholder')); db.commit(); db.close()
    response=client.post('/api/publishing/uploads',json={'idempotency_key':'outside-path','video_path':str(external),'title':'Should be blocked'})
    assert response.status_code==400
    assert 'storage directory' in response.json()['detail']


def test_end_to_end_landscape_and_vertical_sample_renders(client):
    from pathlib import Path
    from app.production.engine import probe
    sample=client.post('/api/production/samples/install').json()
    assert len(sample['projects'])==2
    for project in sample['projects']:
        response=client.post(f"/api/production/projects/{project['id']}/render")
        assert response.status_code==200, response.text
        job_id=response.json()['id']
        job=client.get(f'/api/production/renders/{job_id}').json()
        assert job['status']=='completed', job.get('error')
        output=Path(job['output_path'])
        assert output.is_file() and output.stat().st_size>10000
        metadata=probe(output)
        assert any(x.get('codec_type')=='video' for x in metadata.get('streams',[]))
        assert float(metadata['format']['duration'])>0


def test_workflow_cannot_skip_critical_release_gates(client):
    wid=client.post('/api/orchestrator/workflows',json={'title':'Gate test','niche':'History'}).json()['id']
    response=client.patch(f'/api/orchestrator/workflows/{wid}/stages/rights_verification',json={'status':'skipped','notes':'skip rights'})
    assert response.status_code==403
    response=client.patch(f'/api/orchestrator/workflows/{wid}/stages/youtube_publishing',json={'status':'skipped','notes':'skip publish'})
    assert response.status_code==403


def test_system_readiness_reports_real_module_counts(client):
    data=client.get('/api/system/readiness').json()
    assert data['workflow_stages']==20
    assert data['specialized_agent_contracts']==22
    assert data['agent_execution']=='prepared_task_packets_only_no_autonomous_model_worker'
    assert data['backend']=='available'


def test_non_gate_workflow_stages_cannot_use_approved_status(client):
    wid=client.post('/api/orchestrator/workflows',json={'title':'Approval state validation','niche':'History'}).json()['id']
    response=client.patch(f'/api/orchestrator/workflows/{wid}/stages/channel_setup',json={'status':'approved'})
    assert response.status_code==422


def test_malformed_numeric_and_date_inputs_return_422_not_500(client):
    assert client.post('/api/analytics/reports/weekly', json={'end_date': 'not-a-date'}).status_code == 422
    assert client.post('/api/analytics/strategy/analyze', json={'minimum_video_sample': 'abc'}).status_code == 422
    assert client.post('/api/publishing/revenue', json={'amount': 'abc'}).status_code == 422
    assert client.post('/api/publishing/costs', json={'amount': 'abc'}).status_code == 422
    assert client.post('/api/publishing/monetization/snapshot', json={'subscribers': 'abc'}).status_code == 422
    assert client.post('/api/publishing/opportunities', json={'name': 'Test', 'clicks': 'abc'}).status_code == 422
    assert client.post('/api/orchestrator/memory', json={'key': 'k', 'value': 'v', 'confidence': 'abc'}).status_code == 422
    assert client.post('/api/orchestrator/agents/fact_checker/dispatch', json={'workflow_id': 'abc'}).status_code == 422


def test_rights_sidecar_resolves_forward_slash_audio_paths(client):
    import json
    from pathlib import Path
    sample = client.post('/api/production/samples/install').json()
    proj = sample['projects'][1]
    tl = proj['timeline']
    tl['narration_path'] = tl['narration_path'].replace('\\', '/')
    tl['music_path'] = tl['music_path'].replace('\\', '/')
    assert client.put(f"/api/production/projects/{proj['id']}/timeline", json=tl).status_code == 200
    rj = client.post(f"/api/production/projects/{proj['id']}/render").json()
    job = client.get(f"/api/production/renders/{rj['id']}").json()
    assert job['status'] == 'completed', job.get('error')
    sidecar = Path(job['output_path']).with_suffix('.rights.json')
    manifest = json.loads(sidecar.read_text(encoding='utf-8'))
    assert all(a['rights_status'] == 'permission_granted' for a in manifest['audio_assets'])
    Path(job['output_path']).unlink(missing_ok=True)
    sidecar.unlink(missing_ok=True)


def test_niche_aware_idea_generation_avoids_military_hardcoding(client):
    resp = client.post('/api/intelligence/ideas/generate', json={
        'niche': 'Personal finance and budgeting',
        'topic_seed': 'index funds',
        'count': 20,
    })
    assert resp.status_code == 200
    titles = [x['title'] for x in resp.json()['ideas']]
    assert len(titles) == 20
    assert all('index funds' in t.lower() for t in titles)
    assert not any('desert storm' in t.lower() or 'midway' in t.lower() or 'normandy' in t.lower() for t in titles)


def test_dashboard_summary_aggregates_real_workspace_tables(client):
    client.post('/api/production/projects', json={'title': 'Prod 1', 'format': 'landscape', 'duration_type': 'long_form'})
    client.post('/api/orchestrator/workflows', json={'title':'WF 1','niche':'History'})
    client.post('/api/intelligence/research', json={'topic': 'Test Topic', 'include_starter_sources': True, 'search_web': False})
    client.post('/api/intelligence/ideas/generate', json={'niche': 'Tech reviews', 'count': 10})
    summary = client.get('/api/dashboard/summary').json()
    assert summary['projects'] == 2
    assert summary['breakdown']['production_projects'] == 1
    assert summary['breakdown']['workflows'] == 1
    assert summary['breakdown']['research_reports'] == 1
    assert summary['breakdown']['idea_batches'] == 1
    assert summary['breakdown']['agent_contracts'] == 22


def test_delete_routes_remove_records_and_cors_allows_delete(client):
    p = client.post('/api/projects', json={'title': 'Temp legacy'}).json()
    assert client.delete(f"/api/projects/{p['id']}").status_code == 200
    assert client.delete(f"/api/projects/{p['id']}").status_code == 404

    pp = client.post('/api/production/projects', json={'title': 'Temp prod'}).json()
    assert client.delete(f"/api/production/projects/{pp['id']}").status_code == 200

    rep = client.post('/api/intelligence/research', json={'topic': 'Temp res', 'include_starter_sources': True, 'search_web': False}).json()
    assert client.delete(f"/api/intelligence/research/reports/{rep['id']}").status_code == 200

    batch = client.post('/api/intelligence/ideas/generate', json={'niche': 'History', 'count': 5}).json()
    assert client.delete(f"/api/intelligence/ideas/batches/{batch['batch_id']}").status_code == 200

    wf = client.post('/api/orchestrator/workflows', json={'title':'Temp WF','niche':'History'}).json()
    assert client.delete(f"/api/orchestrator/workflows/{wf['id']}").status_code == 200

    mem = client.post('/api/orchestrator/memory', json={'category': 'pref', 'key': 'k', 'value': 'v'}).json()
    assert client.delete(f"/api/orchestrator/memory/{mem['id']}").status_code == 200

    opp = client.post('/api/publishing/opportunities', json={'name': 'Temp Opp'}).json()
    assert client.delete(f"/api/publishing/opportunities/{opp['id']}").status_code == 200

    rev = client.post('/api/publishing/revenue', json={'source': 'manual', 'amount': 10}).json()
    assert client.delete(f"/api/publishing/revenue/{rev['id']}").status_code == 200

    cost = client.post('/api/publishing/costs', json={'category': 'other', 'amount': 5}).json()
    assert client.delete(f"/api/publishing/costs/{cost['id']}").status_code == 200

    preflight = client.options('/api/projects', headers={
        'Origin': 'http://127.0.0.1:5173',
        'Access-Control-Request-Method': 'DELETE',
    })
    assert preflight.status_code == 200
    assert 'DELETE' in preflight.headers.get('access-control-allow-methods', '')


def test_production_asset_register_approve_and_delete(client):
    from app.production.engine import MEDIA
    clip = MEDIA / 'archive_field_report.mp4'
    created = client.post('/api/production/assets', json={
        'name': 'Unapproved Clip',
        'path': str(clip),
        'media_type': 'video',
        'rights_status': 'unverified',
        'rights_basis': '',
        'approved': False,
    })
    assert created.status_code == 200
    aid = created.json()['id']
    assert created.json()['approved'] is False
    approved = client.post(f'/api/production/assets/{aid}/approve', json={
        'rights_status': 'public_domain',
        'rights_basis': 'Synthetic local test clip',
    })
    assert approved.status_code == 200
    assert approved.json()['approved'] is True
    assert client.delete(f'/api/production/assets/{aid}').status_code == 200


def test_mocked_oauth_flow_and_disconnect(client, tmp_path, monkeypatch):
    from cryptography.fernet import Fernet
    import app.publishing.routes as pub_routes

    secret_file = tmp_path / 'client_secret.json'
    secret_file.write_text('{"installed":{"client_id":"test"}}', encoding='utf-8')
    monkeypatch.setenv('GOOGLE_CLIENT_SECRETS_FILE', str(secret_file))
    monkeypatch.setenv('GOOGLE_TOKEN_ENCRYPTION_KEY', Fernet.generate_key().decode())

    class FakeCreds:
        def to_json(self):
            return '{"token":"tok","refresh_token":"ref","client_id":"cid","client_secret":"csec"}'

    class FakeFlow:
        def __init__(self, state=''):
            self.state = state
            self.credentials = FakeCreds()
        @classmethod
        def from_client_secrets_file(cls, path, scopes, redirect_uri, state=''):
            return cls(state=state)
        def authorization_url(self, **kwargs):
            return f'https://accounts.google.com/o/oauth2/auth?state={self.state}', self.state
        def fetch_token(self, code):
            assert code == 'fake-code'

    class FakeYT:
        def channels(self): return self
        def list(self, **kwargs): return self
        def execute(self):
            return {'items': [{'id': 'UC_MOCK', 'snippet': {'title': 'Mock Channel', 'customUrl': '@mock'}}]}

    monkeypatch.setattr(pub_routes, '_load_google', lambda: (FakeFlow, None, lambda *a, **kw: FakeYT(), None))
    start = client.get('/api/publishing/oauth/start')
    assert start.status_code == 200
    auth_url = start.json()['authorization_url']
    state = auth_url.split('state=')[1]
    for query, outcome in (('error=access_denied', 'access_denied'), ('state=forged&code=fake-code', 'link_expired')):
        bad = client.get(f'/api/publishing/oauth/callback?{query}', follow_redirects=False)
        assert bad.status_code == 307 and bad.headers['location'].endswith(f'/?youtube={outcome}')
        assert client.get('/api/publishing/status').json()['connected'] is False
    cb = client.get(f'/api/publishing/oauth/callback?state={state}&code=fake-code', follow_redirects=False)
    assert cb.status_code in (302, 307)
    status = client.get('/api/publishing/status').json()
    assert status['connected'] is True and status['channel']['channel_id'] == 'UC_MOCK'
    disc = client.post('/api/publishing/oauth/disconnect')
    assert disc.status_code == 200 and disc.json()['disconnected'] is True
    assert client.get('/api/publishing/status').json()['connected'] is False


def test_mocked_upload_success_unknown_and_reconcile(client, monkeypatch):
    from cryptography.fernet import Fernet
    from app.database.session import SessionLocal
    from app.models.publishing import YouTubeChannel
    from app.production.engine import STORAGE
    import app.publishing.routes as pub_routes

    fkey = Fernet.generate_key().decode()
    monkeypatch.setenv('GOOGLE_TOKEN_ENCRYPTION_KEY', fkey)
    video = STORAGE / 'exports' / 'Documentary_Production_Engine_Shorts_Sample_vertical_2.mp4'
    db = SessionLocal()
    db.add(YouTubeChannel(channel_id='UC_UP', title='Upload Test', token_ciphertext=Fernet(fkey.encode()).encrypt(b'{}').decode(), connected=True))
    db.commit(); db.close()

    # Create + approve upload 1 (success path)
    up1 = client.post('/api/publishing/uploads', json={
        'idempotency_key': 'mock-up-ok',
        'video_path': str(video),
        'title': 'Mocked Upload',
        'privacy_status': 'private',
        'playlist_id': 'PL_TEST',
    }).json()
    client.post(f"/api/publishing/uploads/{up1['id']}/approve", json={'confirmation': 'APPROVE VIDEO UPLOAD', 'approved_by': 'Owner', 'acknowledged': ['originality','reused','copyright','advertiser','metadata','disclosure','technical'], 'synthetic_media': False})

    class FakeReq:
        def next_chunk(self, num_retries=0): return None, {'id': 'VID_OK_12345'}

    class FakeYT:
        def videos(self): return self
        def insert(self, **kw): return FakeReq()
        def playlistItems(self): return self
        def execute(self): return {'id': 'PI_1'}

    class FakeMedia:
        def __init__(self, *a, **kw): pass

    monkeypatch.setattr(pub_routes, '_credentials', lambda ch, db: object())
    monkeypatch.setattr(pub_routes, '_load_google', lambda: (None, None, lambda *a, **kw: FakeYT(), FakeMedia))
    done = client.post(f"/api/publishing/uploads/{up1['id']}/upload")
    assert done.status_code == 200
    assert done.json()['upload_status'] == 'uploaded'
    assert done.json()['youtube_video_id'] == 'VID_OK_12345'

    # Create + approve upload 2 (unknown outcome -> blocks retry -> reconcile)
    up2 = client.post('/api/publishing/uploads', json={
        'idempotency_key': 'mock-up-unk',
        'video_path': str(video),
        'title': 'Ambiguous Upload',
        'privacy_status': 'private',
        'allow_duplicate': True,
    }).json()
    client.post(f"/api/publishing/uploads/{up2['id']}/approve", json={'confirmation': 'APPROVE VIDEO UPLOAD', 'approved_by': 'Owner', 'acknowledged': ['originality','reused','copyright','advertiser','metadata','disclosure','technical'], 'synthetic_media': False})

    class BoomReq:
        def next_chunk(self, num_retries=0): raise RuntimeError('network drop')

    class BoomYT:
        def videos(self): return self
        def insert(self, **kw): return BoomReq()

    monkeypatch.setattr(pub_routes, '_load_google', lambda: (None, None, lambda *a, **kw: BoomYT(), FakeMedia))
    failed = client.post(f"/api/publishing/uploads/{up2['id']}/upload")
    assert failed.status_code == 502
    retry = client.post(f"/api/publishing/uploads/{up2['id']}/upload")
    assert retry.status_code == 409
    bad_rec = client.post(f"/api/publishing/uploads/{up2['id']}/reconcile", json={'youtube_video_id': 'bad id with spaces!'})
    assert bad_rec.status_code == 422
    rec = client.post(f"/api/publishing/uploads/{up2['id']}/reconcile", json={'youtube_video_id': 'VID_RECON_99'})
    assert rec.status_code == 200 and rec.json()['youtube_video_id'] == 'VID_RECON_99'


def test_mocked_analytics_sync_traffic_and_retention(client, monkeypatch):
    import sys, types
    from app.database.session import SessionLocal
    from app.models.publishing import YouTubeChannel
    import app.analytics.routes as an_routes

    db = SessionLocal()
    db.add(YouTubeChannel(channel_id='UC_AN', title='Analytics Test', token_ciphertext='x', connected=True))
    db.commit(); db.close()
    monkeypatch.setattr(an_routes, '_credentials', lambda ch, db: object())

    class FakeReport:
        def query(self, **kw):
            self.kw = kw
            return self
        def execute(self):
            dims = self.kw.get('dimensions')
            if dims == 'video':
                return {'columnHeaders': [{'name': 'video'}, {'name': 'views'}], 'rows': [['VID1', 250]]}
            if dims == 'insightTrafficSourceType':
                return {'columnHeaders': [{'name': 'insightTrafficSourceType'}, {'name': 'views'}, {'name': 'estimatedMinutesWatched'}], 'rows': [['SEARCH', 120, 400]]}
            return {'columnHeaders': [{'name': 'elapsedVideoTimeRatio'}, {'name': 'audienceWatchRatio'}, {'name': 'relativeRetentionPerformance'}], 'rows': [[0.1, 0.85, 0.6]]}

    class FakeAPI:
        def reports(self): return FakeReport()

    fake_disc = types.SimpleNamespace(build=lambda *a, **kw: FakeAPI())
    monkeypatch.setitem(sys.modules, 'googleapiclient.discovery', fake_disc)

    s1 = client.post('/api/analytics/sync', json={'start_date': '2026-01-01', 'end_date': '2026-01-31'})
    assert s1.status_code == 200 and s1.json()['saved_video_periods'] == 1
    s2 = client.post('/api/analytics/traffic-sources/sync', json={'start_date': '2026-01-01', 'end_date': '2026-01-31'})
    assert s2.status_code == 200 and len(s2.json()['traffic_sources']) == 1
    s3 = client.post('/api/analytics/retention/sync', json={'video_id': 'VID1', 'start_date': '2026-01-01', 'end_date': '2026-01-31'})
    assert s3.status_code == 200 and len(s3.json()['retention']) == 1


def test_mocked_tts_creates_unique_files(client, monkeypatch):
    import sys, types
    from pathlib import Path

    class FakeCommunicate:
        def __init__(self, text, voice, rate='+0%', pitch='+0Hz'):
            self.text = text
        async def save(self, target):
            Path(target).write_bytes(b'ID3fake-mp3-data')

    monkeypatch.setitem(sys.modules, 'edge_tts', types.SimpleNamespace(Communicate=FakeCommunicate))
    r1 = client.post('/api/production/tts/synthesize', json={'text': 'First unique narration text', 'provider': 'edge_tts'})
    r2 = client.post('/api/production/tts/synthesize', json={'text': 'Second unique narration text', 'provider': 'edge_tts'})
    assert r1.status_code == 200 and r2.status_code == 200
    assert r1.json()['path'] != r2.json()['path']
    Path(r1.json()['path']).unlink(missing_ok=True)
    Path(r2.json()['path']).unlink(missing_ok=True)


def test_security_middleware_headers_auth_and_csrf(client, monkeypatch):
    r = client.get('/api/health')
    assert r.headers.get('x-content-type-options') == 'nosniff'
    assert r.headers.get('x-frame-options') == 'DENY'
    assert r.headers.get('referrer-policy') == 'no-referrer'

    bad_csrf = client.post('/api/projects', json={'title': 'Evil'}, headers={'Origin': 'https://evil.example'})
    assert bad_csrf.status_code == 403

    monkeypatch.setenv('YTAI_OWNER_API_KEY', 'secret-owner-token')
    assert client.get('/api/health').status_code == 200
    assert client.get('/api/projects').status_code == 401
    assert client.get('/api/projects', headers={'Authorization': 'Bearer wrong'}).status_code == 401
    assert client.get('/api/projects', headers={'Authorization': 'Bearer secret-owner-token'}).status_code == 200
    assert client.get('/api/projects', headers={'X-API-Key': 'secret-owner-token'}).status_code == 200


def test_schema_migrations_are_tracked_and_idempotent(client):
    from app.database.migrations import MIGRATIONS, run_migrations, get_schema_version
    from app.database.session import engine
    info = get_schema_version(engine)
    assert info['applied_count'] >= 3
    assert info['current_version'] == MIGRATIONS[-1][0]
    assert run_migrations(engine) == []


def test_durable_job_queue_enqueue_recover_cancel_and_retry(client):
    from app.core.job_queue import enqueue_job, recover_stale_jobs, register_handler
    from app.database.session import SessionLocal
    from app.models.jobs import DurableJob

    register_handler('noop_test', lambda payload: {'ok': True, 'x': payload.get('x')})
    db = SessionLocal()
    j = enqueue_job(db, 'noop_test', {'x': 42})
    j.status = 'running'
    db.commit()
    jid = j.id
    db.close()

    assert recover_stale_jobs() == 1
    assert client.post(f'/api/system/jobs/{jid}/cancel').status_code == 200
    retried = client.post(f'/api/system/jobs/{jid}/retry')
    assert retried.status_code == 200
    assert retried.json()['status'] == 'completed'
    assert retried.json()['result'] == {'ok': True, 'x': 42}
    jobs = client.get('/api/system/jobs').json()
    assert any(item['id'] == jid for item in jobs)


def test_proportional_subtitles_and_preview_endpoint(client):
    from app.production.subtitles import build_proportional_srt
    scenes = [{'title': 'S1', 'duration': 10, 'narration': 'This is a long sentence that should split cleanly into multiple readable subtitle cues for documentary viewers.'}]
    srt = build_proportional_srt(scenes, max_chars=40)
    assert '00:00:00,000 -->' in srt and '--> 00:00:10,000' in srt
    assert srt.count('-->') >= 2

    sample = client.post('/api/production/samples/install').json()
    pid = sample['projects'][0]['id']
    prev = client.post(f'/api/production/projects/{pid}/subtitles/preview')
    assert prev.status_code == 200
    assert '-->' in prev.json()['srt']


def test_publishing_preflight_seo_and_rights_sidecar(client):
    from app.production.engine import STORAGE
    sample_vid = STORAGE / 'exports' / 'Documentary_Production_Engine_Shorts_Sample_vertical_2.mp4'
    res = client.post('/api/publishing/preflight', json={
        'title': 'Inside the Normandy Supply Line',
        'description': 'Primary records explained. #history #documentary',
        'tags': ['history', 'documentary'],
        'privacy_status': 'private',
        'video_path': str(sample_vid),
    })
    assert res.status_code == 200
    data = res.json()
    assert data['ready'] is True
    assert any(c['check'] == 'rights_sidecar_present' and c['passed'] for c in data['checks'])


def test_analytics_bulk_csv_import(client):
    csv_text = (
        'video_id,title,period_start,period_end,views,impressions,ctr,watch_minutes\n'
        'VID_A,Doc A,2026-01-01,2026-01-31,1500,20000,5.5,9200\n'
        'BAD_ROW,Missing dates,,,,,0,0\n'
    )
    res = client.post('/api/analytics/import/csv', json={'csv_text': csv_text})
    assert res.status_code == 200
    assert res.json()['imported'] == 1
    assert res.json()['skipped'] == 1
    vids = client.get('/api/analytics/videos').json()
    assert any(v['video_id'] == 'VID_A' and v['data_source'] == 'csv_import' for v in vids)


def test_agent_runner_honest_unconfigured_and_mocked_execution(client, monkeypatch):
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    monkeypatch.delenv('ANTHROPIC_API_KEY', raising=False)
    r1 = client.post('/api/orchestrator/agents/fact_checker/run', json={'input': {'claim': 'Sample'}})
    assert r1.status_code == 200
    assert r1.json()['status'] == 'prepared'
    assert r1.json()['result']['execution'] == 'prepared_not_executed'
