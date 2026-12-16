"""Offline clock regression. Run from repo root with python -m scripts.check_webinar_boundaries."""
from bisect import bisect_right
from operator_ai import webinarrun as W


def run(schedules=20000):
    count = 0
    phases = ("scheduled", "open", "live", "replay", "closed")
    for i in range(schedules):
        start = 1800000000 + 173 * i
        duration = 35 + i % 85
        door = start - (1 + i % 27) * 60
        pitch = start + (1 + i % (duration - 1)) * 60
        end = start + duration * 60 - (47 if i % 2 else 0)
        expiry = end + (1 + i % 72) * 3600
        ev = dict(starts=start, duration_min=duration, open_min=1+i%27, replay_hours=1+i%72,
                  offer_min=(pitch-start)//60, ends=end if i % 2 else None)
        if i % 3 == 0:
            expiry -= 1139
            ev["replay_closed"] = expiry
        forced = (None, -1, 5, 90)[i % 4]
        early = i % 7 == 0
        cuts = [start + 60 * (j * duration // 11) for j in range(11)]
        clock = (door, start, end, expiry)
        m = {"event": ev, "run": {"slide": forced, "offer_shown": early},
             "slides": [{"at": (t-start)//60} for t in cuts]}
        times = {t + shift for t in (*clock, pitch, *cuts) for shift in (-1, -0.001, 0, 0.001, 1)}
        k = 0
        while len(times) < 100:
            times.add(start - 120 + k * 29.75)
            k += 1
        for now in times:
            phase = phases[bisect_right(clock, now)]
            show = now >= end or (phase == "live" and (early or now >= pitch))
            slide = max(0, bisect_right(cuts, now) - 1)
            if forced is not None and phase == "live": slide = min(10, max(0, forced))
            actual = (W.phase(m, now), W.offer_on(m, now), W.slide_at(m, now))
            if actual != (phase, show, slide):
                raise AssertionError((i, now, actual, phase, show, slide))
            count += 1
    print(f"{count:,} clock scenarios passed across {schedules:,} schedules")


if __name__ == "__main__":
    run()
