import asyncio
import io
import socket
import unittest
from functools import partial
from unittest.mock import patch

import httpx
from fastapi import HTTPException, UploadFile
from google.adk.events import Event
from google.adk.sessions import InMemorySessionService
from google.genai import types
from starlette.datastructures import Headers

import server
from rag_store import MultimodalRagStore, RackSource


class TextIngestionTests(unittest.TestCase):
    def setUp(self):
        self.store = MultimodalRagStore(dimensions=2)
        with patch.object(self.store, "_embed_text", return_value=[1.0, 0.0]):
            self.existing = self.store.add_text_source("Existing", "Existing evidence")
        self.text = " ".join(f"word{i}" for i in range(300))

    def test_failed_embedding_leaves_existing_state_unchanged(self):
        before = (self.store.sources[:], self.store.chunks[:], self.store.events[:])
        for vectors in ([RuntimeError("unavailable")], [[0.0, 1.0], RuntimeError("unavailable")]):
            with self.subTest(failed_chunk=len(vectors)):
                with patch.object(self.store, "_embed_text", side_effect=vectors):
                    with self.assertRaisesRegex(RuntimeError, "unavailable"):
                        self.store.add_text_source("Failed", self.text)
                self.assertEqual((self.store.sources, self.store.chunks, self.store.events), before)

    def test_success_publishes_all_chunks_and_one_event(self):
        with patch.object(self.store, "_embed_text", return_value=[0.0, 1.0]):
            source = self.store.add_text_source("Complete", self.text)
        chunks = [chunk for chunk in self.store.chunks if chunk.source_id == source.id]
        self.assertEqual(source.chunks, 3)
        self.assertEqual(len(chunks), source.chunks)
        self.assertEqual([chunk.metadata["chunk_index"] for chunk in chunks], [1, 2, 3])
        self.assertEqual(len(self.store.sources), 2)
        self.assertEqual(len(self.store.events), 2)
        self.assertEqual(self.store.events[-1]["source_id"], source.id)

    def test_seed_source_does_not_emit_an_event(self):
        before = self.store.events[:]
        with patch.object(self.store, "_embed_text", return_value=[0.0, 1.0]):
            source = self.store.add_text_source("Seed", self.text, seed=True)
        self.assertIn(source, self.store.sources)
        self.assertEqual(self.store.events, before)


class RequestSessionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.sessions = InMemorySessionService()
        self.existing = await self.sessions.create_session(
            app_name=server.APP_NAME, user_id=server.USER_ID
        )
        self.addCleanup(patch.stopall)
        patch.object(server, "ADK_AVAILABLE", True).start()
        patch.object(server, "session_service", self.sessions).start()

    async def assert_existing_session_only(self):
        remaining = await self.sessions.list_sessions(
            app_name=server.APP_NAME, user_id=server.USER_ID
        )
        self.assertEqual([session.id for session in remaining.sessions], [self.existing.id])

    async def test_success_releases_request_session_and_returns_last_text(self):
        async def events(**kwargs):
            for text in ("Working", "Grounded answer"):
                yield Event(author="agent", content=types.Content(parts=[types.Part(text=text)]))

        with patch.object(server, "Runner") as runner:
            runner.return_value.run_async.side_effect = events
            answer = await server._run_adk_agent("Question", {"matches": []})
        self.assertEqual(answer, "Grounded answer")
        await self.assert_existing_session_only()

    async def test_model_failure_releases_request_session(self):
        async def events(**kwargs):
            raise RuntimeError("model unavailable")
            yield

        with patch.object(server, "Runner") as runner:
            runner.return_value.run_async.side_effect = events
            with self.assertRaisesRegex(RuntimeError, "model unavailable"):
                await server._run_adk_agent("Question", {"matches": []})
        await self.assert_existing_session_only()

    async def test_cancellation_releases_request_session(self):
        async def events(**kwargs):
            raise asyncio.CancelledError()
            yield

        with patch.object(server, "Runner") as runner:
            runner.return_value.run_async.side_effect = events
            with self.assertRaises(asyncio.CancelledError):
                await server._run_adk_agent("Question", {"matches": []})
        await self.assert_existing_session_only()


class UploadLimitTests(unittest.IsolatedAsyncioTestCase):
    async def test_small_and_exact_limit_uploads_preserve_bytes_and_metadata(self):
        for size in (16, 32):
            with self.subTest(size=size):
                data = b"x" * size
                upload = UploadFile(
                    io.BytesIO(data), filename="sample.pdf",
                    headers=Headers({"content-type": "application/pdf"}),
                )
                source = RackSource("saved", "Sample", "pdf", "Notes", 1)
                with patch.object(server, "MAX_UPLOAD_BYTES", 32, create=True), \
                     patch.object(server.RAG_STORE, "add_file_source", return_value=source) as add, \
                     patch.object(server.RAG_STORE, "snapshot", return_value={"sources": [source.id]}):
                    response = await server.add_file_source(upload, "Sample", "Notes")
                add.assert_called_once_with(
                    title="Sample", data=data, mime_type="application/pdf", notes="Notes"
                )
                self.assertEqual(response["source"]["id"], source.id)
                self.assertEqual(response["space"], {"sources": [source.id]})

    async def test_oversize_upload_stops_reading_after_limit_plus_one(self):
        for size in (33, 4096):
            with self.subTest(size=size):
                stream = io.BytesIO(b"x" * size)
                upload = UploadFile(stream, filename="large.pdf")
                with patch.object(server, "MAX_UPLOAD_BYTES", 32, create=True), \
                     patch.object(server.RAG_STORE, "add_file_source") as add:
                    with self.assertRaises(HTTPException) as raised:
                        await server.add_file_source(upload, "Large", "")
                self.assertEqual(raised.exception.status_code, 400)
                self.assertEqual(stream.tell(), 33)
                add.assert_not_called()


