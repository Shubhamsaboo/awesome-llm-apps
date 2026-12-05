import unittest

from multi_agent_trust_layer import DelegationScope, TrustLayer


class DelegationOwnershipTests(unittest.TestCase):
    def setUp(self):
        layer = TrustLayer()
        for agent_id in ("coordinator", "researcher", "unrelated", "helper"):
            layer.register_agent(agent_id, "owner@example.com", "Example", ["worker"], initial_trust=800)
        self.manager = layer.delegation_manager
        self.parent = self.manager.create_delegation(
            "coordinator", "researcher",
            DelegationScope(allowed_actions={"search"}, max_sub_delegations=1),
            "Research a topic",
        )

    def test_another_agent_cannot_redelegate_someone_elses_authority(self):
        result = self.manager.create_delegation(
            "unrelated", "helper", DelegationScope(allowed_actions={"search"}),
            "Borrow another agent's authority", parent_delegation_id=self.parent.delegation_id,
        )
        self.assertIsNone(result)
        self.assertFalse(self.manager.validate_action("helper", "search"))
        self.assertEqual(len(self.manager.delegations), 1)

    def test_holder_can_redelegate_only_the_inherited_scope(self):
        result = self.manager.create_delegation(
            "researcher", "helper", DelegationScope(allowed_actions={"search", "write"}),
            "Search for sources", parent_delegation_id=self.parent.delegation_id,
        )
        self.assertIsNotNone(result)
        self.assertTrue(self.manager.validate_action("helper", "search", result.delegation_id))
        self.assertFalse(self.manager.validate_action("helper", "write", result.delegation_id))


if __name__ == "__main__":
    unittest.main()
