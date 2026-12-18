"""The release gates of the CI audit, pinned as text: tag on main, install checks before publish, draft then
verify then publish, upgrade and rollback in CI, a dependency audit, Dependabot, a failure notice for the
weekly run, a fixed gitleaks hash, and an [Unreleased] heading that never goes missing."""
import os
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent
WORKFLOWS = ROOT / ".github" / "workflows"


def _text(name):
    return (WORKFLOWS / name).read_text(encoding="utf-8")


def _jobs(text):
    body = text.split("\njobs:\n", 1)[1]
    parts = re.split(r"^  ([\w-]+):\n", body, flags=re.M)
    return dict(zip(parts[1::2], parts[2::2]))


def _steps(job):
    """Map step name to its text. A step starts with `- name:` or `- uses:` at six spaces."""
    chunks = re.split(r"^      - (?=name:|uses:)", job, flags=re.M)[1:]
    return {(re.search(r"name: (.+)", c) or re.search(r"uses: (.+)", c)).group(1).strip(): c for c in chunks}


def _yaml():
    if os.environ.get("CI"):
        import yaml
    else:
        yaml = pytest.importorskip("yaml", reason="PyYAML is not installed; CI installs it")
    return yaml


# ------------------------------------------------------------------ a tag must be on main

def test_the_first_job_fails_unless_the_tagged_commit_is_on_origin_main_and_every_other_job_waits_for_it():
    jobs = _jobs(_text("release.yml"))
    guard = jobs["guard"]
    assert "fetch-depth: 0" in guard
    assert 'git merge-base --is-ancestor "$SHA" origin/main' in guard and "SHA: ${{ github.sha }}" in guard
    assert "needs" not in guard
    for name in ("test", "matrix", "install"):
        assert re.search(r"needs: guard\b", jobs[name]), name
    assert not re.search(r"^\s*environment:", _text("release.yml"), flags=re.M), "no environment with a reviewer"


# ------------------------------------------------------------------ install.yml gates the release

def test_publish_waits_for_the_install_workflow_which_a_tag_push_reaches_only_through_the_release():
    install = _text("install.yml")
    assert re.search(r"^  workflow_call:", install, flags=re.M)
    assert re.search(r'^  push:\n    branches: \["\*\*"\]', install, flags=re.M), "a tag would run install.yml twice"
    jobs = _jobs(_text("release.yml"))
    assert "uses: ./.github/workflows/install.yml" in jobs["install"]
    assert re.search(r"needs: \[[^\]]*\binstall\b[^\]]*\]", jobs["publish"])
    assert "contents: read" in jobs["install"]


# ------------------------------------------------------------------ draft, verify, publish

def test_publish_creates_a_draft_and_nothing_else_makes_it_public():
    jobs = _jobs(_text("release.yml"))
    create = re.search(r"gh release create .+", jobs["publish"]).group(0)
    assert " --draft " in create
    assert "--draft=false" not in jobs["publish"]
    assert [n for n, body in jobs.items() if "--draft=false" in body] == ["verify"]


def test_verify_checks_the_downloaded_draft_before_it_makes_the_release_public():
    verify = _jobs(_text("release.yml"))["verify"]
    assert re.search(r"needs: publish\b", verify)
    steps = _steps(verify)
    names = list(steps)
    assert len(names) == 6, names
    assert "gh release download" in steps[names[1]]
    assert "sha256sum -c SHA256SUMS.txt" in steps[names[2]]
    sign = steps[names[3]]
    assert 'identity="https://github.com/uhsear/taskdash/.github/workflows/release.yml@refs/tags/$TAG"' in sign
    assert 'python -m sigstore verify github --cert-identity "$identity" --bundle "$file.sigstore.json"' in sign
    assert "taskdash-*-py3-none-any.whl SHA256SUMS.txt" in sign
    installer = steps[names[4]]
    assert "-File .\\Install-TaskDash.ps1" in installer and "-Apply" not in installer
    assert "CHECK MODE" in installer and "SHA-256 matches SHA256SUMS.txt" in installer
    assert 'gh release edit "$TAG" --draft=false' in steps[names[5]]
    assert verify.index("sha256sum -c") < verify.index("sigstore verify") < verify.index("Install-TaskDash.ps1") < verify.index("--draft=false")


def test_the_verify_token_reaches_only_the_download_and_the_publish_step():
    verify = _jobs(_text("release.yml"))["verify"]
    holders = [n for n, body in _steps(verify).items() if "GH_TOKEN" in body]
    assert holders == ["Download the draft files", "Make the release public"]
    assert "GH_TOKEN" not in verify.split("\n    steps:\n")[0], "no job-wide token"
    assert verify.count("contents: write") == 1


