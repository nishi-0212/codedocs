"""Changes in error behavior are found, and harmless edits are not reported."""
import pytest

from cleanup_agent.refactor.errors import error_changes
from test_workflow import client_for, run_ai, upload

SAVE = "def save(lines, path):\n    try:\n        open(path).write(lines)\n    except:\n        pass\n"

CHANGED = [
    # the case from the sample: hidden errors now reach the caller
    ("python", SAVE, "def save(lines, path):\n    try:\n        open(path).write(lines)\n    except Exception as e:\n        print(e)\n        raise\n"),
    ("python", SAVE, "def save(lines, path):\n    open(path).write(lines)\n"),
    ("python", SAVE, SAVE.replace("except:", "except OSError:")),
    ("python", SAVE, SAVE.replace("pass", "return False")),
    ("python", "def f(p):\n    return load(p)\n", "def f(p):\n    try:\n        return load(p)\n    except ValueError:\n        return None\n"),
    ("python", "def f(x):\n    if x < 0:\n        raise ValueError(x)\n", "def f(x):\n    if x < 0:\n        raise TypeError(x)\n"),
    ("python", "def f(p):\n    try:\n        t = read(p)\n        return parse(t)\n    except OSError:\n        return None\n",
     "def f(p):\n    try:\n        t = read(p)\n    except OSError:\n        return None\n    return parse(t)\n"),
    ("javascript", "function s(c) {\n  try {\n    put(c);\n  } catch (e) {}\n}\n", "function s(c) {\n  try {\n    put(c);\n  } catch (e) {\n    console.error(e);\n    throw e;\n  }\n}\n"),
    ("javascript", "const f = (u) => get(u).catch(() => null);\n", "const f = (u) => get(u);\n"),
    ("typescript", "function f(x: string) {\n  return parse(x);\n}\n", "function f(x: string) {\n  try {\n    return parse(x);\n  } catch {\n    return null;\n  }\n}\n"),
    ("java", "void f() {\n  try {\n    run();\n  } catch (Exception e) {\n    e.printStackTrace();\n  }\n}\n", "void f() {\n  try {\n    run();\n  } catch (IOException e) {\n    e.printStackTrace();\n  }\n}\n"),
    ("java", "void f() {\n  run();\n}\n", "void f() throws IOException {\n  run();\n}\n"),
    ("php", "function f($p) {\n  try {\n    return load($p);\n  } catch (\\Exception $e) {\n  }\n}\n", "function f($p) {\n  return load($p);\n}\n"),
]

SAME = [
    ("python", SAVE, SAVE.replace("except:", "except Exception as exc:").replace("pass", "print(exc)")),
    ("python", SAVE, "def save(lines, path):\n    with contextlib.suppress(Exception):\n        with open(path) as f:\n            f.write(lines)\n"),
    ("python", "    def f(self, p):\n        return load(p)\n", "    def f(self, p):\n        try:\n            return load(p)\n        except ValueError:\n            log(p)\n            raise\n"),
    ("python", "def f(p):\n    try:\n        return parse(read(p))\n    except OSError:\n        return None\n",
     "def _get(p):\n    return parse(read(p))\n\ndef f(p):\n    try:\n        return _get(p)\n    except OSError:\n        return None\n"),
    ("python", "def f(x):\n    if x:\n        if x < 0:\n            raise ValueError('bad')\n        return x\n", "def f(x):\n    if not x:\n        return None\n    if x < 0:\n        raise ValueError('bad')\n    return x\n"),
    ("javascript", "function s(c) {\n  try {\n    put(c);\n  } catch (e) {}\n}\n", "function s(cart) {\n  try {\n    put(cart);\n  } catch {\n    // storage can be full\n  }\n}\n"),
    ("javascript", "function f(u) {\n  return g(u);\n}\n", "function f(u) {\n  try {\n    return g(u);\n  } catch (err) {\n    console.error(err);\n    throw err;\n  }\n}\n"),
    ("java", "void f() {\n  try {\n    run();\n  } catch (final IOException e) {\n    log(e);\n  }\n}\n", "void f() {\n  try {\n    run();\n  } catch (IOException ex) {\n    log(ex);\n  }\n}\n"),
    ("php", "function f($p) {\n  try {\n    return load($p);\n  } catch (Exception $e) {\n    return [];\n  }\n}\n", "function f($path) {\n  try {\n    return load($path);\n  } catch (\\Exception $error) {\n    return [];\n  }\n}\n"),
]


@pytest.mark.parametrize("lang, before, after", CHANGED)
def test_changed_error_behavior_is_reported(lang, before, after):
    assert error_changes(lang, before, after)


@pytest.mark.parametrize("lang, before, after", SAME)
def test_harmless_edits_are_not_reported(lang, before, after):
    assert error_changes(lang, before, after) == []


@pytest.mark.parametrize("ai_risk", ["none", "low"])
def test_the_ai_cannot_rate_a_changed_error_behavior_as_low(cfg, monkeypatch, ai_risk):
    code = ("def save_report(lines, path):\n    try:\n        with open(path, 'w') as f:\n            f.write('\\n'.join(lines))\n"
            "    except Exception as exc:\n        print(exc)\n        raise\n")
    c, _ = client_for(cfg, {"save_report": (code, ai_risk)}, monkeypatch)
    sid = upload(c)
    s = next(x for x in run_ai(c, sid)["suggestions"] if x["symbol"] == "save_report")
    assert s["risk"] == "medium" and s["may_break"]
    assert any("now reach the caller" in n for n in s["risk_notes"])
    c.post(f"/api/sessions/{sid}/suggestions/bulk", json={"status": "accepted", "max_risk": "low"})
    assert next(x for x in c.get(f"/api/sessions/{sid}").json()["suggestions"] if x["id"] == s["id"])["status"] == "pending"
