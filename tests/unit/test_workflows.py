"""The workflow files, checked as text (ADR 0015). Whether they run is shown by GitHub."""

import re
from pathlib import Path

ROOT = Path(__file__).parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"
FILES = {p.name: p.read_text(encoding="utf-8") for p in sorted(WORKFLOWS.glob("*.yml"))}
DEPENDABOT = (ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")


def test_the_expected_workflows_exist() -> None:
    assert {"ci.yml", "eval-nightly.yml", "release.yml", "codeql.yml", "pages.yml"} <= set(FILES)


def test_every_action_is_pinned_to_a_commit_with_its_version() -> None:
    for name, text in FILES.items():
        uses = re.findall(r"^\s*-?\s*uses:\s*(\S+)(.*)$", text, re.MULTILINE)
        assert uses, name
        for action, rest in uses:
            assert re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", action), f"{name}: {action}"
            assert re.search(r"#\s*v\d", rest), f"{name}: {action} has no version comment"


def test_every_workflow_sets_its_permissions_and_a_time_limit() -> None:
    for name, text in FILES.items():
        assert re.search(r"^permissions:", text, re.MULTILINE), name
        assert "write-all" not in text, name
        assert "timeout-minutes:" in text, name


def test_only_the_jobs_that_need_it_may_write() -> None:
    for name, text in FILES.items():
        writes = set(re.findall(r"^\s+([\w-]+): write$", text, re.MULTILINE))
        allowed: dict[str, set[str]] = {
            "ci.yml": set(),
            "eval-nightly.yml": set(),
            "release.yml": {"packages"},
            "codeql.yml": {"security-events"},
            "pages.yml": {"pages", "id-token"},
        }
        assert writes == allowed[name], name


def test_no_workflow_runs_code_of_a_fork_with_secrets() -> None:
    for name, text in FILES.items():
        assert "pull_request_target" not in text, name


def test_secrets_are_only_read_where_they_belong() -> None:
    for name, text in FILES.items():
        used = set(re.findall(r"secrets\.(\w+)", text))
        allowed: dict[str, set[str]] = {
            "ci.yml": set(),
            "codeql.yml": set(),
            "release.yml": {"GITHUB_TOKEN"},
            "eval-nightly.yml": {"GEMINI_API_KEY"},
            "pages.yml": set(),
        }
        assert used == allowed[name], name
        assert "echo ${{ secrets" not in text


def test_ci_runs_the_smoke_evaluation_the_image_build_and_the_audit() -> None:
    ci = FILES["ci.yml"]
    assert "make smoke" in ci
    assert "docker/build-push-action" in ci
    assert re.search(r"push:\s*false", ci)
    assert "pip-audit" in ci
    assert "make test" in ci


def test_the_audit_checks_the_locked_runtime_dependencies() -> None:
    ci = FILES["ci.yml"]
    assert "uv export --locked" in ci
    assert "--no-dev" in ci


def test_the_nightly_run_is_scheduled_and_can_be_started_by_hand() -> None:
    nightly = FILES["eval-nightly.yml"]
    assert re.search(r"^\s+- cron:", nightly, re.MULTILINE)
    assert "workflow_dispatch" in nightly
    assert "retrieval_eval" in nightly
    assert "upload-artifact" in nightly


def test_answers_from_a_provider_need_a_manual_start_and_a_secret() -> None:
    nightly = FILES["eval-nightly.yml"]
    step = nightly[nightly.index("answering.cli") - 600 : nightly.index("answering.cli")]
    assert "workflow_dispatch" in step
    assert "GEMINI_API_KEY != ''" in step


def test_the_release_runs_on_version_tags_and_checks_before_it_publishes() -> None:
    release = FILES["release.yml"]
    assert re.search(r"tags:\s*\n\s*- ['\"]?v\*", release)
    assert re.search(r"registry:\s*ghcr\.io", release)
    assert "make test" in release
    assert "make smoke" in release
    assert re.search(r"needs:\s*\w+", release)


def test_the_image_name_is_lower_case_whatever_the_repository_is_called() -> None:
    release = FILES["release.yml"]
    assert "${GITHUB_REPOSITORY,,}" in release
    assert "images: ghcr.io/${{ github.repository }}" not in release


def test_the_release_never_pushes_a_branch_build() -> None:
    assert "branches:" not in FILES["release.yml"]


def test_codeql_covers_python_javascript_and_the_workflows() -> None:
    codeql = FILES["codeql.yml"]
    for language in ("python", "javascript-typescript", "actions"):
        assert language in codeql


def test_dependabot_watches_packages_actions_and_the_image() -> None:
    for ecosystem in ("uv", "github-actions", "docker"):
        assert f'package-ecosystem: "{ecosystem}"' in DEPENDABOT


def test_the_demo_is_published_from_main_only_and_built_by_the_script() -> None:
    pages = FILES["pages.yml"]
    assert re.search(r"branches:\s*\[main\]", pages)
    assert "scripts/build_site.py" in pages
    assert "deploy-pages" in pages
    assert "pull_request" not in pages
