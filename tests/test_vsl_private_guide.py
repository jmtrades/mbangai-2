"""New private drafts collect editing instructions above the buyer's page."""
from operator_ai import tenancy, vslfunnel as V
from tests.exec_fakes import tenant
from tests.test_vsl_funnel_complete import ANS_A, _mk
from tests.test_vslfunnel import _offline  # noqa: F401  fixed test origin, providers disabled


def test_recording_outline_and_proof_guidance_remain_inside_a_closed_editor_panel():
    with tenancy.use(tenant()):
        m = _mk(ANS_A)
        ctx = {"utm": {}}
        html = V.render_page(m, "watch", ctx)
        assert "_editor_notes" not in ctx
        assert 'class="vsl-guide"' in html and "PRIVATE PREVIEW" in html
        private, page = html.split("</aside>", 1)
        assert "<details><summary>Editing notes (2)</summary>" in private
        assert private.count("<li><b>") == 9
        assert "Video not recorded yet" in private and 'data-proof="empty"' in private
        assert "Video not recorded yet" not in page and "Client results are optional" not in page
        assert 'class="ph"' not in page and 'class="hero2"' in page
        assert V.render_page(m, "watch", ctx).count("<li><b>") == 9
        assert "No payment is taken on this page." in page
        assert "That’s the real price." not in page
        assert V.qa_score(m)["can_publish"]


def test_no_editor_tools_or_unconfirmed_stories_in_public_or_exported_pages():
    with tenancy.use(tenant()):
        m = _mk(ANS_A)
        m["copy"]["proof"] = [{"name": "DEMO Unconfirmed Person", "outcome": "Private outcome"}]
        for page in ("watch", "apply", "confirm"):
            private = V.render_page(m, page, {})
            if page in ("watch", "confirm"):
                assert "<summary>Review permissions" in private and 'data-proof="unverified"' in private
            else:
                assert "vsl-guide" not in private  # the application has no proof or recording slot
            assert "[Welcome video]" not in private
            assert "DEMO Unconfirmed Person" not in private
            for public in (V.render_page({**m, "published": {"url": "https://pub.example/"}}, page, {}),
                           V.render_page(m, page, {"download": True, "base": "https://pub.example"})):
                assert "DEMO Unconfirmed Person" not in public and "Private outcome" not in public
                assert "vsl-guide" not in public and "Review permissions" not in public
                assert "Recording guide" not in public and "none is generated for you" not in public
                assert 'data-proof="unverified"' not in public and "PRIVATE PREVIEW" not in public
        assert not V.qa_score(m)["can_publish"]


def test_saved_preview_retains_its_layout_without_a_new_build():
    with tenancy.use(tenant()):
        m = _mk(ANS_A)
        m.pop("preview_guide")
        m["copy"]["price_note"] = "The fee shown includes the first meeting."
        old = V.render_page(m, "watch", {})
        assert "vsl-guide" not in old
        assert '<details class="ph" data-video-state="not-recorded">' in old
        assert '<div class="ph" data-proof="empty">' in old
        assert "The fee shown includes the first meeting." in old
