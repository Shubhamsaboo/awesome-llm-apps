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

    def extract(self, source_doc):
        payload = {
            "entities": [
                {"name": "Alex", "type": "PERSON", "description": "An engineer"},
                {"name": "Example Co", "type": "ORGANIZATION", "description": "An employer"},
            ],
            "relationships": [{"source": "Alex", "target": "Example Co", "type": "WORKS_FOR", "description": "Employment"}],
        }
        with patch.object(app.ollama_client, "chat", return_value={"message": {"content": json.dumps(payload)}}):
            return app.extract_entities_with_llm("Alex works for Example Co.", source_doc)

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