class UrlIngestionTests(unittest.IsolatedAsyncioTestCase):
    """Real validation, redirect and client code. Only DNS answers and the network are replaced."""

    async def ingest(self, url, dns, reply):
        requests = []

        def lookup(host, *args, **kwargs):
            answers = dns[host]
            answer = answers.pop(0) if isinstance(answers[0], list) else answers
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0)) for ip in answer]

        def handler(request):
            requests.append(request)
            return reply(request)

        client = partial(httpx.AsyncClient, transport=httpx.MockTransport(handler))
        source = RackSource("saved", "Page", "url", "", 1)
        with patch.object(server.socket, "getaddrinfo", lookup), \
             patch.object(server.httpx, "AsyncClient", client), \
             patch.object(server.RAG_STORE, "add_text_source", return_value=source) as self.add, \
             patch.object(server.RAG_STORE, "snapshot", return_value={}):
            try:
                await server.add_url_source(server.UrlSourceRequest(url=url))
            except HTTPException as error:
                return requests, error
        return requests, None

    async def test_connects_to_the_checked_address_when_dns_changes(self):
        requests, error = await self.ingest(
            "https://rebind.test:8443/a?b=c", {"rebind.test": [["93.184.216.34"], ["127.0.0.1"]]},
            lambda request: httpx.Response(200, text="page"))
        self.assertIsNone(error)
        request, = requests
        self.assertEqual(str(request.url), "https://93.184.216.34:8443/a?b=c")
        self.assertEqual(request.headers.get_list("host"), ["rebind.test:8443"])
        self.assertEqual(request.extensions["sni_hostname"], "rebind.test")

    async def test_private_answers_are_refused_before_any_request(self):
        for addresses in (["127.0.0.1"], ["93.184.216.34", "10.0.0.1"], ["::1"], ["169.254.169.254"]):
            with self.subTest(addresses=addresses):
                requests, error = await self.ingest(
                    "http://mixed.test/", {"mixed.test": addresses}, lambda request: httpx.Response(200))
                self.assertEqual((requests, error.status_code), ([], 400))

    async def test_relative_redirect_keeps_the_hostname(self):
        def reply(request):
            if request.url.path == "/start":
                return httpx.Response(302, headers={"location": "../next"})
            return httpx.Response(200, text="page")
        requests, error = await self.ingest("http://site.test/start", {"site.test": ["93.184.216.34"]}, reply)
        self.assertIsNone(error)
        self.assertEqual([r.headers["host"] for r in requests], ["site.test"] * 2)
        self.assertEqual(requests[1].url.path, "/next")
        self.assertEqual(self.add.call_args.args[0], "site.test/next")

    async def test_redirect_to_a_private_address_is_refused(self):
        requests, error = await self.ingest(
            "http://site.test/", {"site.test": ["93.184.216.34"], "inside.test": ["192.168.0.2"]},
            lambda request: httpx.Response(307, headers={"location": "http://inside.test/"}))
        self.assertEqual((len(requests), error.status_code), (1, 400))

    async def test_redirect_loop_and_redirect_without_location_fail(self):
        for headers, count in (({"location": "/"}, 6), ({}, 1)):
            with self.subTest(headers=headers):
                requests, error = await self.ingest(
                    "http://site.test/", {"site.test": ["93.184.216.34"]},
                    lambda request: httpx.Response(302, headers=headers))
                self.assertEqual((len(requests), error.status_code), (count, 400))

    async def test_next_checked_address_is_tried_when_one_is_down(self):
        def reply(request):
            if request.url.host == "2606:2800:220:1::1":
                raise httpx.ConnectError("no route", request=request)
            return httpx.Response(200, text="page")
        dns = {"dual.test": ["2606:2800:220:1::1", "93.184.216.34"]}
        requests, error = await self.ingest("http://dual.test/", dns, reply)
        self.assertIsNone(error)
        self.assertEqual([r.url.host for r in requests], dns["dual.test"])
        requests, error = await self.ingest("http://dual.test/", {"dual.test": dns["dual.test"][:1]}, reply)
        self.assertEqual((len(requests), error.status_code), (1, 400))

    async def test_private_urls_can_still_be_enabled(self):
        with patch.dict(server.os.environ, ALLOW_PRIVATE_URLS="true"):
            requests, error = await self.ingest(
                "http://localhost:9000/docs", {}, lambda request: httpx.Response(200, text="page"))
        self.assertIsNone(error)
        self.assertEqual(str(requests[0].url), "http://localhost:9000/docs")


if __name__ == "__main__":
    unittest.main()
