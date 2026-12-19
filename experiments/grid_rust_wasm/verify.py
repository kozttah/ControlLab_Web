"""Compare both Rust paths to the production Python solver in each environment."""

import json
from pathlib import Path

from cases import SIZES


def verify(data):
    assert set(data) == set(SIZES)
    for name, r in data.items():
        c = r["checks"]
        assert c["different_indices"] == 0
        assert max(c["weight_error"], c["cost_error"]) < 1e-12
        assert c["residual"] <= 1e-8
        for key in ["hybrid", "rust"]:
            z = c[key]
            assert z["disagree"] == 0 and z["error"] < 1e-12, (name, key, z)
            assert z["iterations"] == c["iterations"] and z["residual"] <= 1e-8
        assert len(r["seconds"]) == 3
        t = r["median"]
        print(
            name,
            *(
                round(t[k] * 1000, 2)
                for k in (
                    "python",
                    "hybrid",
                    "rust",
                    "build",
                    "hybrid_prepare",
                    "rust_prepare",
                    "rust_howard",
                )
            ),
            round(t["python"] / t["rust"], 2),
        )


if __name__ == "__main__":
    import sys

    if "--collect" in sys.argv:
        browser = {k: json.loads(Path(f"out/{k}.json").read_text()) for k in SIZES}
        Path("browser.json").write_text(json.dumps(browser, indent=2) + "\n")
    for filename in ["native.json", "browser.json"]:
        print(filename)
        verify(json.loads(Path(filename).read_text()))
