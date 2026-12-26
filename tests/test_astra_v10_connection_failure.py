import unittest
from unittest.mock import Mock, patch
from operator_ai import connections, turn_honesty as th


class ConnectionFailure(unittest.TestCase):
    request = "Email demo@example.invalid about DEMO and launch my ads."

    def run_turn(self, state):
        turn = Mock()
        with patch.object(connections, "connection_state", side_effect=state) as check:
            handled = th.answer_actions(turn, {"username": "DEMO"}, self.request)
        return turn, handled, check.call_count

    def test_timeout(self):
        turn, handled, count = self.run_turn(TimeoutError("DEMO unavailable"))
        self.assertTrue(handled)
        reply = turn.say.call_args.args[0]
        self.assertNotIn("isn't connected", reply)
        self.assertIn("couldn't verify", reply)
        self.assertIn("Nothing was sent", reply)
        self.assertNotIn("DEMO unavailable", reply)
        self.assertEqual(count, 2)
        turn.emit.assert_not_called()

    def test_missing(self):
        turn, handled, _ = self.run_turn(lambda cid: "not_configured")
        self.assertTrue(handled)
        self.assertIn("isn't connected", turn.say.call_args.args[0])
        self.assertIn("Connect email", turn.emit.call_args.args[0]["items"])

    def test_connected(self):
        turn, handled, _ = self.run_turn(lambda cid: "connected")
        self.assertFalse(handled)
        turn.say.assert_not_called()

    def test_partial(self):
        def state(cid):
            if cid == "email_send":
                raise TimeoutError
            return "not_configured"
        turn, handled, _ = self.run_turn(state)
        self.assertTrue(handled)
        self.assertEqual(turn.emit.call_args.args[0]["items"], ["Connect Meta"])
