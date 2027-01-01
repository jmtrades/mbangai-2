"""Package 31: reports, KPIs and financial exports built from actual member/client measurements, with provenance on every number.

Rules (teaching basis S06/S22, 4edl3jjizz:158-225 and e97a6x1ust:248-300, explained in MBang's style, never as a named person):
  * Every number carries where it came from: source table + field + as_of. Nothing is a bare figure.
  * Missing data is "no record", never 0. A measured zero is a measurement (with provenance); an absent measurement is not performance.
  * Denominators are labelled: per lead, per booked call, per held call, per client. A rate with no or zero denominator is "no record".
  * Collected cash and contracted value are two different numbers and are never added or swapped; the model runs on collected cash.
  * Periods are the member's own: month-to-date resets on the first of the month at local midnight in the member's timezone, the
    rolling 90-day window is 90 local calendar days, "today" is the local day; all DST-safe (a 23 h / 25 h day stays one day).
  * KPIs weighted per channel / per person from MEASURED volume share (a closer with 10 % of the calls carries 10 % of the target);
    weighted targets are for tracking, not for individual bonuses (the lesson: incentivise on a quality metric separately).
  * EOD completeness: every expected person either has a record for the day or reads "no record"; nobody gets a silent zero.
  * Defaults/assumptions are listed as assumptions, never mixed with measurements.
  * Exports go through the gated Sheets op (exec_hub.propose("sheets", "report", ...): owner tap, labelled PRACTICE or LIVE) and are
    idempotent per (tenant, client, period): a second export after an ambiguous ("unknown") outcome is refused until reconciled.

Deterministic, offline, no AI: the only outside step is the gated export proposal, which the owner approves or not."""
from __future__ import annotations
import datetime as dt, json, re, time
from zoneinfo import ZoneInfo
from . import db
from .cohort_economics import UNKNOWN, _div

NO_RECORD = "no record"
UTC = dt.timezone.utc
DENOMINATORS = {"book_rate": "per lead", "show_rate": "per booked call", "close_rate": "per held call", "cash_per_client": "per client",
                "cash_per_held_call": "per held call", "cost_per_lead": "per lead", "cost_per_booked_call": "per booked call"}
FUNNEL = (("book_rate", "booked_calls", "leads"), ("show_rate", "held_calls", "booked_calls"), ("close_rate", "clients_closed", "held_calls"),
          ("cash_per_client", "collected_cash", "clients_closed"), ("cash_per_held_call", "collected_cash", "held_calls"),
          ("cost_per_lead", "ad_spend", "leads"), ("cost_per_booked_call", "ad_spend", "booked_calls"))
INCENTIVE_NOTE = "Weighted targets track who is on pace from the volume each person actually received; they are not individual bonus targets. Incentivise on a quality metric (e.g. average cash collected per close) separately."
REPORT_TAB = "Client report"
REPORT_HEADER = ["Period", "Client", "Metric", "Value", "Denominator", "Source", "As of", "Label"]

class ReportError(Exception):
    def __init__(self, code, message, fix=""): super().__init__(message); self.code, self.message, self.fix = code, message, fix

# ---------------------------------------------------------------- measurements and numbers
def _ts(v):
    """Epoch seconds from an ISO string (Z or offset; a naive string is read as UTC), a datetime or a number. None when unknown."""
    if v is None or v == "": return None
    if isinstance(v, (int, float)): return float(v)
    if isinstance(v, dt.datetime): return (v if v.tzinfo else v.replace(tzinfo=UTC)).timestamp()
    s = str(v).strip().replace("Z", "+00:00")
    try: d = dt.datetime.fromisoformat(s)
    except ValueError: return None
    return (d if d.tzinfo else d.replace(tzinfo=UTC)).timestamp()

