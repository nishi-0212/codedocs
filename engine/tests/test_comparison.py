"""Before/after measurements and the check for lost values."""
import pytest

from cleanup_agent.refactor.values import missing_values, softened_lookups
from test_workflow import BROKEN_CALC, GOOD_CALC, client_for, run_ai, upload


@pytest.mark.parametrize("lang,before,after,gone", [
    ("python", 'if c == "HALF":\n    t = t / 2\n', "pass\n", ["2", "'HALF'"]),
    ("python", '    x = 0.10 * 1_000\n', "    x = 0.1 * 1000\n", []),  # same values, indented block
    ("python", 'print("Total %s due" % t)\n', 'print(f"Total {t} due")\n', []),
    ("python", '"""Docs are not a value 7"""\nx = 0\n', "x = None\n", []),
    ("python", "def broken(:\n", "x = 1\n", []),
    ("javascript", "if (a == 'SALE') { // 99 in a comment\n t *= 0.85; }", "if (a === \"SALE\") { t *= 0.58; }", ["0.85"]),
    ("javascript", "import x from 'lodash';\nconst item2 = `Hi ${n}!`;", "const y = 'Hi ' + n + '!';", []),
    ("java", 'if (r.equals("EU")) t += a * 1.2;', 'if ("EU".equals(r)) t += a * 1.2;', []),
    ("php", "<?php $m = 'Dear ' . $n; $k = 0x1F;", '<?php $m = "Dear $n"; $k = 31;', []),
])
def test_missing_values(lang, before, after, gone):
    assert missing_values(lang, before, after) == gone


def test_required_keys_that_become_optional():
    assert softened_lookups('t = it["qty"] * it["price"]', 't = it.get("qty", 0) * it["price"]') == ["qty"]
    assert softened_lookups('if it.get("a"):\n    x = it["a"]', 'x = it.get("a")') == []
    assert softened_lookups('it["a"] = 1', 'it.get("a")') == []


def compare(c, sid, mode="accepted"):
    r = c.get(f"/api/sessions/{sid}/comparison", params={"mode": mode})
    assert r.status_code == 200, r.text
    data = r.json()
    return data, {m["key"]: m for m in data["metrics"]}


def accept(c, sid, sug, status="accepted"):
    assert c.post(f"/api/sessions/{sid}/suggestions/{sug['id']}", json={"status": status}).status_code == 200


def test_measures_accepted_changes(cfg, monkeypatch):
    c, _ = client_for(cfg, {"calcTotal": (GOOD_CALC, "low")}, monkeypatch)
    sid = upload(c)
    view = run_ai(c, sid)
    data, m = compare(c, sid)
    assert data["changes"] == 0 and all(x["verdict"] == "same" for x in data["metrics"])
    assert m["issues"]["before"] == view["dashboard"]["total_issues"]
    assert "## Before and after" not in c.get(f"/api/sessions/{sid}/download/report").text

    sug = next(s for s in view["suggestions"] if s["symbol"] == "calcTotal")
    assert next(k for k in sug["validation"]["checks"] if k["name"] == "Values preserved")["ok"]
    accept(c, sid, sug)
    data, m = compare(c, sid)
    assert data["changes"] == 1 and data["files"] == 1
    assert m["max_complexity"]["verdict"] == "better" and m["complex_functions"]["after"] < m["complex_functions"]["before"]
    assert m["functions"]["after"] == m["functions"]["before"] + 3 and m["functions"]["verdict"] == "neutral"
    assert any("calcTotal' is too complex" in i["title"] for i in data["fixed"]) and data["fixed_total"] - data["new_total"] == \
        m["issues"]["before"] - m["issues"]["after"]
    rows = {f["name"]: f for f in data["functions"]}
    assert rows["calcTotal"]["status"] == "changed" and rows["calcTotal"]["after"]["complexity"] < rows["calcTotal"]["before"]["complexity"]
    assert rows["_apply_tax"]["status"] == "added" and set(rows) == {"calcTotal", "_line_total", "_apply_discount", "_apply_tax"}
    assert data["checks"][0]["passed"] == data["checks"][0]["total"]
    assert "| Highest function complexity |" in c.get(f"/api/sessions/{sid}/download/report").text

    accept(c, sid, sug, "pending")  # undone: the cached result must not be reused
    assert compare(c, sid)[0]["changes"] == 0
    assert compare(c, sid, "all")[0]["changes"] > 1
    assert c.get(f"/api/sessions/{sid}/comparison?mode=x").status_code == 400


def test_result_matches_a_fresh_upload_of_the_cleaned_project(cfg, monkeypatch):
    """The incremental analysis must agree with analyzing the cleaned project from scratch."""
    c, _ = client_for(cfg, {"calcTotal": (GOOD_CALC, "low")}, monkeypatch)
    sid = upload(c)
    run_ai(c, sid)
    c.post(f"/api/sessions/{sid}/suggestions/bulk", json={"status": "accepted", "max_risk": "high"})
    _, m = compare(c, sid)
    fresh = upload(c, c.get(f"/api/sessions/{sid}/download/zip").content)
    _, again = compare(c, fresh)
    assert {k: v["after"] for k, v in m.items()} == {k: v["before"] for k, v in again.items()}


def test_lost_value_is_flagged_without_running_tests(cfg, monkeypatch):
    c, _ = client_for(cfg, {"calcTotal": (BROKEN_CALC, "none")}, monkeypatch)
    sid = upload(c)
    sug = next(s for s in run_ai(c, sid)["suggestions"] if s["symbol"] == "calcTotal")
    assert sug["risk"] == "medium" and sug["may_break"] and any("'HALF'" in n for n in sug["risk_notes"])
    data, _ = compare(c, sid, "all")
    assert any("HALF" in f for s in data["checks"] for f in s["failed"])


def test_business_rules_in_changed_code_are_listed(cfg, monkeypatch):
    c, _ = client_for(cfg, {"calcTotal": (GOOD_CALC, "low")}, monkeypatch)
    sid = upload(c)
    view = run_ai(c, sid)
    s = c.app.state.store.get(sid)
    rule = {"title": "T", "description": "D", "file": "shop/orders.py"}
    s.understanding = {"created": "now", "business_rules": [
        {**rule, "line": 26, "evidence": 'if discount_code == "SAVE10":'}, {**rule, "line": 32, "evidence": 'if country == "UK":'},
        {**rule, "line": 80, "evidence": "elsewhere"}]}
    accept(c, sid, next(x for x in view["suggestions"] if x["symbol"] == "calcTotal"))
    assert [(r["line"], r["rewritten"]) for r in compare(c, sid)[0]["rules"]] == [(26, False), (32, True)]
