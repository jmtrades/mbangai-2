"""fix5q: owner and stated pain are read from the lead's own words."""
from operator_ai import agent_lead as L

def test_agency_owner_pain():
    a = L.parse_lead("A new lead messaged me: DEMO Tom: 'We're a 12-person agency, I'm working 60-hour weeks fixing client issues. What would working with you look like and what does it cost?'")["answers"]
    assert a["decision"] == "yes" and a["bottleneck"].startswith("working 60-hour weeks")

def test_restaurant_and_trades():
    a = L.parse_lead("DEMO Priya: 'I run a curry house, Deliveroo takes 30%. Could you build us our own ordering site?'")["answers"]
    assert a["decision"] == "yes" and "takes 30%" in a["bottleneck"]
    a = L.parse_lead("DEMO Gary: 'I'm a sparky, VAT registered, my receipts are in a shoebox. Can you sort my last quarter?'")["answers"]
    assert "shoebox" in a["bottleneck"]

def test_no_false_owner():
    assert L.parse_lead("DEMO Jo: 'Saw your ad, how much is it?'")["answers"]["decision"] == ""
