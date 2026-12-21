"""Offline checks for chunking and Realtime error handling."""

import base64
from types import SimpleNamespace
import unittest

from speech import split_text, synthesize


def event(kind, **fields):
    return SimpleNamespace(type=kind, **fields)


AUDIO = event("response.output_audio.delta", delta=base64.b64encode(bytes(4800)).decode())
DONE = event("response.done", response=SimpleNamespace(status="completed"))


class Client:
    def __init__(self, events):
        self.events, self.requests, self.closed = events, [], False
        self.realtime = SimpleNamespace(connect=lambda **options: self)
        self.response = SimpleNamespace(create=lambda response: self.requests.append(response))

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.closed = True

    def __iter__(self):
        return iter(self.events)


class SplitTextTests(unittest.TestCase):
    def test_long_text_is_split_without_losing_words(self):
        text = "This is one sentence about Rome. " * 300
        chunks = split_text(text, limit=500)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(chunk) <= 500 for chunk in chunks))
        self.assertEqual(" ".join(chunks).split(), text.split())

    def test_oversized_sentence_is_cut_at_spaces(self):
        text = "word " * 100
        chunks = split_text(text, limit=50)
        self.assertTrue(all(len(chunk) <= 50 for chunk in chunks))
        self.assertEqual(" ".join(chunks).split(), text.split())


class SynthesizeTests(unittest.TestCase):
    def test_every_chunk_is_requested_and_encoded(self):
        client = Client([AUDIO, DONE])
        audio = synthesize(client, "A short sentence. " * 300)
        self.assertGreater(len(client.requests), 1)
        self.assertTrue(audio)
        self.assertTrue(client.closed)

    def test_failures_are_raised_and_the_connection_closed(self):
        cases = {
            "api error": [event("error", error=SimpleNamespace(message="bad voice"))],
            "incomplete": [AUDIO, event("response.done", response=SimpleNamespace(status="incomplete"))],
            "no audio": [DONE],
            "dropped": [AUDIO],
        }
        for name, events in cases.items():
            with self.subTest(name):
                client = Client(events)
                with self.assertRaises(RuntimeError):
                    synthesize(client, "Hello there.")
                self.assertTrue(client.closed)

    def test_empty_text_is_rejected(self):
        with self.assertRaises(ValueError):
            synthesize(Client([]), "   ")


if __name__ == "__main__":
    unittest.main()
