"""t211(e): Setup screen controls carry accessible names; Field links label + hint to its control."""
from pathlib import Path
W = Path(__file__).resolve().parents[1] / "web" / "src"

def test_setup_controls_labelled():
    s = (W / "views" / "Setup.tsx").read_text()
    for needle in ['aria-label="Setup steps"', "Step {i + 1} of {d.steps.length}", 'aria-current={x.key === cur ? "step"', 'className="sr-only">Not done yet', 'aria-label="Your business details"', 'aria-label="Assistant voice settings"',
                   'aria-label="Reset assistant voice to defaults"', "aria-controls={`integ-${x.id}`}", "aria-label={`Save ${x.label} key`}",
                   'aria-label="Integrations"', "aria-label={`Finish setup", 'role="note"', 'role="status"']:
        assert needle in s, needle
    import re
    for m in re.finditer(r"<Button\b(?:=>|[^>])*>", s):
        assert "aria-label" in m.group(0) or 'type="submit"' in m.group(0), m.group(0)[:120]

def test_field_links_label_and_hint():
    f = (W / "components" / "form.tsx").read_text()
    assert "htmlFor={cid}" in f and '"aria-describedby": hid' in f and '"aria-label": ctlEl.props["aria-label"] ?? label' in f
