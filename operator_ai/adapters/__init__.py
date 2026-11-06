"""Builder / CRM adapters. Mocks are the default; live connectors stay approval-gated."""
from . import crm, ghl, ads, clickfunnels, hubspot, activecampaign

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
