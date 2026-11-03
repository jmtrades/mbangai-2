"""Back-compat: the shared eval env lives in evals/env.py."""
from evals.env import *  # noqa
from evals.env import EGRESS, TENANT, require_staging, block_egress, patch_tenancy  # noqa
