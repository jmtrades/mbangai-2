"""DEMO photo uploads through the real chat worker, with isolated model and web boundaries."""

import json

import pytest
from operator_ai import browser_service as web, llm, member_method
from tests.test_chat_media_edits import A, chat, photo, post  # noqa: F401

QUESTION = "For a dfy ai agency biz op like Jordan Lee and Cameron England is this a good satic add or nah"
LABELS = [
    "TEXT ON IMAGE\nAutomate lead follow-up\nWHAT IT SHOWS\nSmall grey price by a phone.\nCLAIMS/CTA\nNo before and after.",
    "TEXT ON IMAGE\nTry the workflow\nWHAT IT SHOWS\nA yellow button above a workflow diagram.",
]


@pytest.fixture
def demo(chat, monkeypatch):
    queries, calls, files = [], [], []
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "real_available", lambda: True)
    labels = iter(LABELS)
    monkeypatch.setattr(llm, "vision", lambda *a, **k: next(labels))
    monkeypatch.setattr(member_method, "writer_notes", lambda *a, **k: ())
    monkeypatch.setattr(web, "search", lambda q, *a, **k: queries.append(q) or [])

    def writer(notes, system, data, **kw):
        calls.append(data)
        if not isinstance(data, dict) or "stills" not in data:
            return "VSL script. Rewrite the first 10 seconds.", {}
        values = []
        for f in data["stills"]:
            detail = (
                "Try the workflow"
                if "yellow" in f["reading"]
                else "Automate lead follow-up"
            )
            values.append(
                dict(
                    image=f["image"],
                    detail=detail,
                    verdict="Revise the headline to name the buyer.",
                    change="Put the benefit beside the button.",
                )
            )
        return {"reviews": values}, {}

    monkeypatch.setattr(member_method, "writer_chat", writer)
    for i in range(2):
        r = chat.post(
            A + "/uploads?review=true&name=DEMO.png", content=photo((i, 90, 140))
        )
        assert r.status_code == 200
        files.append(r.json()["id"])
    return files, calls, queries


def test_reported_typo_two_stills_no_invented_comparison(chat, demo):
    files, calls, queries = demo
    _, msg = post(chat, QUESTION, files)
    assert len(calls) == 1 and "stills" in calls[0]
    assert (
        len(queries) == 2
        and "Jordan Lee" in queries[0]
        and "Cameron England" in queries[1]
    )
    assert all("Automate" not in query and "workflow" not in query for query in queries)
    assert "Jordan Lee" not in str(calls) and "Cameron England" not in str(calls)
    assert all(
        s in msg["text"]
        for s in ("Automate lead follow-up", "Try the workflow", "couldn’t verify")
    )
    assert msg["meta"]["status"] == "done"
    for s in (
        "review_work",
        "review_call",
        "VSL",
        "before and after",
        "10 seconds",
        "/100",
    ):
        assert s.lower() not in json.dumps(msg).lower()


@pytest.mark.parametrize(
    "q",
    [
        QUESTION,
        "review this.",
        "Good static ad or nah?",
        "Is this a good ad?",
        "Rate my graphic",
        "Compare these ads",
        "Which image would you run as an ad?",
        "What do you think of this poster?",
        "is this satic add ok or nah",
        "Feedback on these creatives?",
        "are these good?",
        "would you use this ad?",
        "Is this still good for my funnel?",
        "Audit this advert",
    ],
)
def test_read_only_intent(q):
    from operator_ai import static_review as sr

    assert sr.intent(q)


@pytest.mark.parametrize(
    "q",
    [
        "Make an ad from this good photo",
        "Use the review on my landing page",
        "Review this funnel",
        "Write some copy",
        "Review the sales call",
        "Add this to my slides",
        "What colour is the second photo?",
        "Review then create a new ad",
        "Put the good photo into the webinar",
        "Can you add this good photo to my ad?",
        "Edit my ad then tell me if it looks good",
    ],
)
def test_other_tasks_are_left_alone(q):
    from operator_ai import static_review as sr

    assert not sr.intent(q)


@pytest.mark.parametrize(
    "q",
    [
        "Compare my client's ad to Jordan Lee",
        "Review my ad, like Jordan Lee. No research",
        "Is this ad like Jordan Lee? Don't search the internet",
        "My contact Jordan Lee likes this ad",
        "Is this good?",
        "Compare this ad vs Jordan Lee. This is confidential.",
        "Compare this ad to the one we made",
    ],
)
def test_private_or_implicit_names_are_not_searched(q):
    from operator_ai import static_review as sr

    assert sr.targets(q) == []