# ------------------------------------------------------------------ upgrade and rollback in CI

def test_install_workflow_checks_the_upgrade_from_the_previous_release_and_rolls_back_to_it():
    steps = _steps(_jobs(_text("install.yml"))["install"])
    name = "Upgrade in check mode and roll back from the previous release"
    step = steps[name]
    assert "gh release list --exclude-pre-releases --exclude-drafts" in step
    assert "$_ -ne $current" in step, "the tag under test is not its own previous release"
    assert "::notice::" in step and step.count("exit 0") >= 3
    assert "-Upgrade" in step and "-Apply" not in step
    assert "CHECK MODE" in step
    # The old wheel goes back with the installer's own rollback command, then the offline checks run.
    assert "--no-deps $oldWheel.FullName" in step
    assert step.index("pip install --no-deps $newWheel.FullName") < step.index("The rollback pip install")
    assert "taskdash --version failed after the rollback" in step and "preflight --offline" in step
    assert "Traceback" in step and "$code -gt 1" in step
    assert 'Unregister-ScheduledTask -TaskName "TaskDash Collector"' in step, "the stand-in task is removed even after a failure"
    assert list(steps).index(name) > list(steps).index("Build the dashboard offline")


# ------------------------------------------------------------------ supply chain

def test_the_build_job_audits_the_lock_with_a_pinned_pip_audit_before_it_uploads():
    build = _jobs(_text("release.yml"))["build"]
    assert re.search(r'pip install "pip-audit==\d+\.\d+\.\d+"', build)
    command = re.search(r"python -m pip_audit .+", build).group(0)
    assert "-r dist/requirements.lock" in command and "--require-hashes" in command
    assert "--ignore-vuln" not in build, "a known vulnerability must fail the build"
    assert "if ($LASTEXITCODE) { throw" in build[build.index("pip_audit"):]
    assert build.index("piptools compile") < build.index("pip_audit") < build.index("actions/upload-artifact@")


def test_dependabot_updates_actions_and_pip_weekly():
    config = _yaml().safe_load((ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8"))
    assert config["version"] == 2
    updates = {u["package-ecosystem"]: u for u in config["updates"]}
    assert set(updates) == {"github-actions", "pip"}
    for update in updates.values():
        assert update["directory"] == "/" and update["schedule"]["interval"] == "weekly"


def test_the_gitleaks_archive_hash_is_fixed_in_the_workflow():
    step = _jobs(_text("install.yml"))["secrets-scan"]
    assert re.search(r"expected=[0-9a-f]{64}\n", step)
    assert 'echo "$expected  $archive" | sha256sum -c -' in step
    assert "gitleaks_8.21.2_linux_x64.tar.gz" in step and "v8.21.2" in step


# ------------------------------------------------------------------ CI output and notices

def test_every_ci_suite_run_lists_its_skips():
    for name in ("release.yml", "install.yml", "matrix.yml"):
        runs = [l for l in _text(name).splitlines() if "python -m pytest -q -p no:cacheprovider" in l and "test_h4_scale" not in l]
        assert runs, name
        assert all(" -rs" in l for l in runs), (name, runs)


def test_a_failed_weekly_matrix_run_opens_an_issue_from_a_workflow_that_alone_can_write_issues():
    # The notice lives in its own file: a job that asks for issues: write inside matrix.yml makes GitHub
    # reject the call from release.yml, which grants contents: read only.
    assert "issues" not in _text("matrix.yml") and "issues" not in _text("release.yml")
    text = _text("matrix-notify.yml")
    notify = _jobs(text)["notify"]
    assert "workflows: [ci-matrix]" in text
    assert "github.event.workflow_run.conclusion == 'failure'" in notify
    assert "github.event.workflow_run.event == 'schedule'" in notify
    assert "permissions:\n      issues: write" in notify.replace("\r\n", "\n") and "gh issue create" in notify
    assert text.count("issues: write") == 1 and "contents: write" not in text


def test_releasing_guide_covers_the_draft_flow_and_a_schedule_that_went_idle():
    guide = (ROOT / "docs" / "RELEASING.md").read_text(encoding="utf-8")
    for needle in ("`guard`", "`verify`", "draft", "--draft=false", "pip-audit", "60 days", "gh workflow enable matrix.yml"):
        assert needle in guide, needle


def test_the_changelog_always_has_an_unreleased_heading():
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert re.search(r"^## \[Unreleased\]\s*$", changelog, flags=re.M)
