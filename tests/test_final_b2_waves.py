"""FINAL B2: wave onboarding from a list of emails: a dry run prints who would be invited; nothing is sent, ever; approving a wave
only records the list (Junior sends the invites himself)."""
import importlib.util, pathlib, re
ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("waves", ROOT / "scripts" / "waves.py"); waves = importlib.util.module_from_spec(spec); spec.loader.exec_module(waves)

LIST = "\n".join([f"person{i}@example.com" for i in range(1, 260)] + ["bad-address", "Person3@Example.com", "", "# comment", "member@example.com"])

def test_dry_run_plans_wave_one_in_order():
    p = waves.plan_emails(waves.read_emails(LIST), 1, already=["member@example.com"])
    assert len(p["invite"]) == 50 and p["invite"][0] == "person1@example.com" and p["invite"][-1] == "person50@example.com"
    assert p["skipped"]["invalid"] == ["bad-address"] and p["skipped"]["duplicate"] == ["Person3@Example.com"]
    assert p["skipped"]["already a member"] == ["member@example.com"]

def test_wave_two_follows_wave_one_without_overlap():
    e = waves.read_emails(LIST)
    w1, w2 = waves.plan_emails(e, 1), waves.plan_emails(e, 2)
    assert not set(w1["invite"]) & set(w2["invite"]) and len(w2["invite"]) == 150 and w2["invite"][0] == "person51@example.com"

def test_cli_dry_run_writes_and_sends_nothing(tmp_path, capsys):
    f = tmp_path / "list.txt"; f.write_text(LIST)
    assert waves.main(["--emails", str(f), "--wave", "1"]) == 0
    out = capsys.readouterr().out
    assert "would invite 50 of 50" in out and "dry run: nothing written, nothing sent" in out
    assert not list(tmp_path.glob("wave_codes*"))

def test_approve_needs_junior_and_records_only(tmp_path, capsys):
    f = tmp_path / "list.txt"; f.write_text(LIST)
    try: waves.main(["--emails", str(f), "--wave", "1", "--approve"]); raised = False
    except SystemExit: raised = True
    assert raised
    waves.main(["--emails", str(f), "--wave", "1", "--approve", "--ok-from-junior", "--data-dir", str(tmp_path)])
    csvf = tmp_path / "wave_codes" / "wave1_invitees.csv"
    assert csvf.exists() and csvf.read_text().count("\n") == 51 and "Nothing was sent" in capsys.readouterr().out

def test_script_has_no_sending_code():
    src = (ROOT / "scripts" / "waves.py").read_text(encoding="utf-8")
    assert not re.search(r"smtplib|sendgrid|postmark|resend|email_send|notify\.|requests\.post|httpx\.post|send_mail", src)