def test_real_page_required_and_one_identity_cannot_cover_another(
    chat, demo, monkeypatch
):
    files, _, _ = demo

    def find(q, *a, **kw):
        return [dict(title="Jordan Lee", url="https://example.org/demo")]

    monkeypatch.setattr(web, "search", find)

    def fetch(u, **kw):
        return dict(
            status=200,
            final_url=u,
            title="Jordan Lee",
            text="Jordan Lee agency. Ad copy: Download the demo",
        )

    monkeypatch.setattr(web, "fetch", fetch)

    def writer(notes, system, data, **kw):
        assert data["public_examples"] == [
            {"reference": 1, "copy": "Download the demo"}
        ]
        return {
            "reviews": [
                dict(
                    image=1,
                    detail="Automate lead follow-up",
                    verdict="Revise the offer.",
                    change="Name the buyer.",
                )
            ],
            "comparisons": [
                dict(
                    image=1,
                    reference=1,
                    phrase="Download the demo",
                    contrast="The reference asks for a download. Your headline leads with automation.",
                )
            ],
        }, {}

    monkeypatch.setattr(member_method, "writer_chat", writer)
    _, msg = post(chat, QUESTION, files[:1])
    assert (
        "https://example.org/demo" in msg["text"]
        and "Cameron England" in msg["text"]
        and "download" in msg["text"]
    )


@pytest.mark.parametrize(
    "page",
    [
        dict(title="Jordan Lees", text="Jordan Lees agency ad copy: Health plans"),
        dict(title="Jordan Lee", text="Jordan Lee golf shop ad text: Handmade grips"),
        dict(title="Jordan Lee", text="Jordan Lee agency, home page only"),
        dict(
            title="Jordan Lee",
            text="Jordan Lee agency ad headline: Good reason",
            wall="signin",
        ),
        dict(
            title="Jordan Lee",
            text="Jordan Lee agency ad text: Try the product",
            final_url="https://example.org/?secret=hidden",
        ),
    ],
)
def test_false_positives_rejected(page, monkeypatch):
    import re
    from operator_ai import static_review as sr

    monkeypatch.setattr(
        web,
        "search",
        lambda *a, **k: [dict(url="https://example.org/", title="Jordan Lee")],
    )
    monkeypatch.setattr(web, "fetch", lambda *a, **k: dict(page, status=200))
    assert sr._source("Jordan Lee", re.compile("agency")) is None


@pytest.mark.parametrize(
    "lie",
    [
        "Put your promise in the first 10 seconds.",
        "Your VSL script fails compliance.",
        "Fix the opening scene",
        "The ad will convert",
        "At the close, ask for a sale.",
        "Participants reported...",
        "Remove the before and after",
        "I researched their ads.",
        "Replace generic images with real proof",
        "Scored 62/100",
        "Look at https://example.org/example",
        "This generated 400 leads",
    ],
)
def test_no_misleading_advice(lie):
    from operator_ai import static_review as sr

    assert sr._compose(
        dict(reviews=[dict(image=1, detail="phone", verdict="Revise.", change=lie)]),
        {1: LABELS[0]},
        [],
    ) == ({}, {})


def test_select_current_image_across_turns(chat, demo):
    files, calls, queries = demo
    tid, _ = post(chat, "Review these ads", files)
    _, msg = post(chat, "Is the second image good?", [], tid)
    assert not queries
    assert len(calls) == 2 and len(calls[-1]["stills"]) == 1
    assert "Try the workflow" in msg["text"] and "Automate lead" not in msg["text"]


def test_no_mixing_image_readings_or_unverified_comparisons():
    from operator_ai import static_review as sr

    response = dict(
        reviews=[
            dict(
                image=1,
                detail="Try the workflow",
                verdict="Run.",
                change="Change title.",
            )
        ],
        comparisons=[
            dict(image=1, reference=1, phrase="No match", contrast="Different")
        ],
    )
    assert sr._compose(response, {1: LABELS[0], 2: LABELS[1]}, []) == ({}, {})


