from operator_ai import intent_gate


def test_constraint_scope():
    assert not intent_gate.inline("Never send without approval.")
    assert not intent_gate.inline("Prepare the weekly lead report. Never send without approval.")
    assert intent_gate.inline("Don't build a site. Never send without approval.")
    assert intent_gate.inline("Don't send anything. Just show me an example.")
