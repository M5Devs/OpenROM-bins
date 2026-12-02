import importlib.util
import os

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT_PATH = os.path.join(REPO_ROOT, "scripts", "check_versions.py")


def _load():
    spec = importlib.util.spec_from_file_location("check_versions_mod", SCRIPT_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _rel(tag, prerelease=False, draft=False):
    return {"tag_name": tag, "prerelease": prerelease, "draft": draft}


def test_parse_version_accepts_v_prefix_and_prerelease():
    cv = _load()
    assert str(cv.parse_version("v3.2.2")) == "3.2.2"
    assert cv.parse_version("2.0.0-alpha.12").is_prerelease
    assert cv.parse_version("mame0289") is None


def test_pick_latest_uses_highest_semver_not_first():
    cv = _load()
    latest, tag = cv.pick_latest([_rel("v1.2.1"), _rel("v3.2.1"), _rel("v3.2.2")])
    assert str(latest) == "3.2.2"
    assert tag == "3.2.2"


def test_pick_latest_ignores_drafts_and_prefers_stable():
    cv = _load()
    latest, _ = cv.pick_latest([
        _rel("v3.3.0-rc1", prerelease=True),
        _rel("v3.2.2"),
        _rel("v9.9.9", draft=True),
    ])
    assert str(latest) == "3.2.2"


def test_pick_latest_falls_back_to_prereleases():
    cv = _load()
    latest, _ = cv.pick_latest([
        _rel("v2.0.0-alpha.12", prerelease=True),
        _rel("v2.0.0-alpha.13", prerelease=True),
    ])
    assert str(latest) == "2.0.0a13"


def test_check_tool_reports_only_newer_upstream():
    cv = _load()
    data = {"version": "3.2.0", "upstream_repo": "https://github.com/jmacd/xdelta"}
    result = cv.check_tool("xdelta3", data, lambda repo: [_rel("v3.2.2")])
    assert result["status"] == "update"
    assert result["latest"] == "3.2.2"


def test_check_tool_equal_version_is_ok():
    cv = _load()
    data = {"version": "1.13.0", "upstream_repo": "https://github.com/unknownbrackets/maxcso"}
    result = cv.check_tool("maxcso", data, lambda repo: [_rel("v1.13.0")])
    assert result["status"] == "ok"


def test_check_tool_older_upstream_is_not_an_update():
    cv = _load()
    data = {"version": "2.0.0", "upstream_repo": "https://github.com/kidoz/ecm"}
    result = cv.check_tool("ecm", data, lambda repo: [_rel("v1.3.4")])
    assert result["status"] == "ok"


def test_check_tool_skips_alias():
    cv = _load()
    data = {"version_alias_of": "ecm", "upstream_repo": "https://github.com/kidoz/ecm"}
    result = cv.check_tool("unecm", data, lambda repo: [_rel("v1.3.4")])
    assert result["status"] == "skip"
    assert "alias" in result["reason"]


def test_check_tool_skips_version_check_skip():
    cv = _load()
    data = {
        "version": "2.0.0",
        "version_check": "skip",
        "note": "different lineage",
        "upstream_repo": "https://github.com/kidoz/ecm",
    }
    result = cv.check_tool("ecm", data, lambda repo: [_rel("v1.3.4")])
    assert result["status"] == "skip"
    assert result["reason"] == "different lineage"


def test_check_tool_skips_non_semver_current():
    cv = _load()
    data = {"version": "mame0289", "upstream_repo": "https://github.com/mamedev/mame"}
    result = cv.check_tool("chdman", data, lambda repo: [])
    assert result["status"] == "skip"


def test_render_body_includes_updates_and_skips():
    cv = _load()
    body = cv.render_body(
        [{
            "tool": "xdelta3",
            "current": "3.2.0",
            "latest": "3.2.2",
            "repo": "https://github.com/jmacd/xdelta",
        }],
        [{"tool": "unecm", "reason": "version alias of ecm"}],
    )
    assert "| `xdelta3` | `3.2.0` | `3.2.2` |" in body
    assert "version alias of ecm" in body
