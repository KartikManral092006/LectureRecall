import json
from pathlib import Path

import pytest

from eval.readme_results import (
    SECTION_END,
    SECTION_START,
    ReadmeResultsError,
    main,
    newest_results,
    replace_section,
    results_section,
)


def write_results(folder: Path, document: dict) -> None:
    folder.mkdir(parents=True)
    (folder / "results.json").write_text(json.dumps(document), encoding="utf-8")


def test_results_section_says_not_run_yet_when_there_are_no_results(tmp_path: Path) -> None:
    section = results_section(tmp_path / "results")

    assert section.startswith(SECTION_START) and section.endswith(SECTION_END)
    assert section.count("Not run yet.") == 4


def test_newest_results_takes_the_latest_run_that_is_accepted(tmp_path: Path) -> None:
    write_results(tmp_path / "2026-12-01T10-00-00Z", {"final_test_result": True, "id": "old"})
    write_results(tmp_path / "2026-12-03T10-00-00Z", {"final_test_result": False, "id": "dev"})
    write_results(tmp_path / "2026-12-02T10-00-00Z", {"final_test_result": True, "id": "new"})

    found = newest_results(tmp_path, lambda document: document["final_test_result"])

    assert found is not None
    assert found[1]["id"] == "new"


def test_replace_section_keeps_the_text_around_the_markers() -> None:
    readme = f"intro\n{SECTION_START}\nold\n{SECTION_END}\noutro\n"

    assert replace_section(readme, f"{SECTION_START}\nnew\n{SECTION_END}") == (
        f"intro\n{SECTION_START}\nnew\n{SECTION_END}\noutro\n"
    )
    with pytest.raises(ReadmeResultsError, match="needs"):
        replace_section("no markers", "section")


def test_check_fails_when_the_readme_differs_and_passes_after_an_update(tmp_path: Path) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(f"# Title\n\n{SECTION_START}\nhand typed 99%\n{SECTION_END}\n")
    arguments = ["--results", str(tmp_path / "results"), "--readme", str(readme)]

    assert main([*arguments, "--check"]) == 1
    assert main(arguments) == 0
    assert main([*arguments, "--check"]) == 0
    assert "hand typed" not in readme.read_text()
