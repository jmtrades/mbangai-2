"""Audience preferences should not cross customers or change the user's own language."""
from operator_ai import audience_locale as locale, browse, db, funnel_language as labels, funnel_studio
from operator_ai import market_patterns, reply_lang, sites, translate


def test_country_language_priority_and_no_personal_terms():
    profile = {"audience_language":"de", "target_country":"Canada"}
    assert locale.resolve(profile, "A landing page in Spanish for Mexico") == ("es", "Mexico")
    assert locale.resolve(profile, "create a website for us") == ("de", "Canada")
    assert locale.resolve({"audience_language":"fr", "target_country":"Name & private email"}) == ("fr", "")
    assert locale.resolve({"audience_language":"ko"}, "in English")[0] == "en"
    assert locale.resolve({}, "en español para España") == ("es", "Spain")
    assert locale.resolve({}, "build a funnel in Japanese for Japan") == ("ja", "Japan")


def test_market_is_in_language_and_cache_key(monkeypatch):
    monkeypatch.setattr(browse, "enabled", lambda: True)
    calls = []
    def search(query, count):
        calls.append(query)
        return [{"url": "https://example.org/servicios"}]
    def read(url):
        return {"status":200, "final_url":url, "text":"Clínica dental. Reservar cita. Preguntas frecuentes. Cómo funciona. " * 4}
    with db.use(db.DB):
        profile = {"niche":"Clínica dental", "audience_language":"es", "business_name":"Do not send"}
        for region in ("Mexico", "Mexico", "Spain"):
            result = market_patterns.collect("customer-124", {**profile, "target_country":region}, "private details",
                                             search=search, read=read)
            assert result["sources"][0]["signals"] == ["booking","questions","process"]
            assert "Spanish" in market_patterns.direction(result)
        assert len(calls) == 2
        assert "Mexico" in calls[0] and "Spain" in calls[1]
        assert all("reservar" in x and "private" not in x and "Do not send" not in x for x in calls)


def test_translations_keep_html_forms_csp_and_amounts_intact(monkeypatch):
    monkeypatch.setattr(labels.llm, "budget_zero", lambda: True)
    for lang in locale.NATIVE:
        model = {"brand":"Test", "apply_head":"Programme A", "apply_sub":"€390", "questions":["Email address?"],
                 "how":["One"], "sub":"Ready","steps":["A","B"]}
        labels.prepare(model, "vsl", lang)
        h = sites.finish({"copy":model,"kind":"vsl","ai":True},
                         sites.render("vsl", "apply", model, lambda _: "/s/abc/submit"))
        assert f'lang="{lang}"' in h and ('dir="rtl"' in h) == (lang == "ar")
        assert labels.CORE[lang]["Full name"] in h and labels.CORE[lang]["Send my application"] in h
        assert 'action="/s/abc/submit"' in h and 'name="email"' in h and "€390" in h
        tool = labels.localize(funnel_studio.calculator("appointments") + "<script>"+funnel_studio.BEHAVIOUR+"</script>", model)
        assert funnel_studio.BEHAVIOUR in tool
        if lang != "en": assert 'data-month="' + labels.CORE[lang]["bookings per month"] + '"' in tool


def test_label_model_cannot_supply_markup_or_changed_facts(monkeypatch):
    monkeypatch.setattr(labels.llm, "budget_zero", lambda: False)
    monkeypatch.setattr(labels.llm, "available", lambda: True)
    monkeypatch.setattr(labels.llm, "chat", lambda *a,**k: ({"0":"Tu nombre","1":"<script>","2":"€999","3":"https://example.org"},None))
    model = {}
    labels.prepare(model, "vsl", "es")
    assert model["labels"] == {"Your name":"Tu nombre"}
    assert 'placeholder="Tu nombre"' in labels.localize('<input placeholder="Your name">', model)


def test_chat_language_preference_preserves_credit_amounts(monkeypatch):
    monkeypatch.setattr(translate, "translate_answer", lambda code,text: ("Tienes 12 créditos.",True))
    assert reply_lang.apply("You have 12 credits.", "Hello", "es")[2]
    assert not reply_lang.apply("You have 13 credits.", "Hello", "es")[2]
    assert not reply_lang.apply("You have 12 credits.", "Reply in English", "es")[2]
