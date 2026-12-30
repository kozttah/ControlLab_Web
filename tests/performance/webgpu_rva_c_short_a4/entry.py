"""Execute original A3 runner/checker/tests with only provenance replaced."""

from __future__ import annotations

import sys

from a4_source import A3_DIR, HERE, a3, apply_finite, verify

a3.verify = verify


def main():
    args = sys.argv[1:]
    if args == ["apply"]:
        apply_finite()
    elif args == ["browser", "--import-only"]:
        import browser_gate  # noqa: F401

        print("rvc07-shared-import-ok")
    elif args == ["browser"]:
        import browser_gate

        browser_gate.main()
    elif args == ["receipt"]:
        import check_receipt

        check_receipt.main()
    elif args == ["node-suite"]:
        import node_gate

        node_gate.run()
    elif args == ["fixtures"]:
        import pytest

        return pytest.main(["-q", str(A3_DIR / "test_gate.py"), str(HERE / "test_a4_source.py")])
    else:
        raise SystemExit(
            "usage: entry.py apply | browser [--import-only] | receipt | node-suite | fixtures"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
