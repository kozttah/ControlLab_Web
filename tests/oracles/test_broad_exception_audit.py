"""Static guard for reviewed catch-all handlers, with an independent fixture."""

import json
from pathlib import Path

from scripts.audit_broad_exceptions import scan_source, scan_tree, unreviewed

ROOT = Path(__file__).resolve().parents[2]


def test_scan_identifies_catch_all_variants_without_mistaking_specific_errors():
    source = """
async def work():
    try:
        await compute()
    except (ValueError, builtins.Exception):
        return None

try:
    compute()
except BaseException:
    raise
except OSError:
    report()
except:
    pass

class Parent:
    def child(self):
        try:
            compute()
        except Exception:
            pass
"""
    handlers = list(scan_source(source, "fixture.py"))
    assert [(h.symbol, h.caught) for h in handlers] == [
        ("work", "(ValueError, builtins.Exception)"),
        ("<module>", "BaseException"),
        ("<module>", "bare"),
        ("Parent.child", "Exception"),
    ]


def test_new_duplicate_or_modified_handler_is_not_implicitly_grandfathered():
    source = "try:\n    start()\nexcept Exception:\n    pass\n"
    (old,) = scan_source(source, "before.py")
    (moved,) = scan_source("\n" + source, "after.py")
    (changed,) = scan_source(source.replace("pass", "continue_work()"), "before.py")
    baseline = [{"fingerprint": old.fingerprint}]
    assert unreviewed([moved], baseline) == []
    assert unreviewed([moved, moved, changed], baseline) == [moved, changed]


def test_core_broad_handlers_are_individually_reviewed():
    baseline = json.loads(
        (ROOT / "docs/audits/broad-exceptions-baseline.json").read_text(encoding="utf-8")
    )
    known = baseline["handlers"]
    assert all(h["classification"] and h["reason"] and h["owner"] for h in known)
    extra = unreviewed(scan_tree(ROOT), known)
    assert not extra, "\n".join(f"{h.path}:{h.line} {h.symbol}" for h in extra)
