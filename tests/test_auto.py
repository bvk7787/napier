"""Tests for the parts of the auto refresh that need no network, models or git."""
import pytest
import yaml

from napier import auto
from napier import facts as factsmod


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("NAPIER_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("NAPIER_FACTS", str(tmp_path / "facts"))
    return tmp_path


def test_set_fact_fields_touches_one_block(home):
    f = factsmod.facts_file("x")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("# hand header\n- id: x-one\n  claim: a\n  status: manual\n  q: old q\n  anchors: [\"aa\"]\n"
                 "# section two\n- id: x-two\n  claim: b\n  status: manual\n  q: other\n  anchors: [\"bb\"]\n")
    auto.set_fact_fields("x-one", q="new q")
    text = f.read_text()
    assert text.startswith("# hand header\n") and "# section two\n- id: x-two" in text
    rows = {r["id"]: r for r in yaml.safe_load(text)}
    assert rows["x-one"]["q"] == "new q" and rows["x-two"]["q"] == "other"


@pytest.mark.parametrize("label, head, want", [
    ("1.3.1 (2026-11-02)", "## 1.3.1 (2026-11-02) Improvements", "1.3.1 (2026-11-02)"),
    ("firmware 132 (2026.10.30)", "Version 0.41 / Firmware 132\nOctober 30, 2026", "firmware 132 (2026.10.30)"),
    ("Version 6.6.5 (2026-12-13)", "2026-12-13 - Version 6.6.5\n- Fix", "Version 6.6.5 (2026-12-13)"),
    ("Rev C (2026-01-10)", "Rev C, 10 Jan 2026", "Rev C (2026-01-10)"),
    ("Version 4.3.5 (2026.11.02)", "APPENDIX D: FIRMWARE VERSION 4.3.5", "Version 4.3.5"),    # an invented date
    ("1.76 (2026-04-01)", "1.76 (2026-06-18) Fixes. 1.75 (2026-04-01)", "1.76"),              # another entry's
    ("1.75 (2026-06-18)", "1.76 (2026-06-18) Fixes. 1.75 (2026-04-01)", "1.75"),
    ("v1.3.0 (2026.12.07)", "v1.3.0 · 12/7/26 Presets", "v1.3.0"),                            # December or July?
    ("1.2 (2026-13-45)", "1.2 (2026-13-45)", "1.2"),
    ("1.2 (Nov 2, 2026)", "v1.2 1.2", None),
    ("1.2 (2026)", "firmware 1.2", None),
    ("6.6.5 (2026-11-01)", "2026-12-13 - 6.6.5 - Fix crash 2026-11-01 - 6.6.4 - Fix", "6.6.5"),
    ("1.75 (2026-06-18)", "1.76 June 18, 2026 1.75 April 1, 2026", "1.75"),
    ("Rev D", "Rev C", None),
    ("rev 2021.08.04", "rev B, for the Reverb", None),
    ("v0.41, firmware 999", "v0.41 / Firmware 132", None),
    ("2.04-beta-9", "2.04-beta-3", None),
    ("2.04", "2.04-beta-3", None),
    ("1.7", "firmware 1.75", None),
    ("latest stable", "latest stable", None),
    ("see https://x.test/1", "see https://x.test/1", None),
])
def test_a_version_label_holds_only_what_the_document_prints(label, head, want):
    assert auto.printed_label(label, head) == want


def test_a_version_that_went_back_is_noticed():
    assert auto.went_back("1.76 (2026-06-18)", "1.75 (2026-04-01)") and auto.went_back("v1.10", "V1.9")
    assert not auto.went_back("1.9", "1.10")
    assert not auto.went_back("firmware 131", "v0.41") and not auto.went_back("web, fetched 2026-11-14", "1.2")


def test_a_version_that_went_back_after_an_unlabelled_update_holds_the_merge(clone, monkeypatch):
    from types import SimpleNamespace as NS
    c = auto.refresh.Check("a_notes", "a", "1.76 (2026-06-18) (changed upstream 2026-12-20)", "changed")
    src = NS(id="a_notes", device="a", kind="changelog", path="", version=c.version)
    monkeypatch.setattr(auto, "load_sources", lambda *a: [src])
    monkeypatch.setattr(auto.refresh, "check", lambda *a, **k: [c])
    monkeypatch.setattr(auto.refresh, "apply", lambda i: {})
    monkeypatch.setattr(auto.refresh, "update_source_entry", lambda *a: None)
    monkeypatch.setattr(auto.refresh, "recheck", lambda *a: [])
    monkeypatch.setattr(auto, "ollama_ok", lambda: True)
    monkeypatch.setattr(auto, "new_version_label", lambda *a: "1.75 (2026-04-01)")
    store = pytest.importorskip("napier.store")
    search = pytest.importorskip("napier.search")
    from napier import evaluate, specs
    monkeypatch.setattr(store, "Store", lambda: NS(ingest=lambda *a, **k: None))
    monkeypatch.setattr(search, "Searcher", lambda **k: None)
    monkeypatch.setattr(evaluate, "evaluate", lambda *a, **k: NS(hit=lambda n: 1.0, ranks={}))
    monkeypatch.setattr(specs, "check", lambda *a: NS(problems=[]))
    monkeypatch.setattr(auto.factsmod, "eval_cases", lambda *a: [])
    real = auto.subprocess.run
    monkeypatch.setattr(auto.subprocess, "run", lambda cmd, **k: NS(stdout="1 passed", stderr="", returncode=0)
                        if "pytest" in cmd else real(cmd, **k))
    monkeypatch.setattr(auto, "notify", lambda *a: None)
    rep = auto.run(push=False, log=lambda *_: None)
    assert [x["kind"] for x in rep["review"] if x["id"] == "a_notes"] == ["version-went-back"], rep


def test_the_model_repeating_the_old_label_changes_nothing(monkeypatch):
    monkeypatch.setattr(auto, "load_units", lambda sid: [dict(md="Box OS 1.17")])
    for said, want in (("OS 1.17 (2026-09-30)", None), ("OS 1.17", "OS 1.17"), ("OS 1.18", None)):
        monkeypatch.setattr(auto, "chat_json", lambda *a, said=said: {"version": said})
        assert auto.new_version_label("box", "OS 1.17 (2026-09-30)") == want


def test_an_overlay_without_a_remote_is_no_reason_to_skip(clone, monkeypatch, tmp_path):
    import subprocess
    mine = tmp_path / "mine"
    mine.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=mine, check=True)
    monkeypatch.setenv("NAPIER_LOCAL", str(mine))
    monkeypatch.setattr(auto, "notify", lambda *a: None)
    monkeypatch.setattr(auto, "pull", lambda cwd=None: "no upstream" if cwd else "")
    assert not auto.run(push=True, log=lambda *_: None)["outcome"].startswith("skipped")


