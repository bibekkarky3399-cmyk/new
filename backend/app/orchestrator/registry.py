# The ten specialists in specialists.py are added when agents.py is imported.
AGENTS = [
    {"id":"audience_researcher","name":"Audience Researcher","department":"Research","stage":"audience_definition","responsibility":"Define audience segments, needs, questions and content gaps.","inputs":["niche","channel_context"],"outputs":["audience_profile","viewer_questions"],"tools":["niche_profile_read","research_read"],"memory":["channel_preferences","audience_findings"]},
    {"id":"trend_analyst","name":"Trend Analyst","department":"Research","stage":"topic_discovery","responsibility":"Evaluate available topic-interest signals without inventing demand.","inputs":["topic","dated_observations"],"outputs":["trend_assessment","uncertainties"],"tools":["trend_observations_read","competitor_search","wikipedia_pageviews"],"memory":["trend_history"]},
    {"id":"investigative_researcher","name":"Investigative Researcher","department":"Research","stage":"research","responsibility":"Collect primary and official sources and preserve provenance.","inputs":["research_question","source_urls"],"outputs":["source_register","research_report"],"tools":["web_search","research_report_create"],"memory":["research_history"]},
    {"id":"idea_strategist","name":"Idea Strategist","department":"Content","stage":"idea_generation","responsibility":"Generate and rank concepts using transparent editorial scoring.","inputs":["niche","topic_seed","research_report"],"outputs":["ranked_ideas","shortlist"],"tools":["competitor_search","memory_read"],"memory":["audience_findings","strategy_findings"]},
    {"id":"scriptwriter","name":"Documentary Scriptwriter","department":"Content","stage":"script_generation","responsibility":"Structure an evidence-led documentary script and scene outline.","inputs":["selected_idea","research_report"],"outputs":["script_draft","scene_outline"],"tools":["script_workspace"],"memory":["approved_style_guide"]},
    {"id":"fact_checker","name":"Fact Checker","department":"Research","stage":"fact_checking","responsibility":"Map claims to evidence and flag unsupported or conflicting claims.","inputs":["script_draft","source_register"],"outputs":["claim_matrix","discrepancy_report"],"tools":["source_compare"],"memory":["correction_log"]},
    {"id":"footage_researcher","name":"Footage Researcher","department":"Media","stage":"footage_research","responsibility":"Find original footage sources and capture asset provenance.","inputs":["scene_outline","research_topic"],"outputs":["footage_candidates","source_links"],"tools":["media_catalogue"],"memory":["trusted_archives"]},
    {"id":"rights_specialist","name":"Rights Specialist","department":"Media","stage":"rights_verification","responsibility":"Record license, public-domain basis, restrictions and attribution for every asset.","inputs":["footage_candidates","rights_documents"],"outputs":["rights_register","clearance_decision"],"tools":["rights_rules"],"memory":["rights_decisions"]},
    {"id":"production_planner","name":"Production Planner","department":"Media","stage":"production_planning","responsibility":"Create scene sequence, durations, narration and editing requirements.","inputs":["approved_script","cleared_assets"],"outputs":["production_timeline"],"tools":["timeline_editor"],"memory":["editing_presets"]},
    {"id":"analytics_analyst","name":"Analytics Analyst","department":"Business","stage":"analytics","responsibility":"Compare measured video performance and distinguish unavailable metrics.","inputs":["analytics_period","video_metrics"],"outputs":["performance_report","comparisons"],"tools":["youtube_analytics"],"memory":["performance_history"]},
    {"id":"learning_analyst","name":"Learning Analyst","department":"Business","stage":"learning","responsibility":"Extract provisional patterns and document sample size and uncertainty.","inputs":["performance_report","experiment_annotations"],"outputs":["learning_findings"],"tools":["memory_write"],"memory":["strategy_memory"]},
    {"id":"strategy_planner","name":"Strategy Planner","department":"Business","stage":"strategy_improvement","responsibility":"Turn evidence into bounded next-batch hypotheses, not automatic strategy changes.","inputs":["learning_findings","channel_goals"],"outputs":["next_batch_plan"],"tools":["memory_read"],"memory":["strategy_memory","channel_goals"]},
]

STAGES = [
    ("channel_setup","Channel setup","orchestrator"),
    ("audience_definition","Audience definition","audience_researcher"),
    ("topic_discovery","Topic discovery","trend_analyst"),
    ("research","Research","investigative_researcher"),
    ("idea_generation","Idea generation","idea_strategist"),
    ("idea_selection","Idea selection","idea_strategist"),
    ("script_generation","Script generation","scriptwriter"),
    ("fact_checking","Fact-checking","fact_checker"),
    ("footage_research","Footage research","footage_researcher"),
    ("rights_verification","Rights verification","rights_specialist"),
    ("production_planning","Production planning","production_planner"),
    ("voice_generation","Voice generation","production_planner"),
    ("video_rendering","Video rendering","production_planner"),
    ("thumbnail_generation","Thumbnail generation","scriptwriter"),
    ("seo_packaging","SEO packaging","scriptwriter"),
    ("quality_control","Quality control","fact_checker"),
    ("human_approval","Human approval","orchestrator"),
    ("youtube_publishing","YouTube publishing","orchestrator"),
    ("analytics","Analytics","analytics_analyst"),
    ("learning","Learning & strategy","strategy_planner"),
]

# Work by these agents never takes effect without a person's approval.
HUMAN_APPROVAL = {"scriptwriter", "fact_checker", "rights_specialist", "strategy_planner"}

AGENT_BY_ID = {a["id"]: a for a in AGENTS}
STAGE_BY_ID = {s[0]: {"id":s[0],"name":s[1],"agent_id":s[2]} for s in STAGES}