def _iso(ts): return dt.datetime.fromtimestamp(float(ts), UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

def measure(name, value, table, field, as_of, **dims):
    """One measurement with its provenance. value None = no record (kept so the report can say so)."""
    if not table or not field: raise ReportError("provenance", f"measurement {name!r} needs a source table and field")
    ts = _ts(as_of)
    if ts is None: raise ReportError("provenance", f"measurement {name!r} needs an as_of timestamp")
    v = None if value is None or value == "" else float(value)
    if name == "calls_booked": name = "booked_calls"
    return {"name": name, "value": v, "source": {"table": table, "field": field, "as_of": _iso(ts)}, "ts": ts, **{k: v2 for k, v2 in dims.items() if v2 is not None}}

def from_client_row(row, as_of=None):
    """Measurements from a `clients` row (member-entered metrics). DEMO rows are labelled DEMO on every measurement."""
    row = dict(row or {}); as_of = as_of or time.time()
    try: met = json.loads(row.get("metrics") or "{}") if isinstance(row.get("metrics"), str) else dict(row.get("metrics") or {})
    except Exception: met = {}
    label = "DEMO" if row.get("demo") else "member-entered"
    out = [measure(k, v, "clients", f"metrics.{k}", as_of, label=label) for k, v in met.items() if isinstance(v, (int, float))]
    for k in ("price", "monthly_goal"):
        if isinstance(row.get(k), (int, float)): out.append(measure(k, row[k], "clients", k, as_of, label=label))
    return out

def number(value, provenance, denominator=None, label="measured"):
    """A reported figure. None -> 'no record' (never 0). provenance: {table, field, as_of} or a list of them."""
    if value is None or value == UNKNOWN:
        return {"value": None, "status": NO_RECORD, "denominator": denominator, "provenance": provenance, "label": label}
    from . import money as MN
    return {"value": MN.num(MN.qd(value, 4)), "status": "measured", "denominator": denominator, "provenance": provenance, "label": label}

def no_record(reason, denominator=None):
    return {"value": None, "status": NO_RECORD, "reason": reason, "denominator": denominator, "provenance": None, "label": "missing"}

def member_words(value):
    """Translate audit reasons and unknown metric labels, including in saved prose."""
    periods = {"today": "Today", "day": "Daily", "week_to_date": "Week-to-date",
               "month_to_date": "Month-to-date", "rolling_90d": "90-day"}
    value = re.sub(r"(?i)\b(?:numerator|denominator) (?:has no record|is zero(?: \([^)]+\): nothing to measure against)?)\.?",
                   "Not enough data recorded yet to calculate this rate.", value)
    return re.sub(r"(?i)\b(today|day|week_to_date|month_to_date|rolling_90d)\.([a-z]+(?:_[a-z]+)+|leads|cash)\b",
                  lambda m: periods[m[1].lower()] + " " + m[2].replace("_", " "), value)


def rate(num, den, denominator, *, audit=False):
    """A labelled ratio of two reported numbers. Missing or zero denominator -> no record (a 0/0 is not a 0 % performance)."""
    def missing(reason):
        return no_record(reason if audit else member_words(reason), denominator)
    if not num or num.get("value") is None: return missing("numerator has no record")
    if not den or den.get("value") is None: return missing("denominator has no record")
    r = _div(num["value"], den["value"])
    if r == UNKNOWN: return missing(f"denominator is zero ({denominator}): nothing to measure against")
    return number(r, [num.get("provenance"), den.get("provenance")], denominator, "measured")

def cash_position(collected, contracted):
    """Collected cash vs contracted value, kept apart. The model runs on collected cash; contracted value is what is owed, not cash."""
    out = {"collected_cash": collected if collected else no_record("no collected-cash measurement"),
           "contracted_value": contracted if contracted else no_record("no contracted-value measurement"),
           "basis": "collected cash (the real metric today); contracted value is reported, never used as cash"}
    c, k = (collected or {}).get("value"), (contracted or {}).get("value")
    if c is not None and k is not None:
        out["outstanding"] = number(max(k - c, 0.0), [collected["provenance"], contracted["provenance"]], None, "derived")
        ratio = _div(c, k)
        out["collection_ratio"] = number(ratio, [collected["provenance"], contracted["provenance"]], "collected per contracted unit", "derived") if ratio != UNKNOWN else no_record("contracted value is zero")
        if c > k: out["flag"] = "collected cash exceeds contracted value: check the two sources"
    else:
        out["outstanding"] = no_record("needs both collected cash and contracted value"); out["collection_ratio"] = no_record("needs both collected cash and contracted value")
    return out

# ---------------------------------------------------------------- periods (member timezone, DST-safe)
def zone(tz):
    try: return ZoneInfo(tz or "Europe/London")
    except Exception: raise ReportError("timezone", f"unknown timezone {tz!r}", "Use an IANA name such as Europe/London or America/New_York")

def _local_midnight(d: dt.date, z): return dt.datetime(d.year, d.month, d.day, tzinfo=z)

def _window(start_local, end_local, kind, z):
    s, e = start_local.astimezone(UTC), end_local.astimezone(UTC)
    return {"kind": kind, "tz": str(z), "start_local": start_local.isoformat(), "end_local": end_local.isoformat(), "start_utc": _iso(s.timestamp()),
            "end_utc": _iso(e.timestamp()), "start_ts": s.timestamp(), "end_ts": e.timestamp(), "hours": round((e - s).total_seconds() / 3600, 2)}

def day_window(day, tz):
    z = zone(tz); d = day if isinstance(day, dt.date) and not isinstance(day, dt.datetime) else dt.datetime.fromtimestamp(_ts(day), UTC).astimezone(z).date()
    return _window(_local_midnight(d, z), _local_midnight(d + dt.timedelta(days=1), z), "day", z)

def month_window(as_of, tz):
    """Month-to-date: local midnight on the 1st up to as_of (exclusive); resets on the 1st in the member's timezone."""
    z = zone(tz); t = dt.datetime.fromtimestamp(_ts(as_of), UTC).astimezone(z)
    return _window(_local_midnight(t.date().replace(day=1), z), t, "month_to_date", z)

def rolling_window(as_of, tz, days=90):
    """The last `days` local calendar days ending at as_of (exclusive): 90 days is 90 days whether or not the clocks changed."""
    z = zone(tz); t = dt.datetime.fromtimestamp(_ts(as_of), UTC).astimezone(z)
    return _window(_local_midnight(t.date() - dt.timedelta(days=days), z), t, f"rolling_{days}d", z)

def periods(as_of, tz):
    return {"today": day_window(as_of, tz), "month_to_date": month_window(as_of, tz), "rolling_90d": rolling_window(as_of, tz, 90)}

def in_window(records, w):
    return [r for r in records if r.get("ts") is not None and w["start_ts"] <= r["ts"] < w["end_ts"]]

def total(name, measurements, w, **dims):
    """Sum of the measurements of `name` in window w (filtered by dims such as person= or channel=). No measurement -> no record, not 0."""
    rows = [m for m in in_window(measurements, w) if m.get("name") == name and m.get("value") is not None and all(m.get(k) == v for k, v in dims.items())]
    if not rows:
        period = {"day": "today", "month_to_date": "for this month", "rolling_90d": "in the last 90 days"}.get(
            w["kind"], "for " + w["kind"].replace("_", " "))
        return no_record(f"No {name.replace('_', ' ')} recorded {period}")
    labels = {m.get("label") for m in rows if m.get("label")}
    from . import money as MN
    exact = sum((MN.D(m["value"]) for m in rows), MN.D(0))   # exact: 0.1 + 0.2 is 0.3, not 0.30000000000000004
    return number(exact, [m["source"] for m in rows], None, "DEMO" if "DEMO" in labels else "measured")

# ---------------------------------------------------------------- weighted KPIs and EOD completeness
def weights_from_volume(volumes):
    """Share of measured volume per person/channel. volumes: {name: reported number}. Missing volume -> no record for that name."""
    known = {k: v["value"] for k, v in volumes.items() if v and v.get("value") is not None}
    tot = sum(known.values())
    out = {}
    for k, v in volumes.items():
        if k not in known: out[k] = no_record("no volume record for this person/channel"); continue
        r = _div(known[k], tot)
        out[k] = no_record("total volume is zero") if r == UNKNOWN else number(r, v["provenance"], "share of measured volume", "derived")
    return out

def _md(v):
    from . import money as MN
    return MN.D(v)

def weighted_targets(total_target, shares, metric="collected_cash"):
    """Per person/channel target = total x measured share. total_target must be a number (the member's own target)."""
    if total_target is None: return {"metric": metric, "targets": {k: no_record("no total target") for k in shares}, "note": INCENTIVE_NOTE}
    t = {}
    for k, s in shares.items():
        t[k] = number(_md(total_target) * _md(s["value"]), s.get("provenance"), f"{metric} target weighted by share of volume", "derived") if s.get("value") is not None else no_record("no volume share: no weighted target")
    return {"metric": metric, "total_target": float(total_target), "targets": t, "note": INCENTIVE_NOTE}

def eod_completeness(expected, records, day, tz):
    """End-of-day completeness: each expected person either has a record in the local day or reads 'no record'."""
    w = day_window(day, tz); seen = {}
    for r in in_window(records, w):
        p = r.get("person")
        if p: seen.setdefault(p, []).append(r.get("source") or {"as_of": _iso(r["ts"])})
    people = {p: ({"status": "recorded", "records": len(seen[p]), "provenance": seen[p]} if p in seen else {"status": NO_RECORD, "records": None, "provenance": None}) for p in expected}
    n = len(expected); have = sum(1 for p in expected if p in seen)
    return {"day": w, "people": people, "recorded": have, "expected": n, "missing": [p for p in expected if p not in seen],
            "completeness": number(_div(have, n), None, "per expected person", "derived") if n else no_record("nobody expected"),
            "complete": have == n and n > 0, "rule": "a missing EOD record is 'no record', never a zero"}

# ---------------------------------------------------------------- the report
def build_report(client, measurements, as_of, tz, targets=None, assumptions=None, expected_people=None, by=None):
    """A report from measurements only. targets: {"collected_cash": n} (member targets). assumptions: [{field, value, why}] listed apart.
    by: 'person' or 'channel' to weight the collected-cash target by booked-call volume share."""
    as_ts = _ts(as_of)
    if as_ts is None: raise ReportError("as_of", "as_of is required")
    z = zone(tz); P = periods(as_ts, tz); ms = [m for m in measurements if m.get("ts") is not None]
    numbers = {}
    for kind, w in P.items():
        sec = {}
        for name in ("leads", "booked_calls", "held_calls", "clients_closed", "collected_cash", "contracted_value", "ad_spend"):
            sec[name] = total(name, ms, w)
        for rname, nname, dname in FUNNEL:
            sec[rname] = rate(sec[nname], sec[dname], DENOMINATORS[rname], audit=True)
        sec["cash"] = cash_position(sec["collected_cash"] if sec["collected_cash"]["value"] is not None else None,
                                    sec["contracted_value"] if sec["contracted_value"]["value"] is not None else None)
        numbers[kind] = sec
    out = {"client": client, "as_of": _iso(as_ts), "timezone": str(z), "basis": "measurements with provenance; 'no record' means no data, not zero",
           "periods": P, "numbers": numbers, "assumptions": [{**a, "label": "assumption"} for a in (assumptions or [])],
           "measurements": len(ms), "label": "DEMO" if any(m.get("label") == "DEMO" for m in ms) else "measured",
           "unknowns": sorted({f"{k}.{n}" for k, sec in numbers.items() for n, v in sec.items() if isinstance(v, dict) and v.get("status") == NO_RECORD})}
    if by in ("person", "channel"):
        w = P["rolling_90d"]; names = sorted({m.get(by) for m in in_window(ms, w) if m.get(by)})
        vol = {n: total("booked_calls", ms, w, **{by: n}) for n in names}
        shares = weights_from_volume(vol)
        out["weighted"] = {"by": by, "window": "rolling_90d", "shares": shares,
                           "targets": weighted_targets((targets or {}).get("collected_cash"), shares) if names else {"targets": {}, "note": INCENTIVE_NOTE}}
    if expected_people is not None:
        out["eod"] = eod_completeness(list(expected_people), ms, as_ts, tz)
    return out

def rows_for_export(report, period="month_to_date"):
    """Flat rows for the report tab: every value with its denominator, source and as_of; missing ones say 'no record'."""
    sec = report["numbers"][period]; w = report["periods"][period]; rows = []
    lab = f"{period} {w['start_local'][:10]}..{w['end_local'][:10]} ({w['tz']})"
    for k, v in sec.items():
        if k == "cash": continue
        src = v.get("provenance"); srcs = src if isinstance(src, list) else [src] if src else []
        flat = []
        for s in srcs:
            if isinstance(s, list): flat.extend(x for x in s if x)
            elif s: flat.append(s)
        rows.append([lab, report["client"], k, NO_RECORD if v.get("value") is None else v["value"], v.get("denominator") or "",
                     "; ".join(f"{s.get('table')}.{s.get('field')}" for s in flat) or "", "; ".join(sorted({s.get("as_of", "") for s in flat})) or "", v.get("label") or ""])
    for a in report.get("assumptions") or []:
        rows.append([lab, report["client"], f"assumption: {a.get('field')}", a.get("value"), "", a.get("why", ""), "", "assumption"])
    return rows

# ---------------------------------------------------------------- export (gated, idempotent per period)
def _init(): db.x("CREATE TABLE IF NOT EXISTS report_exports(tenant TEXT, client TEXT, period_key TEXT, action_id TEXT, created REAL, PRIMARY KEY(tenant, client, period_key))")

def tenant_key():
    try:
        from . import tenancy
        t = tenancy.current()
        return (t or {}).get("id") or "owner"
    except Exception:
        return "owner"

def period_key(report, period="month_to_date"):
    w = report["periods"][period]
    return f"{period}:{w['start_local'][:10]}:{w['end_local'][:10]}:{w['tz']}"

def export_status(client, pkey):
    _init(); from . import exec_hub as hub
    r = db.q("SELECT * FROM report_exports WHERE tenant=? AND client=? AND period_key=?", (tenant_key(), client, pkey), one=True)
    if not r: return None
    a = hub.public(r["action_id"])
    return {"action": a, "status": (a or {}).get("status") or "missing", "period_key": pkey, "created": r["created"]}

def sheet_rows(report, period, client_name):
    """Keep the source report machine-readable, format only the visible sheet."""
    labels = {"today": "Today", "month_to_date": "Month to date", "rolling_90d": "Last 90 days"}
    rows = rows_for_export(report, period)
    for row in rows:
        row[0] = row[0].replace(period, labels.get(period, period.replace("_", " ")), 1)
        row[1] = client_name
        row[2] = row[2].replace("_", " ").capitalize()
        if row[-1] != "assumption":
            row[5] = row[5].replace("_", " ").replace(".", " / ")
    return rows


def export(report, user, period="month_to_date", title=None, thread_id=None):
    """Propose the export through the gated Sheets op. One export per (tenant, client, period): a done export is not repeated, an
    'unknown' one (the request went out, no answer) is refused until reconciled, a pending one is returned as is; only a failed,
    rejected or expired export may be proposed again."""
    from . import exec_hub as hub
    _init(); pkey = period_key(report, period); client_id = report["client"]
    prev = export_status(client_id, pkey)
    if prev and prev["status"] in ("done",):
        return {"status": "already_exported", "refused": True, "period_key": pkey, "action": prev["action"],
                "reason": "this period was already exported; nothing was sent twice"}
    if prev and prev["status"] == "unknown":
        return {"status": "needs_reconcile", "refused": True, "period_key": pkey, "action": prev["action"],
                "reason": "the last export for this period may or may not have reached the sheet; reconcile it (read back) before exporting again",
                "fix": "Check the report sheet, then reconcile the held action; a new export is refused until then."}
    if prev and prev["status"] in ("awaiting", "running"):
        return {"status": prev["status"], "refused": False, "period_key": pkey, "action": prev["action"], "reason": "an export for this period is already waiting for the owner's tap"}
    client = client_id
    if client_id.startswith("cl_"):
        from . import client_memory
        client = (client_memory.get(user, client_id) or {}).get("name") or "Client"
    rows = sheet_rows(report, period, client)
    payload = {"tabs": {REPORT_TAB: [REPORT_HEADER] + rows}, "title": title or f"MBang AI report: {client}", "period_key": pkey, "client": client_id, "label": report.get("label")}
    a = hub.propose("sheets", "report", payload, user, thread_id)
    db.x("INSERT OR REPLACE INTO report_exports(tenant, client, period_key, action_id, created) VALUES(?,?,?,?,?)", (tenant_key(), client_id, pkey, a["id"], time.time()))
    db.audit((user or {}).get("username") or "owner", "report_export_proposed", f"report:{client_id}", f"{pkey} -> {a['id']} {a['status']}")
    return {"status": a["status"], "refused": a["status"] in ("failed",), "period_key": pkey, "action": a, "rows": len(rows)}
