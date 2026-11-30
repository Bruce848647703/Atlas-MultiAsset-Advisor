from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]


def test_release_workflow_shape():
    wf = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text())
    trigger = wf.get("on", wf.get(True))
    assert trigger["push"]["tags"] == ["v*"]
    assert wf["permissions"]["contents"] == "write"
    assert wf["permissions"]["packages"] == "write"
    steps = wf["jobs"]["release"]["steps"]
    names = [s.get("name", s.get("uses", "")) for s in steps]
    assert "Build and push image" in names
    assert "Create GitHub Release" in names
    assert any("docker/build-push-action" in (s.get("uses") or "")
               for s in steps)
    push_step = next(s for s in steps if s.get("name") == "Build and push image")
    assert push_step["with"]["push"] is True


def test_changelog_has_release_entry():
    text = (ROOT / "CHANGELOG.md").read_text()
    assert "## [v0.1.0]" in text
    assert "Research Preview" in text