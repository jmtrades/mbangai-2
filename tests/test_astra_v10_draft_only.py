from operator_ai import intent_gate as gate


def test_prepare_without_sending():
    for ask in ("Draft follow-ups for DEMO contacts who enquired but haven't booked. Don't send anything.",
                "Please draft an email to demo@example.invalid. Do not send."):
        assert gate.classify(ask) == "explicit_outbound_action"
    for ask in ("Don't send anything. Just show me an example.", "Draft an email but don't create anything or send.",
                "Draft an email. Don't send anything. Just tell me what to change."):
        assert gate.inline(ask)