def test_one_failed_image_and_unavailable_web(chat, demo, monkeypatch):
    from operator_ai import static_review as sr

    files, calls, _ = demo

    def fail(*a, **k):
        raise web.BrowseError("private failure information")

    monkeypatch.setattr(web, "search", fail)
    old = sr._reading
    monkeypatch.setattr(
        sr, "_reading", lambda who, row: "" if row["id"] == files[0] else old(who, row)
    )
    _, msg = post(chat, QUESTION, files)
    assert (
        len(calls) == 1
        and len(calls[0]["stills"]) == 1
        and not calls[0]["public_examples"]
    )
    assert "couldn’t read" in msg["text"] and "Try the workflow" in msg["text"]
    assert "private failure" not in str(msg) and "couldn’t verify" in msg["text"]


def test_original_only_photo_is_reopened_for_explicit_review(chat, demo, monkeypatch):
    _, calls, queries = demo
    seen = []

    def vision(system, question, images, **kw):
        seen.append(images[0][0])
        return LABELS[0]

    monkeypatch.setattr(llm, "vision", vision)
    actual = photo((212, 139, 10))
    item = chat.post(A + "/uploads?original=true&name=demo.png", content=actual).json()[
        "id"
    ]
    assert not seen
    _, msg = post(chat, "Is this a good static ad?", [item])
    assert seen == [actual] and len(calls) == 1 and not queries
    assert "Automate lead follow-up" in msg["text"]


def test_failed_writer_no_guess_or_rubric(chat, demo, monkeypatch):
    files, _, _ = demo
    monkeypatch.setattr(
        member_method,
        "writer_chat",
        lambda *a, **k: (
            {
                "reviews": [
                    dict(
                        image=1,
                        detail="phone",
                        verdict="Revise.",
                        change="Put the promise in the first 10 seconds of your VSL.",
                    )
                ]
            },
            {},
        ),
    )
    _, msg = post(chat, "Is this ad any good?", files[:1])
    assert (
        "couldn’t verify" in msg["text"]
        and "VSL" not in str(msg)
        and "/100" not in str(msg)
    )


def test_no_named_claim_without_a_matching_page():
    from operator_ai import static_review as sr

    data = dict(
        reviews=[
            dict(
                image=1,
                detail="phone",
                verdict="Jordan Lee runs this style.",
                change="Change the title.",
            )
        ]
    )
    assert sr._compose(data, {1: LABELS[0]}, [], ["Jordan Lee"]) == ({}, {})


def test_no_unowned_file_reads(monkeypatch):
    from operator_ai import static_review as sr

    monkeypatch.setattr(sr.uploads, "load", lambda *a: pytest.fail("cross-owner read"))
    assert not sr._reading("A", dict(owner="B", id="a"))


def test_contact_details_and_names_not_dispatched():
    from operator_ai import static_review as sr

    assert sr.targets("I like Jordan Lee. Is this ad good?") == []
    assert sr.targets("Is this ad good? It looks like Jordan Lee.") == []


def test_mobile_question_variants_and_action_boundaries():
    from operator_ai import static_review as sr
    from itertools import product

    variants = (
        "Does this {} work?",
        "Is this {} clear?",
        "Is this a good {} or nah?",
        "Would you run this {}?",
        "Which {} would you launch?",
        "Can you give me feedback on this {}?",
        "Compare this {} to Nova Lake and Luna Park",
        "How do you rate this {}?",
        "Thoughts on this {}?",
        "Is this {} too busy?",
        "Is this {} worth testing?",
        "How can I improve this {}?",
        "Do you like this {}?",
        "Should I run this {}?",
        "How does this {} stack up against Nova Lake and Luna Park?",
        "What do you think of my {}?",
        "Does this {} make sense?",
        "Is this {} strong enough?",
        "Roast this {}",
        "Would this {} perform?",
        "Does this {} look professional?",
        "Which {} is more convincing?",
    )
    subjects = (
        "static ad",
        "ad",
        "photo ad",
        "satic add",
        "static add",
        "creative",
        "poster",
        "ad creative",
    )
    starts = (
        "",
        "Hey, ",
        "In your view, ",
        "Please, ",
        "For a DFY AI agency, ",
        "For our coffee shop, ",
    )
    for start, variant, subject in product(starts, variants, subjects):
        q = start + variant.format(subject)
        assert sr.intent(q), q
    for subject in subjects:
        for request in (
            "Can you use this {} for my funnel?",
            "What colour is the {}?",
            "Do not review this {}.",
            "Can you edit this {}?",
            "How can I use this {}?",
            "Put the {} in my slides",
        ):
            q = request.format(subject)
            assert not sr.intent(q), q
