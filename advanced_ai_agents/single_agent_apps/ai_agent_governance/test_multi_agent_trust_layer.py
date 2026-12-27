from datetime import datetime, timedelta

from multi_agent_trust_layer import DelegationScope, TrustLayer


def make_chain():
    trust_layer = TrustLayer()
    for agent_id in ("orchestrator-001", "researcher-002", "helper-004"):
        trust_layer.register_agent(agent_id, "sponsor@example.com", "Acme", ["any"], initial_trust=800)
    manager = trust_layer.delegation_manager
    parent = manager.create_delegation(
        "orchestrator-001",
        "researcher-002",
        DelegationScope(allowed_actions={"web_search", "summarize"}, max_sub_delegations=1),
        "Research AI safety papers",
    )
    child = manager.create_delegation(
        "researcher-002",
        "helper-004",
        DelegationScope(allowed_actions={"web_search"}, max_sub_delegations=1),
        "Search arxiv",
        parent_delegation_id=parent.delegation_id,
    )
    return trust_layer, parent, child


def test_sub_delegation_works_while_parent_is_valid():
    trust_layer, _, child = make_chain()

    assert trust_layer.authorize_action("helper-004", "web_search", child.delegation_id)[0]


def test_revoking_parent_revokes_sub_delegation():
    trust_layer, parent, child = make_chain()
    manager = trust_layer.delegation_manager

    manager.revoke_delegation(parent.delegation_id, "task cancelled")

    assert not manager.validate_action("helper-004", "web_search", child.delegation_id)
    assert not manager.validate_action("helper-004", "web_search")
    assert manager.get_active_delegations("helper-004") == []
    allowed, _ = trust_layer.authorize_action("helper-004", "web_search", child.delegation_id)
    assert not allowed


def test_expired_parent_expires_sub_delegation():
    trust_layer, parent, child = make_chain()
    manager = trust_layer.delegation_manager

    parent.expires_at = datetime.utcnow() - timedelta(seconds=1)

    assert not manager.validate_action("helper-004", "web_search", child.delegation_id)
    assert manager.get_active_delegations("helper-004") == []


def test_no_new_sub_delegation_under_revoked_chain():
    trust_layer, parent, child = make_chain()
    manager = trust_layer.delegation_manager
    trust_layer.register_agent("intern-005", "sponsor@example.com", "Acme", ["any"], initial_trust=800)

    manager.revoke_delegation(parent.delegation_id, "task cancelled")

    assert (
        manager.create_delegation(
            "helper-004",
            "intern-005",
            DelegationScope(allowed_actions={"web_search"}),
            "Search more",
            parent_delegation_id=child.delegation_id,
        )
        is None
    )
