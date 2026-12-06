"""t972u scenario hunt: regression tests for the bugs the generated-scenario harnesses (qa/scenario_t972u/) found."""
from operator_ai import mbang, agent


def test_bare_everything_is_not_a_whole_cycle_build():
    # "approve everything" / "explain everything you can do" started four paid builds (icp, offer, outreach, ads)
    for t in ("approve everything", "explain everything you can do", "delete everything", "show me everything", "what's everything you've built",
              "Approve everything please", "list everything", "tell me everything about my plan"):
        assert mbang.route_rules(t)[1] != "everything", t
        calls = (agent.plan_rules(t, 0, False) or {}).get("calls") or []
        assert sum(1 for c in calls if c.get("tool") == "build") <= 1, (t, calls)


def test_build_everything_still_orders_the_whole_cycle():
    for t in ("build everything", "Build everything for my client Acme Dental", "set up my whole business from scratch", "do everything for my launch",
              "build me everything i need", "I need everything to launch my offer"):
        assert mbang.route_rules(t)[1] == "everything", t
