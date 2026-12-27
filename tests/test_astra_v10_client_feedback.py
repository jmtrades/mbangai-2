from operator_ai import member_context


def test_selected_feedback_only():
    ctx = {
        "purpose": "client_copy",
        "client": {"name": "DEMO Blue", "id": 1},
        "feedback": [{"text": "Use shorter hooks"}],
        "goals": {"goal_90d": "£20k"},
        "past_outputs": [{"text": "DEMO Amber"}],
    }
    result = member_context.block(ctx)
    assert "Use shorter hooks" in result
    assert "£20k" not in result and "DEMO Amber" not in result
    assert "Use shorter hooks" not in member_context.block(dict(ctx, client=None))
