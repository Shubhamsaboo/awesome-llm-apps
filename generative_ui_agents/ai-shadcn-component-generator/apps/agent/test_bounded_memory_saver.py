import asyncio
import unittest

from langgraph.checkpoint.base import empty_checkpoint

from src.bounded_memory_saver import BoundedMemorySaver


class BoundedMemorySaverTests(unittest.TestCase):
    def checkpoint(self, value):
        checkpoint = empty_checkpoint()
        checkpoint["channel_values"] = {"messages": [value]}
        checkpoint["channel_versions"] = {"messages": 1}
        return checkpoint

    def put(self, saver, thread_id):
        return saver.put(
            {"configurable": {"thread_id": thread_id, "checkpoint_ns": ""}},
            self.checkpoint(thread_id), {}, {"messages": 1},
        )

    def test_eviction_removes_payloads_and_pending_writes(self):
        saver = BoundedMemorySaver(max_threads=1)
        first = self.put(saver, "first")
        saver.put_writes(first, [("messages", "pending")], "task")
        second = self.put(saver, "second")

        self.assertIsNone(saver.get_tuple(first))
        self.assertFalse(any(key[0] == "first" for key in saver.blobs))
        self.assertFalse(any(key[0] == "first" for key in saver.writes))
        self.assertEqual(saver.get_tuple(second).checkpoint["channel_values"]["messages"], ["second"])

    def test_explicit_deletion_removes_eviction_tracking(self):
        saver = BoundedMemorySaver(max_threads=1)
        self.put(saver, "first")
        saver.delete_thread("first")
        self.assertNotIn("first", saver._insertion_order)
        self.put(saver, "second")
        self.assertEqual(list(saver._insertion_order), ["second"])

    def test_async_saves_also_evict_payloads(self):
        saver = BoundedMemorySaver(max_threads=1)
        self.put(saver, "first")
        asyncio.run(saver.aput(
            {"configurable": {"thread_id": "second", "checkpoint_ns": ""}},
            self.checkpoint("second"), {}, {"messages": 1},
        ))
        self.assertEqual({key[0] for key in saver.blobs}, {"second"})


if __name__ == "__main__":
    unittest.main()
