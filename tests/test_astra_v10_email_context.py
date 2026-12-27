from operator_ai.areas import email_send


def test_email_memory():
    facts = {"niche": "DEMO retail", "price": "£48", "goal_90d": "£10000", "other_client": "DEMO Other"}
    assert email_send._email_memory_lines(facts) == {"audience": "DEMO retail", "price": "£48"}
