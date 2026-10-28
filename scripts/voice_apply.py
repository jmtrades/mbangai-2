"""Seed the programme voice (operator_ai/voice_style.py, docs/VOICE_PROFILE.md) into a tenant's editable personality settings.
The owner can change every field afterwards in Owner console > Personality. The previous value is saved to data/voice/ first.
Usage: PYTHONPATH=. .venv/bin/python scripts/voice_apply.py [--restore]"""
import json, sys, time, os
from operator_ai import db, console, voice_style, settings
db.init(); os.makedirs("data/voice", exist_ok=True)
bak = "data/voice/personality_before.json"
if "--restore" in sys.argv:
    print(json.dumps({k: v for k, v in console.set_personality(json.load(open(bak)), "voice_apply --restore").items() if k != "limits"})[:300]); sys.exit()
cur = {k: v for k, v in console.personality().items() if k in console.PERSONALITY_DEFAULTS}
if not os.path.exists(bak): json.dump(cur, open(bak, "w"), indent=1)
new = {**voice_style.defaults(), "no_answer_message": voice_style.NO_ANSWER}
p = console.set_personality(new, "voice_apply " + voice_style.PROFILE_VERSION)
print("applied", voice_style.PROFILE_VERSION, {k: (len(p[k]) if isinstance(p[k], (list, str)) else p[k]) for k in ("speaking_style", "instructions", "rules", "examples")}, "name:", p["assistant_name"])
