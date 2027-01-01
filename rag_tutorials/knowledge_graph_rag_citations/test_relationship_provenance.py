import json
import sys
import unittest
from types import ModuleType
from unittest.mock import MagicMock, patch


# Import the real app while replacing only external service/UI dependencies.
ollama = ModuleType("ollama")
ollama.Client = MagicMock
neo4j = ModuleType("neo4j")
neo4j.GraphDatabase = MagicMock()
with patch.dict(sys.modules, {"streamlit": MagicMock(), "ollama": ollama, "neo4j": neo4j}):
    import knowledge_graph_rag as app


class RelationshipProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.manager = app.KnowledgeGraphManager("bolt://unused", "user", "password")
        self.session = self.manager.driver.session.return_value.__enter__.return_value
        self.session.reset_mock()

    def extract(self, source_doc, text="Alex works for Example Co."):
        payload = {
            "entities": [
                {"name": "Alex", "type": "PERSON", "description": "An engineer"},
                {"name": "Example Co", "type": "ORGANIZATION", "description": "An employer"},
            ],
            "relationships": [{"source": "Alex", "target": "Example Co", "type": "WORKS_FOR", "description": "Employment"}],
        }
        with patch.object(app.ollama_client, "chat", return_value={"message": {"content": json.dumps(payload)}}):
            return app.extract_entities_with_llm(text, source_doc)

    def test_each_entity_cites_its_own_passage(self):
        text = "Alex joined the team. " + "Project background. " * 20 + "Our employer is EXAMPLE CO."
        entities, _ = self.extract("report.txt", text)
        self.assertEqual(entities[0].source_chunk, text[:200] + "...")
        self.assertEqual(entities[1].source_chunk, "..." + text[-200:])

    def test_a_partial_name_does_not_hide_a_later_mention(self):
        text = "Alexandra wrote the report. " + "Details. " * 30 + "Alex works for Example Co." + " Notes." * 50
        entities, _ = self.extract("report.txt", text)
        excerpt = entities[0].source_chunk
        self.assertIn("Alex works for Example Co.", excerpt)
        self.assertNotIn("Alexandra", excerpt)
        self.assertTrue(excerpt.startswith("...") and excerpt.endswith("..."))
        self.assertEqual(len(excerpt[3:-3]), 200)
        self.assertIn(excerpt[3:-3], text)

    def test_unmatched_name_keeps_the_document_preview(self):
        text = "The company published its annual report. " * 10
        entities, _ = self.extract("report.txt", text)
        self.assertEqual(entities[1].source_chunk, text[:200] + "...")

    def test_short_source_is_not_marked_as_truncated(self):
        text = "Alex works for Example Co."
        entities, _ = self.extract("report.txt", text)
        self.assertEqual([entity.source_chunk for entity in entities], [text, text])

    def test_same_named_entities_in_different_documents_use_distinct_endpoints(self):
        endpoints = []
        for source in ["first.txt", "second.txt"]:
            entities, relationships = self.extract(source)
            for entity in entities:
                self.manager.add_entity(entity)
            self.manager.add_relationship(relationships[0])
            query, = self.session.run.call_args.args
            parameters = self.session.run.call_args.kwargs
            self.assertIn("(a:Entity {id: $source_id})", query)
            self.assertIn("(b:Entity {id: $target_id})", query)
            self.assertEqual(parameters["source_id"], entities[0].id)
            self.assertEqual(parameters["target_id"], entities[1].id)
            self.assertEqual(parameters["source_doc"], source)
            endpoints.append((parameters["source_id"], parameters["target_id"]))
        self.assertTrue(set(endpoints[0]).isdisjoint(endpoints[1]))

    def test_expansion_starts_from_the_retrieved_entity_in_each_document(self):
        seeds = [
            {"name": "Alex", "source": doc, "description": "An engineer", "chunk": "Alex works here."}
            for doc in ("first.txt", "second.txt")
        ]
        reply = {"message": {"content": "Alex is an engineer [1]."}}
        with patch.object(self.session, "run", side_effect=[seeds, [], []]) as run:
            with patch.object(app.ollama_client, "chat", return_value=reply):
                app.generate_answer_with_citations("Who is the engineer?", self.manager)

        _, first, second = run.call_args_list
        for call, seed in zip((first, second), seeds):
            self.assertIn("(start:Entity {id: $id})", call.args[0])
            self.assertEqual(call.kwargs["id"], app._entity_id("Alex", seed["source"]))

    def test_repeated_document_ingestion_keeps_existing_node_ids(self):
        first, _ = self.extract("first.txt")
        second, _ = self.extract("first.txt")
        self.assertEqual([entity.id for entity in first], [entity.id for entity in second])
        # Preserve the existing on-disk ID scheme, so this change needs no node migration.
        import hashlib
        self.assertEqual(first[0].id, hashlib.md5(b"Alex_first.txt").hexdigest()[:12])

    def test_relationship_direction_is_preserved(self):
        entities, relationships = self.extract("first.txt")
        relation = relationships[0]
        relation.source, relation.target = relation.target, relation.source
        self.manager.add_relationship(relation)
        parameters = self.session.run.call_args.kwargs
        self.assertEqual(parameters["source_id"], entities[1].id)
        self.assertEqual(parameters["target_id"], entities[0].id)


if __name__ == "__main__":
    unittest.main()
