"""Test-only: stand in for an approved spend_guard ticket around a direct low-level ad write (the production path only gets
one from spend_guard.execute() after a person's approval)."""
import contextlib
from operator_ai import spend_guard as SG

@contextlib.contextmanager
def ticket(no_spend=False):
    tok = SG._TICKET.set({"system": "test", "ref": "test", "no_spend": no_spend})
    try: yield
    finally: SG._TICKET.reset(tok)
