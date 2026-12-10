from pathlib import Path
import urllib.error

import pytest

from scripts.compose_pages import CHANNELS, MANIFEST, REQUIRED, compose, sha256


def fake_build(dest, label):
    dest.mkdir()
    assets = []
    for name in sorted(REQUIRED):
        file = dest / name
        file.parent.mkdir(parents=True, exist_ok=True)
        body = (label + name).encode()
        file.write_bytes(body)
        assets.append({"path": name, "size": len(body), "sha256": sha256(body)})
    import json

    (dest / MANIFEST).write_text(json.dumps({"schema_version": 1, "assets": assets}))


def mirror(root):
    def fetch(path, size, _nonce):
        file = root / path
        if not file.is_file():
            raise urllib.error.HTTPError(path, 404, "not found", {}, None)
        body = file.read_bytes()
        if len(body) > size:
            raise ValueError("size mismatch")
        return body

    return fetch


def test_bootstrap_preview_and_stable_updates_are_independent(tmp_path: Path):
    stable, preview, stable2 = (tmp_path / x for x in ("s", "p", "s2"))
    for build, label in ((stable, "s1"), (preview, "p1"), (stable2, "s2")):
        fake_build(build, label)
    empty, root, both, update = (tmp_path / x for x in ("empty", "root", "both", "update"))
    with pytest.raises(ValueError, match="Bootstrap"):
        compose("preview", "a" * 40, preview, root, mirror(empty))
    compose("stable", "a" * 40, stable, root, mirror(empty))
    compose("preview", "b" * 40, preview, both, mirror(root))
    assert (both / "index.html").read_bytes() == (root / "index.html").read_bytes()
    compose("stable", "c" * 40, stable2, update, mirror(both))
    assert (update / "preview/index.html").read_bytes() == (preview / "index.html").read_bytes()
    assert (update / "index.html").read_bytes() != (root / "index.html").read_bytes()
    assert "b" * 40 in (update / CHANNELS).read_text()
    assert "c" * 40 in (update / CHANNELS).read_text()


def test_corrupt_counterpart_prevents_publication(tmp_path: Path):
    stable, preview, root, both = (tmp_path / x for x in ("s", "p", "root", "both"))
    fake_build(stable, "s1")
    fake_build(preview, "p1")
    compose("stable", "a" * 40, stable, root, mirror(tmp_path / "empty"))
    (root / "app/main.js").write_bytes(b"changed")
    with pytest.raises(ValueError, match="failed integrity"):
        compose("preview", "b" * 40, preview, both, mirror(root))
    assert not both.exists()


def test_manifest_cannot_override_other_channel_or_publish_unlisted_file(tmp_path: Path):
    source, dest = tmp_path / "source", tmp_path / "output"
    fake_build(source, "s")
    (source / "unexpected").write_text("not listed")
    with pytest.raises(ValueError, match="inventory differs"):
        compose("stable", "a" * 40, source, dest, mirror(tmp_path / "empty"))
    assert not dest.exists()
    marker = source / MANIFEST
    marker.write_text(marker.read_text().replace('"app/main.js"', '"preview/app/main.js"'))
    with pytest.raises(ValueError, match="Invalid Pages asset"):
        compose("stable", "a" * 40, source, dest, mirror(tmp_path / "empty"))
    assert not dest.exists()
