"""What one turn or build puts in the context ends with it. A chat turn, a build or a job runs on a worker thread that is used again, so a
ContextVar set and never put back decided the next piece of work: a £95 client brief turned another chat's $1,500 into £1,500, and an
owner's build made the next what-if lose its revenue line (PR 61, section B)."""
from contextlib import contextmanager


@contextmanager
def scoped(*vars):
    """Each ContextVar has the value it had before the block once the block ends, however often the block set it."""
    toks = [(v, v.set(v.get())) for v in vars]
    try: yield
    finally:
        for v, tok in reversed(toks):
            try: v.reset(tok)
            except ValueError: pass   # the block ended in another context: there is nothing of ours to put back in this one
