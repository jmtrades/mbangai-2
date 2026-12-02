# Work-in-progress tests (not collected)

Files here are specs for features that are not built yet. They are named without the `test_` prefix so neither CI
(`tests/test_*.py`) nor a bare `pytest` run collects them. Move a file back to `tests/test_<name>.py` in the same commit
that makes it pass.

- `AP08_meta_reader_wip.py`: scorecard row AP-08 (Meta Marketing API reader: ad set `learning_stage_info` and
  `lifetime_budget`, ad `ad_review_feedback` as a platform warning, account `spend_cap` in major units and `disable_reason`,
  `MetaGraphAdapter.duplicate()` posting `{adset}/copies` PAUSED and reading the copy back). Found untracked with 4 failing
  tests on 2 Dec 2026 (master launch prompt B-03); parked here. AP-08 stays NOT DONE until it is built.