def test_render_lists_review_items():
    rep = dict(date="2026-10-04", model="m", outcome="updated 1 sources, PR open", pages_fixed=[],
               updated=[dict(id="a_manual", old_version="v1", new_version="v2")], reworded=[],
               review=[dict(kind="anchor-missing", id="a-fact", detail="gone")], eval=dict(hit1=0.8, hit3=1.0, facts=5))
    md = auto.render(rep)
    assert "| a_manual | v1 | v2 |" in md and "anchor-missing: `a-fact`" in md and "hit@3 100%" in md


def test_overlay_tests_gate_public_pushes(tmp_path):
    assert auto.overlay_tests(None) == "" and auto.overlay_tests(tmp_path) == ""
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_guard.py").write_text("def test_ok():\n    assert True\n")
    assert auto.overlay_tests(tmp_path) == ""
    (tmp_path / "tests" / "test_guard.py").write_text("def test_leak():\n    assert False, 'private word found'\n")
    assert "private word found" in auto.overlay_tests(tmp_path)


@pytest.fixture
def clone(tmp_path, monkeypatch):
    """A git checkout on main with one source list, no overlay, and a pass that finds nothing new."""
    import subprocess
    repo = tmp_path / "repo"
    (repo / "facts").mkdir(parents=True)
    (repo / "sources.yaml").write_text("[]\n")
    for cmd in (["init", "-q", "-b", "main"], ["add", "."],
                ["-c", "user.email=a@b.c", "-c", "user.name=t", "commit", "-q", "-m", "init"]):
        subprocess.run(["git", *cmd], cwd=repo, check=True)
    monkeypatch.setattr(auto.paths, "REPO_ROOT", repo)
    monkeypatch.setenv("NAPIER_LOCAL", "none")
    monkeypatch.setenv("NAPIER_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(auto, "keep_awake", lambda: None)
    monkeypatch.setattr(auto, "load_sources", lambda: [])
    monkeypatch.setattr(auto.refresh, "check", lambda *a, **k: [])
    return repo


def go(monkeypatch):
    said = []
    monkeypatch.setattr(auto, "notify", lambda title, msg: said.append(msg))
    return auto.run(push=False, log=lambda *_: None)["outcome"], said[-1]


def test_a_changed_file_skips_the_refresh_and_is_named(clone, monkeypatch):
    (clone / "sources.yaml").write_text("[]\n# mine\n")
    assert go(monkeypatch)[0] == "skipped: napier has uncommitted changes (sources.yaml)"


def test_only_untracked_files_it_would_commit_skip_the_refresh(clone, monkeypatch):
    (clone / "a stray file.txt").write_text("x")
    assert go(monkeypatch)[0].startswith("no changes upstream")
    (clone / "facts" / "draft.yaml").write_text("[]\n")
    assert go(monkeypatch)[0] == "skipped: napier has uncommitted changes (facts/draft.yaml)"


def test_refreshes_that_keep_skipping_say_since_when(tmp_path, monkeypatch):
    import json
    monkeypatch.setenv("NAPIER_HOME", str(tmp_path))
    late = auto.refresh.missed_refreshes
    assert late() == ""                                 # never ran here
    (tmp_path / "reports").mkdir()

    def ran(day, outcome):
        (tmp_path / "reports" / f"refresh-{day}.json").write_text(json.dumps(dict(date=day, outcome=outcome)))
    ran("2026-01-04", "no changes upstream (3 sources checked, rack unchanged)")
    ran("2026-01-11", "skipped: napier is not on main")
    assert late() == ""                                 # one can be work in progress
    ran("2026-01-18", "failed: RuntimeError: x")
    assert late() == "no refresh has worked since 2026-01-04 (2 in a row skipped or failed)"
    (tmp_path / "reports" / "refresh-2026-01-19.json").write_text("{")
    assert "2 in a row" in late()
    ran("2026-01-25", "updated 1 sources, PR open (left for review)")
    assert late() == ""


def test_a_rerun_that_skips_keeps_the_days_good_run(clone, monkeypatch, tmp_path):
    assert go(monkeypatch)[0].startswith("no changes upstream")
    (clone / "sources.yaml").write_text("# mine\n")
    assert go(monkeypatch)[0].startswith("skipped")
    reports = tmp_path / "home" / "reports"
    assert "skipped" in (reports / "latest.md").read_text()
    assert auto.refresh.report_outcome(next(reports.glob("refresh-*.json"))).startswith("no changes")


def test_a_pull_that_cannot_happen_skips_and_says_why(clone, monkeypatch, tmp_path):
    import subprocess
    run = lambda *a, cwd: subprocess.run(["git", "-c", "user.email=a@b.c", "-c", "user.name=t", *a],  # noqa: E731
                                         cwd=cwd, check=True, capture_output=True)
    run("clone", "-q", "--bare", str(clone), str(tmp_path / "up.git"), cwd=tmp_path)
    run("clone", "-q", str(tmp_path / "up.git"), str(tmp_path / "other"), cwd=tmp_path)
    (tmp_path / "other" / "new.md").write_text("theirs")
    run("add", ".", cwd=tmp_path / "other")
    run("commit", "-q", "-m", "new", cwd=tmp_path / "other")
    run("push", "-q", cwd=tmp_path / "other")
    run("remote", "add", "origin", str(tmp_path / "up.git"), cwd=clone)
    run("fetch", "-q", cwd=clone)
    run("branch", "-q", "-u", "origin/main", cwd=clone)
    (clone / "new.md").write_text("mine")
    monkeypatch.setattr(auto, "notify", lambda *a: None)
    out = auto.run(push=True, log=lambda *_: None)["outcome"]
    assert out.startswith("skipped: napier's main can't be updated") and "new.md" in out
    assert (clone / "new.md").read_text() == "mine"


def test_a_refresh_that_reached_nothing_failed(clone, monkeypatch):
    bad = lambda i: auto.refresh.Check(i, "x", "", "error", "URLError: offline")  # noqa: E731
    monkeypatch.setattr(auto.refresh, "check", lambda *a, **k: [bad("a"), bad("b")])
    assert go(monkeypatch)[0] == "failed: none of the 2 sources could be fetched (URLError: offline)"
    fine = auto.refresh.Check("c", "x", "", "same")
    monkeypatch.setattr(auto.refresh, "check", lambda *a, **k: [bad("a"), fine])
    assert go(monkeypatch)[0].startswith("no changes upstream")


def test_a_notification_is_applescript_not_json():
    assert auto._quoted('2 updated · "x"\nnext') == '"2 updated · \\"x\\" next"'


def test_status_says_when_refreshes_keep_skipping(clone, tmp_path, monkeypatch):
    from click.testing import CliRunner

    from napier import cli
    (tmp_path / "home" / "reports").mkdir(parents=True)
    for day in ("2026-01-04", "2026-01-11"):
        (tmp_path / "home" / "reports" / f"refresh-{day}.json").write_text('{"outcome": "skipped: x"}')
    said = " ".join(CliRunner().invoke(cli.main, ["status"]).output.split())
    assert "napier refresh: no refresh has worked (2 in a row skipped or failed). See" in said


def test_the_notification_says_a_refresh_keeps_skipping(clone, monkeypatch, tmp_path):
    (tmp_path / "home" / "reports").mkdir(parents=True)
    (tmp_path / "home" / "reports" / "refresh-2026-01-04.json").write_text(
        '{"date": "2026-01-04", "outcome": "skipped: x"}')
    (clone / "sources.yaml").write_text("# mine\n")
    assert go(monkeypatch)[1].startswith("no refresh has worked (2 in a row skipped or failed): skipped: ")


def test_a_failing_refresh_still_reports_and_stays_on_main(tmp_path, monkeypatch):
    import subprocess
    repo = tmp_path / "repo"
    repo.mkdir()
    for cmd in (["init", "-q", "-b", "main"], ["-c", "user.email=a@b.c", "-c", "user.name=t", "commit", "-q",
                                                  "--allow-empty", "-m", "init"]):
        subprocess.run(["git", *cmd], cwd=repo, check=True)
    monkeypatch.setattr(auto.paths, "REPO_ROOT", repo)
    monkeypatch.setenv("NAPIER_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(auto, "keep_awake", lambda: None)
    monkeypatch.setattr(auto, "notify", lambda *a, **k: None)
    monkeypatch.setattr(auto, "load_sources", lambda: [])

    def boom(*a, **k):
        raise RuntimeError("network down")

    monkeypatch.setattr(auto.refresh, "check", boom)
    rep = auto.run(push=False, log=lambda *_: None)
    assert rep["outcome"].startswith("failed: RuntimeError: network down")
    assert (tmp_path / "home" / "reports" / "latest.md").exists()
    assert auto.git("branch", "--show-current") == "main"
