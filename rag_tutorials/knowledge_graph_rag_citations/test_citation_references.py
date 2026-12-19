import sys
import unittest
from unittest.mock import MagicMock, patch

with patch.dict(sys.modules, {name: MagicMock() for name in ("streamlit", "ollama", "neo4j")}):
    import knowledge_graph_rag as app


class CitationTests(unittest.TestCase):
    def ask(self, answer):
        """Run the question tab with three retrieved sources and a fixed model reply."""
        graph = MagicMock()
        graph.semantic_search.return_value = [
            {"name": name, "description": name, "source": f"{name}.txt", "chunk": f"Text of {name}"}
            for name in ("first", "second", "third")
        ]
        graph.find_related_entities.return_value = []
        with (
            patch.object(app, "KnowledgeGraphManager", return_value=graph),
            patch.object(app.ollama_client, "chat", return_value={"message": {"content": answer}}),
            patch.object(app, "st") as ui,
        ):
            ui.tabs.return_value = [MagicMock() for _ in range(3)]
            ui.session_state.__contains__.return_value = True
            ui.session_state.graph_initialized = True
            ui.selectbox.side_effect = lambda label, options: options[0]
            ui.button.side_effect = lambda label: "Ask with Citations" in label
            app.main()
        ui.error.assert_not_called()
        ui.markdown.assert_any_call(answer)
        return ui

    def test_sparse_reference_keeps_its_source_number(self):
        ui = self.ask("Only the third source [3].")
        ui.expander.assert_called_once_with("[3] third.txt")
        ui.write.assert_any_call("**Source Text:** Text of third")
        ui.warning.assert_not_called()

    def test_repeated_references_keep_first_mention_order(self):
        ui = self.ask("Sources [3], [1] and [3].")
        self.assertEqual(
            [call.args[0] for call in ui.expander.call_args_list],
            ["[3] third.txt", "[1] first.txt"],
        )

    def test_unknown_references_are_reported_once_alongside_known_sources(self):
        ui = self.ask("Sources [99], [2], [0] and [99].")
        ui.warning.assert_called_once_with("Unknown source references: [99], [0]")
        ui.expander.assert_called_once_with("[2] second.txt")
        ui.write.assert_any_call("Resolved 1 of 3 distinct source references")

    def test_unknown_only_is_distinct_from_no_references(self):
        ui = self.ask("Unknown [4].")
        ui.warning.assert_called_once_with("Unknown source references: [4]")
        ui.expander.assert_not_called()
        ui = self.ask("No sources cited.")
        ui.warning.assert_not_called()
        ui.expander.assert_not_called()
        ui.info.assert_any_call("No source references in this answer.")

    def test_resolved_reference_does_not_claim_verification_or_confidence(self):
        ui = self.ask("A claim [1].")
        trace = " ".join(call.args[0] for call in ui.write.call_args_list)
        self.assertNotIn("Verified", trace)
        self.assertNotIn("Confidence", trace)
        self.assertNotIn("85%", trace)


if __name__ == "__main__":
    unittest.main()
