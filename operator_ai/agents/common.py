import datetime as dt
def next_slots(n=3, hours=(10, 14)):
    """Calendar PLACEHOLDER: proposes next business-day slots (UK time). No calendar is read or written in v0."""
    out, d = [], dt.datetime.now().replace(minute=0, second=0, microsecond=0)
    while len(out) < n:
        d += dt.timedelta(days=1)
        if d.weekday() >= 5: continue
        for h in hours:
            out.append(d.replace(hour=h).strftime("%a %d %b %H:%M UK"))
            if len(out) >= n: break
    return out
