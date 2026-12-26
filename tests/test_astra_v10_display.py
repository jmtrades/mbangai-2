from operator_ai import source_net, pdfout, sites, deliverable_export


def test_charge_notice():
    assert "no credits used" in source_net.clean("Built-in template (no AI used, no credits)")
    assert "no credits" not in source_net.clean("Built-in reply (no AI used)")


def test_picture():
    assert "rocket" in pdfout.plain(deliverable_export._pdf_pictures("DEMO 🚀")).lower()
    assert not pdfout.plain("漢")


def test_faq():
    faq = sites.page_copy("webinar", {"faq": [{"q": "Is it free?"}]})["faq"]
    assert len(faq) == 2 and len({x["q"] for x in faq}) == 2
    assert all(x["a"] for x in faq)
    assert "free" not in str(faq) and "replay" not in str(faq)
