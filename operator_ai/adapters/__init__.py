"""Builder / CRM adapters. Mocks are the default; live connectors stay approval-gated."""
from . import crm, ghl, ads, clickfunnels, hubspot, activecampaign   # noqa: F401  ads is re-exported: callers use `from .adapters import ads`

MOCKS = {
    "crm": crm.MockCRM,
    "ghl": ghl.MockGHL,
    "clickfunnels": clickfunnels.MockClickFunnels,
    "hubspot": hubspot.MockHubSpot,
    "activecampaign": activecampaign.MockActiveCampaign,
}

def mock(name: str):
    cls = MOCKS[name]
    return cls()

def capabilities(name: str) -> dict:
    """What an adapter really is (DEMO/mock vs live). Mocks declare mock=True, migration_proof=False; a class without a
    CAPABILITIES map is reported as DEMO so nothing can pass itself off as a live connection by omission."""
    cls = MOCKS[name]
    caps = getattr(cls, "capabilities", None) or {"mode": "DEMO", "mock": True, "live": False, "migration_proof": False,
                                                   "label": f"{name}: mock adapter (no capability map declared)"}
    return dict(caps)
