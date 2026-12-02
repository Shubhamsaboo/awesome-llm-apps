from copy import deepcopy
from types import SimpleNamespace
import unittest

from src.todos import manage_todos


class TodoIdentityTests(unittest.TestCase):
    def test_duplicate_and_missing_ids_get_distinct_identities(self):
        todos = [
            {"id": "keep", "title": "First"},
            {"id": "keep", "title": "Second"},
            {"title": "Third"},
            {"id": "", "title": "Fourth"},
        ]
        before = deepcopy(todos)
        command = manage_todos.func(todos, SimpleNamespace(tool_call_id="call-1"))
        result = command.update["todos"]
        self.assertEqual(len({todo["id"] for todo in result}), 4)
        self.assertEqual(result[0]["id"], "keep")
        self.assertEqual([todo["title"] for todo in result], [todo["title"] for todo in todos])
        self.assertEqual(todos, before)
        self.assertEqual(command.update["messages"][0].tool_call_id, "call-1")

    def test_existing_unique_ids_are_stable(self):
        todos = [{"id": "one", "title": "One"}, {"id": "two", "title": "Two"}]
        result = manage_todos.func(todos, SimpleNamespace(tool_call_id="call-2"))
        self.assertEqual(result.update["todos"], todos)


if __name__ == "__main__":
    unittest.main()
