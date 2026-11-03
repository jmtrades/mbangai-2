"""haynes-kb-v1 (t230u item 2): the paid ads library is combined with the programme, answered in the MBang AI voice: routed as an
enrichment layer after every programme passage, ranked below owner corpora, programme wins conflicts, quotes <= 15 words, never speaks
as or names its author, neutral ids/labels, and builders may ground on it (after programme passages)."""
from types import SimpleNamespace as NS
from operator_ai import kb_sources, index, layers, voice_style

def test_registered_neutral_and_below_owner():
    c = kb_sources.CORPORA["ads_library"]; lab = c["method_label"].lower()
    assert "haynes" not in lab and "jeremy" not in lab and "mbang" not in lab and "haynes" not in "ads_library"
    assert "ads_library" in kb_sources.TOPNAMES and kb_sources.LIBRARY == "ads_library"
    assert index.CORPUS_WEIGHT["ads_library"] < min(index.CORPUS_WEIGHT[k] for k in ("course", "sops", "kajabi", "owner_public", "owner_notes"))

def test_routes_coaching_questions_to_library():
    for q in ("How do I improve show rate on my call funnel?", "How should I close on a webinar?", "When do I scale my FB ads budget?",
              "What goes on the confirmation page after someone books?", "How do I handle the spouse objection?", "How should I structure a sales call?"):
        assert layers.route(q)[0] == "ads_library", q
    assert layers.route("What colour is the sky?") == []

def _r(cid, corpus, lic="public_unlicensed"):
    return {"score": 5.0, "chunk": NS(id=cid, doc_id=cid.split("#")[0], corpus=corpus, licence_status=lic, title=cid, text="x", kind="doc",
                                      quality="ok", path=f"/tmp/{cid}", line_start=1, line_end=2)}

def test_blend_programme_first_library_capped():
    res = [_r("l1#1", "ads_library"), _r("c1#1", "course", "owner"), _r("l2#1", "ads_library"), _r("l3#1", "ads_library"),
           _r("e1#1", "ref_sales_line"), _r("k1#1", "kajabi", "owner")]
    out, _ = layers.blend("how do I handle objections on a sales call", res, recall=lambda *a, **k: [])
    lay = [layers.layer_of(r["chunk"]) for r in out]
    assert lay[:2] == ["programme", "programme"] and set(lay[2:]) == {"enrichment"}
    assert [r["chunk"].corpus for r in out].count("ads_library") == 2 and len(out) <= 2 + layers.MAX_ENRICH_LIBRARY

def test_prompt_has_conflict_and_quote_rules():
    p = layers.PROMPT
    assert "follow the programme" in p and "more than 15 words" in p and "first person" in p

def test_cap_quotes_cuts_long_verbatim_runs_only():
    src = "you always confirm the booked call within five minutes by text then by email then by a quick voice note so they show up"
    ev = [{"layer": "enrichment", "quote": src}, {"quote": "programme text " * 20}]
    ans = "Do this: " + src + ". [S1]"
    out, n = layers.cap_quotes(ans, ev)
    assert n == 1 and "\u2026" in out and len(out.split()) < len(ans.split()) and out.endswith("[S1]")
    short = "Confirm the booked call within five minutes by text. [S1]"
    assert layers.cap_quotes(short, ev) == (short, 0)

def test_never_speaks_as_or_names_the_author():
    t = voice_style.no_source_persona("I'm Jeremy Haynes, and Jeremy's rule is simple: Haynes says confirm every call. Jeremy here.")
    low = t.lower(); assert "jeremy" not in low and "haynes" not in low and "i'm" not in low
    keep = "Confirm every call the same day. [S2]"; assert voice_style.no_source_persona(keep) == keep
