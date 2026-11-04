"""methodgap-v1: export any playbook as a portable agent-skill file (SKILL.md with front matter), so a member can load the same
procedure into their own AI tools. Member exports use the plain-words worksheet (private method notes are never copied out);
owner exports include the cited steps. Prompt-library prompts export the same way."""
import re
from . import capmap, prompt_library

VERSION = "skill_export@1"

def _slug(t): return re.sub(r"[^a-z0-9]+", "-", (t or "skill").lower()).strip("-")[:60] or "skill"

def playbook_skill(pid, owner=False):
    """owner=True (workspace owner/coach, not a buyer tenant) gets the cited steps; everyone else gets the plain-words worksheet."""
    pb = capmap.get(pid)
    if not pb: raise KeyError(f"no playbook {pid}")
    nm = capmap.name_for(pb); client = capmap._client()
    desc = re.sub(r"\s+", " ", f"Use when you need: {pb.get('deliverable') or nm}. Produces a finished {pb.get('deliverable') or 'piece'} for the business.")[:300]
    body = [f"---", f"name: {_slug(nm)}", f"description: {desc}", f"version: 1", "---", "", f"# {nm}", "",
            "## When to use", f"- When the business needs {pb.get('deliverable') or nm.lower()}.", "", "## Inputs to collect first",
            "- Who the buyer is and what they want", "- The offer and its price", "- The current numbers for this step (if any)", "", "## Procedure"]
    if client or not owner: body.append(capmap._worksheet(pb))
    else: body += [f"{i}. {s[:400]}" for i, s in enumerate(pb.get("steps") or [], 1)] + ["", f"_Sources: {'; '.join(pb.get('cites') or [])[:400]}_"]
    body += ["", "## Output", f"- A finished {pb.get('deliverable') or 'deliverable'}, specific to the business, with a dated next step and the number to watch.",
             "", "## Rules", "- No invented results, testimonials or income claims.", "- Mark anything unknown as [placeholder] rather than guessing."]
    return {"filename": f"{_slug(nm)}/SKILL.md", "markdown": "\n".join(body) + "\n", "playbook": pid}

def prompt_skill(ref):
    p = prompt_library.get(ref)
    md = "\n".join(["---", f"name: {_slug(p['id'])}", f"description: {p['purpose']}", f"version: {p['version']}", "---", "", f"# {p['title']}", "",
                    "## Instructions", prompt_library.system_of(p), "", "## Request template", "Fill in each [slot] before running it.", "```", re.sub(r"\{(\w+)\}", r"[\1]", p["user_template"]), "```"]) + "\n"
    return {"filename": f"{_slug(p['id'])}/SKILL.md", "markdown": md, "prompt": f"{p['id']}@{p['version']}"}
