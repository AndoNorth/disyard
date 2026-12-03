import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def check(tree: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", str(tree / "scripts/check-links.sh")], capture_output=True, text=True
    )


def export(tmp_path: Path) -> Path:
    tree = tmp_path / "export"
    (tree / "scripts").mkdir(parents=True)
    shutil.copy(ROOT / "scripts/check-links.sh", tree / "scripts")
    (tree / "README.md").write_text("# Top\n\n[ok](docs/a.md)\n")
    (tree / "docs").mkdir()
    (tree / "docs/a.md").write_text("[back](../README.md#top)\n")
    return tree


def test_a_tree_outside_any_repo_passes(tmp_path):
    assert check(export(tmp_path)).returncode == 0


def test_a_dead_link_outside_any_repo_is_found(tmp_path):
    tree = export(tmp_path)
    (tree / "docs/a.md").write_text("[gone](missing.md)\n")
    run = check(tree)
    assert run.returncode == 1
    assert "docs/a.md:1: dead link missing.md" in run.stdout


def test_a_dead_anchor_outside_any_repo_is_found(tmp_path):
    tree = export(tmp_path)
    (tree / "docs/a.md").write_text("[gone](../README.md#nowhere)\n")
    run = check(tree)
    assert run.returncode == 1
    assert "docs/a.md:1: dead link ../README.md#nowhere" in run.stdout


def glossary(tree: Path, body: str) -> None:
    (tree / "docs/glossary.md").write_text(body)


def test_a_glossary_path_that_exists_passes(tmp_path):
    tree = export(tmp_path)
    glossary(tree, "A `docs/a.md` and `README.md` and a `just up` and `deploy/<x>/m.yaml`.\n")
    assert check(tree).returncode == 0


def test_a_glossary_path_that_is_gone_is_found(tmp_path):
    tree = export(tmp_path)
    glossary(tree, "A `docs/gone.md` here.\n")
    run = check(tree)
    assert run.returncode == 1
    assert "docs/glossary.md:1: dead path docs/gone.md" in run.stdout


def test_a_glossary_file_name_without_a_slash_is_found(tmp_path):
    tree = export(tmp_path)
    glossary(tree, "The `metrics.yaml` file.\n")
    assert "dead path metrics.yaml" in check(tree).stdout


def test_a_path_in_another_page_is_not_checked(tmp_path):
    tree = export(tmp_path)
    (tree / "docs/a.md").write_text("A `docs/gone.md` here.\n")
    assert check(tree).returncode == 0
