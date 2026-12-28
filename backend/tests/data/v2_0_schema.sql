BEGIN TRANSACTION;
CREATE TABLE agent_runs (
	id INTEGER NOT NULL, 
	workflow_id INTEGER, 
	agent_id VARCHAR(80) NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	input_json JSON NOT NULL, 
	output_json JSON NOT NULL, 
	error TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(workflow_id) REFERENCES workflow_projects (id)
);
CREATE TABLE analytics_reports (
	id INTEGER NOT NULL, 
	report_type VARCHAR(30) NOT NULL, 
	period_start VARCHAR(10) NOT NULL, 
	period_end VARCHAR(10) NOT NULL, 
	title VARCHAR(250) NOT NULL, 
	report_json TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE business_cost_records (
	id INTEGER NOT NULL, 
	category VARCHAR(32) NOT NULL, 
	amount FLOAT NOT NULL, 
	currency VARCHAR(8) NOT NULL, 
	period VARCHAR(32) NOT NULL, 
	video_id VARCHAR(128) NOT NULL, 
	description TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE business_opportunities (
	id INTEGER NOT NULL, 
	channel_id VARCHAR(128) NOT NULL, 
	type VARCHAR(32) NOT NULL, 
	name VARCHAR(240) NOT NULL, 
	partner VARCHAR(240) NOT NULL, 
	status VARCHAR(32) NOT NULL, 
	estimated_value FLOAT NOT NULL, 
	clicks INTEGER NOT NULL, 
	conversions INTEGER NOT NULL, 
	currency VARCHAR(8) NOT NULL, 
	url TEXT NOT NULL, 
	notes TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE competitor_videos (
	id INTEGER NOT NULL, 
	video_title VARCHAR(500) NOT NULL, 
	channel_title VARCHAR(300) NOT NULL, 
	video_url TEXT NOT NULL, 
	published_at VARCHAR(50) NOT NULL, 
	view_count INTEGER, 
	like_count INTEGER, 
	comment_count INTEGER, 
	source VARCHAR(50) NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE durable_jobs (
	id INTEGER NOT NULL, 
	job_type VARCHAR(60) NOT NULL, 
	ref_id INTEGER, 
	status VARCHAR(24) NOT NULL, 
	attempts INTEGER NOT NULL, 
	max_attempts INTEGER NOT NULL, 
	payload_json JSON NOT NULL, 
	result_json JSON NOT NULL, 
	error TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	started_at DATETIME, 
	completed_at DATETIME, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE idea_batches (
	id INTEGER NOT NULL, 
	niche VARCHAR(200) NOT NULL, 
	topic_seed VARCHAR(300) NOT NULL, 
	scoring_version VARCHAR(30) NOT NULL, 
	ideas JSON NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE media_assets (
	id INTEGER NOT NULL, 
	name VARCHAR(240) NOT NULL, 
	path TEXT NOT NULL, 
	media_type VARCHAR(30) NOT NULL, 
	duration FLOAT, 
	rights_status VARCHAR(40) NOT NULL, 
	rights_basis TEXT NOT NULL, 
	source_url TEXT NOT NULL, 
	attribution TEXT NOT NULL, 
	approved BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE monetization_snapshots (
	id INTEGER NOT NULL, 
	channel_id VARCHAR(128) NOT NULL, 
	channel_country VARCHAR(2) NOT NULL, 
	subscribers INTEGER NOT NULL, 
	public_watch_hours_365d FLOAT NOT NULL, 
	public_shorts_views_90d INTEGER NOT NULL, 
	public_uploads_90d INTEGER NOT NULL, 
	ypp_status VARCHAR(32) NOT NULL, 
	verified_in_studio BOOLEAN NOT NULL, 
	notes TEXT NOT NULL, 
	captured_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE niche_profiles (
	id INTEGER NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	description TEXT NOT NULL, 
	target_audience JSON NOT NULL, 
	viewer_interests JSON NOT NULL, 
	viewer_questions JSON NOT NULL, 
	recurring_problems JSON NOT NULL, 
	content_gaps JSON NOT NULL, 
	competitor_channels JSON NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE production_projects (
	id INTEGER NOT NULL, 
	title VARCHAR(240) NOT NULL, 
	format VARCHAR(20) NOT NULL, 
	duration_type VARCHAR(20) NOT NULL, 
	script TEXT NOT NULL, 
	timeline_json JSON NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE projects (
	id INTEGER NOT NULL, 
	title VARCHAR(200) NOT NULL, 
	description TEXT NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE render_jobs (
	id INTEGER NOT NULL, 
	project_id INTEGER NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	progress INTEGER NOT NULL, 
	output_path TEXT NOT NULL, 
	error TEXT NOT NULL, 
	validation_json JSON NOT NULL, 
	created_at DATETIME NOT NULL, 
	completed_at DATETIME, 
	PRIMARY KEY (id)
);
CREATE TABLE research_reports (
	id INTEGER NOT NULL, 
	topic VARCHAR(300) NOT NULL, 
	question TEXT NOT NULL, 
	findings JSON NOT NULL, 
	conflicts JSON NOT NULL, 
	limitations JSON NOT NULL, 
	source_count INTEGER NOT NULL, 
	retrieved_source_count INTEGER NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE research_sources (
	id INTEGER NOT NULL, 
	report_id INTEGER, 
	title VARCHAR(500) NOT NULL, 
	url TEXT NOT NULL, 
	publisher VARCHAR(200) NOT NULL, 
	source_type VARCHAR(50) NOT NULL, 
	authority_level VARCHAR(30) NOT NULL, 
	retrieval_status VARCHAR(100) NOT NULL, 
	published_date VARCHAR(40) NOT NULL, 
	retrieved_at DATETIME NOT NULL, 
	excerpt TEXT NOT NULL, 
	content_hash VARCHAR(64) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(report_id) REFERENCES research_reports (id)
);
CREATE TABLE revenue_records (
	id INTEGER NOT NULL, 
	channel_id VARCHAR(128) NOT NULL, 
	source VARCHAR(32) NOT NULL, 
	amount FLOAT NOT NULL, 
	currency VARCHAR(8) NOT NULL, 
	period VARCHAR(32) NOT NULL, 
	video_id VARCHAR(128) NOT NULL, 
	campaign VARCHAR(240) NOT NULL, 
	evidence VARCHAR(32) NOT NULL, 
	notes TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE schema_migrations (version TEXT PRIMARY KEY, description TEXT NOT NULL, applied_at TEXT NOT NULL);
INSERT INTO "schema_migrations" VALUES('0001_initial_baseline','Record baseline schema created by SQLAlchemy metadata.','2026-12-28T18:05:04.144862+00:00');
INSERT INTO "schema_migrations" VALUES('0002_performance_indexes','Add indexes on hot analytics, render, and orchestration lookup columns.','2026-12-28T18:05:04.145531+00:00');
INSERT INTO "schema_migrations" VALUES('0003_durable_jobs_index','Add composite status/created index on durable_jobs.','2026-12-28T18:05:04.145738+00:00');
CREATE TABLE strategy_memory (
	id INTEGER NOT NULL, 
	category VARCHAR(60) NOT NULL, 
	statement TEXT NOT NULL, 
	evidence_json TEXT NOT NULL, 
	confidence FLOAT NOT NULL, 
	sample_size INTEGER NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE studio_memory_entries (
	id INTEGER NOT NULL, 
	category VARCHAR(60) NOT NULL, 
	"key" VARCHAR(240) NOT NULL, 
	value TEXT NOT NULL, 
	source VARCHAR(120) NOT NULL, 
	confidence FLOAT NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE tasks (
	id INTEGER NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	agent VARCHAR(80) NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	details TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE trend_observations (
	id INTEGER NOT NULL, 
	topic VARCHAR(300) NOT NULL, 
	source VARCHAR(100) NOT NULL, 
	signal_type VARCHAR(60) NOT NULL, 
	value FLOAT, 
	period VARCHAR(100) NOT NULL, 
	notes TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE video_performance (
	id INTEGER NOT NULL, 
	channel_id VARCHAR(128) NOT NULL, 
	video_id VARCHAR(128) NOT NULL, 
	title VARCHAR(500) NOT NULL, 
	published_at VARCHAR(40) NOT NULL, 
	period_start VARCHAR(10) NOT NULL, 
	period_end VARCHAR(10) NOT NULL, 
	views INTEGER NOT NULL, 
	impressions INTEGER NOT NULL, 
	ctr FLOAT NOT NULL, 
	watch_minutes FLOAT NOT NULL, 
	average_view_duration FLOAT NOT NULL, 
	subscribers_gained INTEGER NOT NULL, 
	subscribers_lost INTEGER NOT NULL, 
	likes INTEGER NOT NULL, 
	comments INTEGER NOT NULL, 
	shares INTEGER NOT NULL, 
	estimated_revenue FLOAT NOT NULL, 
	traffic_sources_json TEXT NOT NULL, 
	retention_json TEXT NOT NULL, 
	packaging_json TEXT NOT NULL, 
	production_minutes FLOAT NOT NULL, 
	data_source VARCHAR(40) NOT NULL, 
	fetched_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_video_period UNIQUE (channel_id, video_id, period_start, period_end)
);
CREATE TABLE workflow_events (
	id INTEGER NOT NULL, 
	workflow_id INTEGER NOT NULL, 
	stage_id VARCHAR(60) NOT NULL, 
	action VARCHAR(30) NOT NULL, 
	actor VARCHAR(160) NOT NULL, 
	notes TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(workflow_id) REFERENCES workflow_projects (id)
);
CREATE TABLE workflow_projects (
	id INTEGER NOT NULL, 
	title VARCHAR(240) NOT NULL, 
	niche VARCHAR(240) NOT NULL, 
	source_idea_id VARCHAR(80) NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	stages_json JSON NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE youtube_channels (
	id INTEGER NOT NULL, 
	channel_id VARCHAR(128) NOT NULL, 
	title VARCHAR(240) NOT NULL, 
	custom_url VARCHAR(240) NOT NULL, 
	thumbnail_url TEXT NOT NULL, 
	token_ciphertext TEXT NOT NULL, 
	token_updated_at DATETIME NOT NULL, 
	connected BOOLEAN NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE youtube_oauth_states (
	id INTEGER NOT NULL, 
	state VARCHAR(128) NOT NULL, 
	expires_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE youtube_upload_requests (
	id INTEGER NOT NULL, 
	idempotency_key VARCHAR(160) NOT NULL, 
	channel_id VARCHAR(128) NOT NULL, 
	video_path TEXT NOT NULL, 
	file_sha256 VARCHAR(64) NOT NULL, 
	title VARCHAR(100) NOT NULL, 
	description TEXT NOT NULL, 
	tags_json TEXT NOT NULL, 
	category_id VARCHAR(8) NOT NULL, 
	privacy_status VARCHAR(16) NOT NULL, 
	publish_at VARCHAR(64) NOT NULL, 
	thumbnail_path TEXT NOT NULL, 
	playlist_id VARCHAR(128) NOT NULL, 
	approval_status VARCHAR(24) NOT NULL, 
	approval_phrase VARCHAR(64) NOT NULL, 
	approved_by VARCHAR(160) NOT NULL, 
	approved_at DATETIME, 
	upload_status VARCHAR(24) NOT NULL, 
	progress INTEGER NOT NULL, 
	youtube_video_id VARCHAR(128) NOT NULL, 
	error TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE INDEX ix_projects_id ON projects (id);
CREATE INDEX ix_projects_status ON projects (status);
CREATE INDEX ix_tasks_status ON tasks (status);
CREATE INDEX ix_tasks_id ON tasks (id);
CREATE INDEX ix_research_reports_topic ON research_reports (topic);
CREATE INDEX ix_trend_observations_topic ON trend_observations (topic);
CREATE UNIQUE INDEX ix_youtube_oauth_states_state ON youtube_oauth_states (state);
CREATE UNIQUE INDEX ix_youtube_channels_channel_id ON youtube_channels (channel_id);
CREATE UNIQUE INDEX ix_youtube_upload_requests_idempotency_key ON youtube_upload_requests (idempotency_key);
CREATE INDEX ix_youtube_upload_requests_channel_id ON youtube_upload_requests (channel_id);
CREATE INDEX ix_monetization_snapshots_channel_id ON monetization_snapshots (channel_id);
CREATE INDEX ix_video_performance_video_id ON video_performance (video_id);
CREATE INDEX ix_video_performance_period_end ON video_performance (period_end);
CREATE INDEX ix_video_performance_channel_id ON video_performance (channel_id);
CREATE INDEX ix_video_performance_period_start ON video_performance (period_start);
CREATE INDEX ix_strategy_memory_category ON strategy_memory (category);
CREATE INDEX ix_analytics_reports_report_type ON analytics_reports (report_type);
CREATE INDEX ix_studio_memory_entries_category ON studio_memory_entries (category);
CREATE INDEX ix_studio_memory_entries_key ON studio_memory_entries ("key");
CREATE INDEX ix_durable_jobs_job_type ON durable_jobs (job_type);
CREATE INDEX ix_durable_jobs_status ON durable_jobs (status);
CREATE INDEX ix_durable_jobs_ref_id ON durable_jobs (ref_id);
CREATE INDEX ix_research_sources_report_id ON research_sources (report_id);
CREATE INDEX ix_workflow_events_stage_id ON workflow_events (stage_id);
CREATE INDEX ix_workflow_events_workflow_id ON workflow_events (workflow_id);
CREATE INDEX ix_agent_runs_agent_id ON agent_runs (agent_id);
CREATE INDEX ix_agent_runs_workflow_id ON agent_runs (workflow_id);
CREATE INDEX ix_render_jobs_project_status ON render_jobs (project_id, status);
CREATE INDEX ix_strategy_memory_status ON strategy_memory (status);
CREATE INDEX ix_video_performance_vid_end ON video_performance (video_id, period_end);
CREATE INDEX ix_upload_requests_status ON youtube_upload_requests (upload_status);
CREATE INDEX ix_durable_jobs_status_created ON durable_jobs (status, created_at);
COMMIT;