"""Offline policy tests. Load application functions without launching their UIs or SDKs."""
import ast
import asyncio
import io
import hashlib
import uuid
import os
from pathlib import Path
import re
import secrets
import shutil
import tempfile
import traceback
import unittest
from decimal import Decimal
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
TEAMS = "advanced_ai_agents/multi_agent_apps/agent_teams/"
VIDEO = "advanced_llm_apps/multimodal_video_moment_finder/backend/"


class Rejected(Exception):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, kwargs)


def functions(path, *names, **fixtures):
    tree = ast.parse((ROOT / path).read_text())
    nodes = [n for n in ast.walk(tree) if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
             and n.name in names]
    assert len(nodes) == len(names)
    for node in nodes:
        node.decorator_list = []
    code = "from __future__ import annotations\n" + "\n".join(map(ast.unparse, nodes))
    ns = dict(globals(), HTTPException=Rejected, **fixtures)
    exec(compile(code, path, "exec"), ns)
    return Obj(**{name: ns[name] for name in names})


class Maintenance(unittest.TestCase):
    def test_budget(self):
        app = functions("starter_ai_agents/ai_x402_paying_agent/x402_paying_agent.py",
                        "RunBudget", "atomic_limit")
        with patch.dict(os.environ, MAX_TOTAL_USDC="0.07"):
            budget = app.RunBudget(Decimal("0.05"))
        offer = Obj(network="eip155:84532", scheme="exact",
                    asset="0x036cbd53842c5426634e7929541ec2318f3dcf7e")
        for amount in ("", "-1", "0", "0.001", "50001", "NaN", "１２"):
            offer.amount = amount
            with self.assertRaises(ValueError):
                budget.select(2, [offer])
        offer.amount = "40000"
        self.assertEqual(budget.select(2, [offer, offer]), [offer])
        with self.assertRaises(ValueError):
            budget.select(2, [offer])
        self.assertEqual(budget.remaining, 30000)
        with self.assertRaises(ValueError):
            app.atomic_limit(Decimal("NaN"))

    def test_scheduler(self):
        for project, key, live in [
            ("always_on_hn_briefing_agent", "AGENTSCOUT_TRIGGER_SECRET", "AGENTSCOUT_LIVE_HN"),
            ("release_radar_agent", "RELEASE_RADAR_TRIGGER_SECRET", "RELEASE_RADAR_LIVE_GITHUB"),
        ]:
            app = functions(f"always_on_agents/{project}/scheduler_api.py", "_as_bool", "checked_payload")
            request = Obj(headers={})
            with patch.dict(os.environ, {key: "test", live: "true"}):
                for payload in ({}, {"live": True}, {"live": False, "dry_run": False}, []):
                    with self.assertRaises(Rejected):
                        app.checked_payload(request, payload)
                self.assertFalse(app.checked_payload(request, {"live": False})["live"])
                request.headers["x-trigger-key"] = "test"
                self.assertTrue(app.checked_payload(request, {})["live"])

    def test_service_key(self):
        guard = functions(TEAMS + "ai_travel_planner_agent_team/backend/router/plan.py",
                          "require_plan_key", Header=Mock()).require_plan_key
        with patch.dict(os.environ, BACKEND_API_SECRET=""):
            with self.assertRaises(Rejected):
                guard("")
            os.environ["BACKEND_API_SECRET"] = "fixture"
            with self.assertRaises(Rejected):
                guard("other")
            guard("fixture")

    def test_failed_upload(self):
        with tempfile.TemporaryDirectory() as target:
            app = functions(VIDEO + "server.py", "upload_video", uploads_dir=Path(target),
                            File=Mock(), Form=Mock(), store=Mock(ingest_video=Mock(return_value={"error":"invalid"})))
            upload = Obj(filename="clip.mp4", file=io.BytesIO(b"not a video"))
            with self.assertRaises(Rejected):
                app.upload_video(upload, 1)
            self.assertEqual(list(Path(target).iterdir()), [])

    def test_delete_can_retry(self):
        delete = functions(VIDEO + "video_store.py", "delete_video").delete_video
        with tempfile.TemporaryDirectory() as directory:
            store = Obj(frames_dir=Path(directory), collection=Mock())
            store.collection.get.return_value = {"ids":["row"], "metadatas":[{}]}
            (store.frames_dir / "abc12345").mkdir()
            with patch.object(Path, "rename", side_effect=OSError):
                with self.assertRaises(OSError):
                    delete(store, "abc12345")
            store.collection.delete.assert_not_called()
            self.assertTrue(delete(store, "abc12345"))
            store.collection.delete.assert_called_once_with(ids=["row"])

    def test_separate_contracts(self):
        for local in [False, True]:
            project = TEAMS + "ai_legal_agent_team/"
            file = "local_ai_legal_agent_team/local_legal_agent.py" if local else "legal_agent_team.py"
            st = Obj(session_state=Obj(qdrant_url="offline", qdrant_api_key="demo", openai_api_key="demo"))
            app = functions(project + file, "init_qdrant", st=st, Qdrant=Obj,
                            OllamaEmbedder=Mock(), OpenAIEmbedder=Mock())
            self.assertNotEqual(app.init_qdrant().collection, app.init_qdrant().collection)

    def test_local_contract_waits_for_the_index(self):
        def index(counts, exists=True, text="Agreement"):
            db = Mock(exists=Mock(return_value=exists), get_count=Mock(side_effect=counts))
            base, clock = Mock(), Mock()
            app = functions(TEAMS + "ai_legal_agent_team/local_ai_legal_agent_team/local_legal_agent.py",
                            "process_document", st=Mock(), time=clock, Knowledge=Mock(return_value=base),
                            PdfReader=Mock(return_value=Obj(pages=[Obj(extract_text=lambda: text)])))
            upload = Obj(getbuffer=lambda: b"%PDF")
            try:
                return app.process_document(upload, db) is base, clock.sleep.call_count
            except Exception as error:
                return str(error), clock.sleep.call_count
        self.assertEqual(index([3]), (True, 1))
        self.assertEqual(index([0, 0, 3]), (True, 3))
        failed = ("Error processing document: No document pages were indexed", 5)
        self.assertEqual(index([0] * 5), failed)
        self.assertEqual(index([], exists=False), failed)
        message, waits = index([3], text=" \n")
        self.assertIn("no readable text", message)
        self.assertEqual(waits, 0)

    def test_source_change_and_failure(self):
        path = ROOT / "rag_tutorials/corrective_rag/corrective_rag.py"
        source = path.read_text()
        section = source[source.index("url = st.text_input(\"Enter document URL"):source.index("class GraphState")]
        class State(dict):
            __setattr__ = dict.__setitem__
            __getattr__ = dict.__getitem__
        state = State(qdrant_url="offline", doc_url="", qdrant_api_key="", openai_api_key="")
        st = Obj(session_state=state, text_input=Mock(return_value="first"),
                 error=Mock(), stop=Mock(side_effect=Rejected))
        load = Mock(return_value=["one"])
        client = Mock()
        ns = dict(globals(), st=st, input_option="URL", load_documents=load,
                  RecursiveCharacterTextSplitter=Mock(), QdrantClient=Mock(return_value=client),
                  VectorParams=Mock(), Distance=Mock(), embeddings=Mock(), Qdrant=Mock())
        exec(section, ns)
        exec(section, ns)
        self.assertEqual(load.call_count, 1)
        st.text_input.return_value = "second"
        load.return_value = []
        with self.assertRaises(Rejected):
            exec(section, ns)
        self.assertIsNone(state.retriever)
        load.return_value = ["two"]
        exec(section, ns)
        first, second = client.create_collection.call_args_list
        self.assertNotEqual(first.kwargs["collection_name"], second.kwargs["collection_name"])
        client.delete_collection.assert_not_called()
        # A changed credential must not keep answering through the old client.
        for field in ("qdrant_api_key", "openai_api_key"):
            exec(section, ns)
            calls = client.create_collection.call_count
            state[field] = "rotated"
            exec(section, ns)
            self.assertEqual(client.create_collection.call_count, calls + 1, field)
        self.assertEqual(ns["QdrantClient"].call_args.kwargs["api_key"], "rotated")

    def test_optimizer(self):
        async def exercise():
            session = {"scenarios":[1], "evals":[1], "skill_files":{}}
            factory = Mock(side_effect=ValueError("initialization failed"))
            app = functions("agent_skills/self-improving-agent-skills/backend/app.py",
                            "start_optimization", "stop_optimization", sessions={"sid":session},
                            SkillOptimizer=factory, validate_evals=Mock(), resolve_model=str, logger=Mock())
            request = Obj(model="demo", gemini_api_key="", max_rounds=1, min_gain=0, holdout_fraction=0)
            await app.start_optimization("sid", request)
            await session["worker"]
            self.assertEqual(session["status"], "error")
            factory.side_effect = None
            factory.return_value.optimize = lambda **kw: asyncio.sleep(60)
            await app.start_optimization("sid", request)
            await asyncio.sleep(0)
            await app.stop_optimization("sid")
            self.assertTrue(session["worker"].cancelled())
            self.assertEqual(session["status"], "stopped")
        asyncio.run(exercise())


if __name__ == "__main__":
    unittest.main()
