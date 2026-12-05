from dataclasses import replace
import unittest

from trust_gated_agents import AuditTrail


class AuditIntegrityTests(unittest.TestCase):
    def test_changing_field_boundaries_is_detected(self):
        audit = AuditTrail()
        entry = audit.record("researcher:regional", "search", "question", "answer", 75)
        audit._entries[0] = replace(entry, agent_id="researcher", action="regional:search")
        self.assertFalse(audit.verify_chain()[0])

    def test_valid_entries_with_unicode_and_delimiters_verify(self):
        audit = AuditTrail()
        audit.record("研究员:一", "search:news", "a:b", "c:d", 75)
        audit.record("analyst", "review", "input", "output", 60)
        self.assertEqual(audit.verify_chain(), (True, None))

    def test_editing_a_value_is_detected(self):
        audit = AuditTrail()
        entry = audit.record("researcher", "search", "question", "answer", 75)
        audit._entries[0] = replace(entry, trust_score=100)
        self.assertFalse(audit.verify_chain()[0])


if __name__ == "__main__":
    unittest.main()
