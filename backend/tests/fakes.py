"""A local stand-in for model providers. It speaks the real Ollama, OpenAI-compatible and Anthropic wire formats,
so tests exercise the application's own HTTP, parsing, validation and accounting code. It is not a model."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SOURCE_TEXT = ("The Liberty ship programme built 2,710 cargo ships between 1941 and 1945. Yards in the United States used welded sections instead of rivets. "
               "The SS Robert E. Peary was assembled in under five days in November 1942 as a demonstration. Early welded hulls sometimes cracked in cold water. ") * 4
QUOTE = "built 2,710 cargo ships between 1941 and 1945"


def reply_for(schema: dict, material: dict) -> dict:
    keys = set(schema["properties"])
    scenes = material.get("scenes", [])
    if (special := specialist_reply(keys, material)) is not None:
        return special
    if "segments" in keys:
        return {"segments": [{"name": "History viewers", "description": "Adults who enjoy industrial history.", "needs": ["Clear evidence"], "basis": "assumption"}], "viewer_questions": ["How were they built?", "Why so fast?", "What went wrong?"], "content_gaps": [], "assumptions_to_test": ["Viewers want engineering detail"]}
    if keys == {"topics"}:
        return {"topics": [{"topic": "Liberty ships", "wikipedia_title": "Liberty ship"}]}
    if "uncertainties" in keys:
        return {"topics": [{"topic": "Liberty ships", "interest": "steady", "explanation": "Reader interest is steady.", "signal_ids": [1]}], "summary": "Steady curiosity, not measured YouTube demand.", "uncertainties": ["YouTube demand is unknown"]}
    if keys == {"queries"}:
        return {"queries": ["Liberty ship construction", "Liberty ship welding"]}
    if "findings" in keys:
        sid = material["sources"][0]["source_id"]
        return {"summary": "Yards built thousands of ships by welding sections.", "findings": [{"statement": "2,710 ships were built.", "source_id": sid, "quote": QUOTE}, {"statement": "Invented.", "source_id": sid, "quote": "this sentence is not in the source at all"},
                {"statement": "Welding replaced rivets.", "source_id": sid, "quote": "used welded sections instead of rivets"}, {"statement": "Hulls cracked.", "source_id": sid, "quote": "Early welded hulls sometimes cracked in cold water"}], "conflicts": [], "open_questions": []}
    if "ideas" in keys:
        scores = lambda n: dict.fromkeys(("niche_fit", "originality", "evidence_strength", "footage_potential", "hook_strength", "ease_of_production"), n)
        return {"ideas": [{"title": f"Liberty ships, part {n}", "angle": "Engineering", "hook": "A ship in five days.", "target_viewer": "History viewers", "rationale": "Well sourced.", "risks": "Familiar topic", "source_ids": [], "scores": scores(n)} for n in (5, 8, 6)]}
    if "scenes" in keys and "seconds" in json.dumps(schema):
        sid = material["sources"][0]["source_id"]
        return {"scenes": [{"title": t, "purpose": "Tell the story", "seconds": 6, "key_points": ["Point"], "source_ids": [sid]} for t in ("The race", "The method", "The flaw")]}
    if "narration" in keys and "visual" in keys:
        return {"narration": "Yards built 2,710 cargo ships between 1941 and 1945, joining welded sections instead of rivets.", "visual": "Liberty ship under construction in a shipyard", "source_ids": material["scene"]["source_ids"]}
    if keys == {"claims"}:
        return {"claims": ["2,710 cargo ships were built between 1941 and 1945."]}
    if keys == {"verdicts"}:
        sid = material["sources"][0]["source_id"]
        return {"verdicts": [{"claim_number": c["claim_number"], "status": "supported", "confidence": 0.9, "explanation": "Stated directly.", "evidence": [{"source_id": sid, "quote": QUOTE, "relation": "supports"}]} for c in material["claims"]]}
    if keys == {"scenes"} and "queries" in json.dumps(schema):
        return {"scenes": [{"scene_index": s["scene_index"], "queries": ["liberty ship shipyard"]} for s in scenes]}
    if keys == {"items"}:
        return {"items": [{"candidate_id": x["candidate_id"], "concerns": [], "needs_human_review": False} for x in material["items"]]}
    if keys == {"scenes"}:
        return {"scenes": [{"scene_index": s["scene_index"], "asset_id": s["approved_assets"][0]["asset_id"] if s["approved_assets"] else None, "transition": "cut", "editing_note": "Hold on the hull."} for s in scenes]}
    if "concepts" in keys:
        return {"concepts": [{"headline": h, "scene_index": min(n, len(scenes) - 1) if scenes else n, "style": s, "reason": "Clear"} for n, (h, s) in enumerate((("Five days", "bold_left"), ("Welded fast", "bottom_bar"), ("Cold cracks", "split")))]}
    if "scene_indexes" in keys:
        return {"title": "How yards welded a fleet", "caption": "Welding let shipyards build cargo ships from finished sections.", "hashtags": ["history", "ships"], "scene_indexes": [s["scene_index"] for s in scenes][:2]}
    if "title_options" in keys:
        return {"title_options": ["How yards built Liberty ships", "The welded fleet", "Ships at speed"], "summary": "How wartime shipyards used welding and sections to build cargo ships at speed, and what that speed cost at sea.", "tags": ["liberty ships", "shipbuilding", "history", "welding", "documentary"], "hashtags": ["history"]}
    if "insights" in keys:
        v = material["videos"][0]
        return {"summary": "One video was measured.", "insights": [{"statement": f"The video had {v['views']} views.", "video_ids": [v["video_id"]], "metrics": ["views"], "caution": "One video only."}], "missing_data": ["ctr"]}
    if keys == {"lessons"}:
        return {"lessons": [{"statement": "Engineering stories may hold interest.", "video_ids": material["report"]["insights"][0]["video_ids"], "how_to_test": "Publish another."}]}
    if "experiments" in keys:
        return {"keep_doing": ["Cite sources"], "experiments": [{"change": "Shorter opening", "hypothesis": "More viewers stay", "measure": "Average view duration", "guardrail": "Keep accuracy"}], "next_topics": ["Victory ships"]}
    raise AssertionError(f"No fake reply for {sorted(keys)}")


class FakeProvider:
    def __init__(self):
        self.requests, self.failures, self.replies = [], [], []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args): pass

            def send(self, status, body, kind="application/json", headers=()):
                raw = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(status)
                for k, v in (("Content-Type", kind), ("Content-Length", str(len(raw))), *headers):
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                self.send(200, {"models": [{"name": "fake:latest"}], "data": [{"id": "fake", "type": "model", "display_name": "f", "created_at": "2026-01-01T00:00:00Z"}], "has_more": False})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append((self.path, dict(self.headers), body))
                if outer.failures:
                    status, headers = outer.failures.pop(0)
                    return self.send(status, {"error": {"type": "x", "message": "scripted failure"}}, headers=headers)
                if self.path.startswith("/api/chat"):
                    schema = body["format"]
                elif "chat/completions" in self.path:
                    schema = body["response_format"]["json_schema"]["schema"]
                else:
                    schema = body["output_config"]["format"]["schema"]
                user = body["messages"][-1]["content"]
                text = outer.replies.pop(0) if outer.replies else json.dumps(reply_for(schema, json.JSONDecoder().raw_decode(user.split("Material (JSON):\n", 1)[1])[0] if "Material (JSON):" in user else {}))
                if self.path.startswith("/api/chat"):
                    lines = [{"message": {"content": text[:20]}, "done": False}, {"message": {"content": text[20:]}, "done": True, "done_reason": "stop", "prompt_eval_count": 100, "eval_count": 50}]
                    return self.send(200, "\n".join(map(json.dumps, lines)).encode(), "application/x-ndjson")
                if "chat/completions" in self.path:
                    return self.send(200, {"model": "fake", "choices": [{"message": {"content": text}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 100, "completion_tokens": 50}})
                events = [{"type": "message_start", "message": {"id": "m", "type": "message", "role": "assistant", "model": body["model"], "content": [], "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 100, "output_tokens": 1}}},
                          {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}}, {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text}}, {"type": "content_block_stop", "index": 0},
                          {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None}, "usage": {"output_tokens": 50}}, {"type": "message_stop"}]
                self.send(200, "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode(), "text/event-stream")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def install(self, client, kind="openai_compatible", **extra):
        base = self.url + ("/v1" if kind == "openai_compatible" else "")
        res = client.post("/api/ai/providers", json={"name": "Fake", "kind": kind, "base_url": base, "api_key": "sk-fake-key-123456", "default_model": "fake", "context_tokens": 60000, "requests_per_minute": 1000, "max_retries": 1, **extra})
        assert res.status_code == 201, res.text
        return res.json()


def specialist_reply(keys: set, material: dict) -> dict | None:
    """Answers for the agents in specialists.py."""
    if "opportunities" in keys:
        ids = [e["evidence_id"] for e in material["evidence"]]
        return {"opportunities": [{"topic": "Why welded ships cracked", "target_audience": "History viewers", "search_intent": "learn", "kind": "evergreen", "pillar": "Engineering", "format": "long_form", "gap": "The cited articles do not explain brittle steel.", "appeal": "A clear mystery.", "reason": "Fits the channel.", "production_complexity": "medium", "copyright_risk": "Low with public-domain footage.", "misinformation_risk": "Low with official reports.", "confidence": "low", "next_action": "Read the official report.", "evidence_ids": ids[:2]}]}
    if "frequency_reason" in keys:
        return {"positioning": "Clear engineering history.", "pillars": [{"name": "Engineering", "purpose": "Explain", "audience_problem": "Hard to find clear answers", "share": 70}, {"name": "People", "purpose": "Stories", "audience_problem": "History feels dry", "share": 30}], "series": [{"name": "Built fast", "pillar": "Engineering", "promise": "One build each time", "episodes": ["Ships", "Bridges"]}],
                "long_form": "One deep video.", "shorts": "One detail each.", "evergreen": "Mostly.", "trending": "Rarely.", "retention": "Open on the mystery.", "videos_per_month": 4, "frequency_reason": "Sustainable for one person."}
    if "title_concepts" in keys:
        return {"search_intent": "learn", "viewer_expectation": "An explanation.", "title_concepts": [{"title": t, "thumbnail_text": "Cold cracks", "promise": "Explains the cause."} for t in ("Why welded ships cracked", "The ships that split", "Cold steel at sea")], "search_phrases": ["liberty ship", "welded ship", "ship cracked"], "improvements": []}
    if "pronunciations" in keys:
        return {"pronunciations": [{"written": "SS", "spoken": "S S"}], "pauses": [{"line": 1, "pause_after": 0.8, "delivery": "calm"}], "advice": "Keep it steady."}
    if "prompts" in keys:
        return {"prompts": [{"scene_index": s["scene_index"], "prompt": "Flat illustration of a cargo ship hull in a dry dock at dawn", "negative": "text", "realistic": False} for s in material["scenes"]]}
    if "layout" in keys:
        return {"layout": "timeline", "heading": "How it was built", "text": "", "number": None, "unit": "", "items": [{"label": "First", "detail": "Sections", "value": None}, {"label": "Then", "detail": "Welding", "value": None}]}
    if "edits" in keys:
        return {"edits": [{"scene_index": s["scene_index"], "motion": "zoom_in", "transition": "fade", "overlay_text": "Welded sections" if not s["scene_index"] else "", "reason": "Adds focus"} for s in material["scenes"]], "pacing": "Good."}
    if "designs" in keys:
        return {"designs": [{"headline": "Cold cracks", "scene_index": 0, "style": "clean", "reason": "Curious"}, {"headline": "Built fast", "scene_index": 0, "style": "banner", "reason": "Direct"}]}
    if "original_contribution" in keys:
        return {"risks": [{"category": "Controversial or sensitive subjects", "level": "low", "quote": material["title"], "reason": "War context", "correction": "Keep it factual."}], "original_contribution": "Explains the cause.", "disclosure_advice": "None needed."}
    if "pinned_comment" in keys:
        return {"pinned_comment": "Which ship should we look at next?", "community_post": "A new video is out.", "playlist_name": "Engineering", "checklist": ["Watch it once"]}
    if "viewer_value" in keys:
        return {"viewer_value": "Learns why.", "title_is_accurate": True, "issues": [], "strengths": ["Clear"]}
    return None
