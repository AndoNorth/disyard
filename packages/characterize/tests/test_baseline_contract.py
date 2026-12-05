"""The loader of contracts/baseline refuses each invalid vector with the reason of its directory.

Intent: the report, soak result and timetable formats are pinned by contracts/baseline, and the
model in dsy_characterize cannot drift from the committed schemas or the README's criteria table.
"""

import importlib.util
import json
import re
from pathlib import Path

import pytest
import yaml
from dsy_characterize import gen
from dsy_characterize.model import Report, SoakResult

ROOT = Path(__file__).resolve().parents[3]
BASELINE = ROOT / "contracts/baseline"
CATALOGUE = ROOT / "contracts/scenario/catalogue.yaml"
VALID = sorted(BASELINE.glob("vectors/*/valid/*.json"))
INVALID = sorted(BASELINE.glob("vectors/*/invalid/*/*.json"))
REASONS = {
    "report": [
        "comparison-mismatch",
        "failure-without-broken-invariant",
        "first-limit-without-component",
        "invariant-broken",
        "missing-query",
        "noisy-flag-mismatch",
        "not-run-without-reason",
        "percentiles-out-of-order",
        "rehearsal-as-baseline",
        "repeats-mismatch",
        "row-limit-mismatch",
        "schema-violation",
    ],
    "soak": [
        "abort-without-cause",
        "criteria-count",
        "criterion-without-value",
        "fail-without-triage",
        "pass-beyond-bound",
        "schema-violation",
        "triage-mismatch",
    ],
    "timetable": [
        "entries-overlap",
        "entry-in-excluded-window",
        "schema-violation",
        "unknown-scenario",
    ],
}
needs_catalogue = pytest.mark.skipif(not CATALOGUE.is_file(), reason="waiting for #15")


def kind_of(path: Path) -> str:
    return path.relative_to(BASELINE / "vectors").parts[0]


def reason_of(path: Path) -> str:
    return path.parent.name


@pytest.fixture(scope="module")
def loader():
    spec = importlib.util.spec_from_file_location("baseline_check", BASELINE / "check.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_loader(loader, path: Path) -> tuple[bool, str]:
    try:
        loader.check(path, kind_of(path))
    except loader.Invalid as err:
        return False, str(err)
    return True, ""


def test_every_reason_has_a_vector_and_every_vector_a_listed_reason():
    found = {k: sorted({reason_of(p) for p in INVALID if kind_of(p) == k}) for k in REASONS}
    assert found == REASONS


@pytest.mark.parametrize("path", VALID, ids=lambda p: f"{kind_of(p)}/{p.stem}")
def test_a_valid_vector_is_accepted(loader, path):
    if kind_of(path) == "timetable" and not CATALOGUE.is_file():
        pytest.skip("waiting for #15")
    assert run_loader(loader, path) == (True, "")


@pytest.mark.parametrize("path", INVALID, ids=lambda p: f"{kind_of(p)}/{reason_of(p)}/{p.stem}")
def test_an_invalid_vector_is_refused_with_its_directory_reason(loader, path):
    if (
        kind_of(path) == "timetable"
        and reason_of(path) != "schema-violation"
        and not CATALOGUE.is_file()
    ):
        pytest.skip("waiting for #15")
    ok, message = run_loader(loader, path)
    assert (ok, message.split(":")[0]) == (False, reason_of(path)), message


def test_the_script_exits_0_1_and_2(check_baseline, tmp_path):
    valid = BASELINE / "vectors/report/valid/baseline-three-repeats.json"
    invalid = BASELINE / "vectors/report/invalid/missing-query/no-query-key.json"
    ok = check_baseline(valid, "report")
    refused = check_baseline(invalid, "report")
    usage = check_baseline(tmp_path / "absent.json", "report")
    assert [ok.returncode, refused.returncode, usage.returncode] == [0, 1, 2]
    assert ok.stdout.startswith("ok ")
    assert re.match(r"reason: missing-query: ", refused.stderr)
    assert "Traceback" not in refused.stderr + usage.stderr


def test_the_kind_comes_from_the_schema_key_without_as(check_baseline):
    assert check_baseline(BASELINE / "vectors/soak/valid/all-fifteen-pass.json").returncode == 0


def test_a_report_a_writer_builds_from_the_model_passes_the_loader(check_baseline, tmp_path):
    vector = json.loads(
        (BASELINE / "vectors/report/valid/node-size-rows-single-run.json").read_text()
    )
    report = Report.model_validate(vector)
    report.rows[1].jobs_per_s = 35.0
    out = tmp_path / "built.json"
    out.write_text(json.dumps(report.to_json_data()))
    assert check_baseline(out, "report").returncode == 0
    report.repeats.noisy = True
    out.write_text(json.dumps(report.to_json_data()))
    assert check_baseline(out, "report").stderr.startswith("reason: noisy-flag-mismatch")


@pytest.mark.parametrize(
    "path", [p for p in VALID if kind_of(p) != "timetable"], ids=lambda p: f"{kind_of(p)}/{p.stem}"
)
def test_the_model_reads_each_valid_vector_and_writes_it_back_unchanged(path):
    vector = json.loads(path.read_text())
    model = Report if kind_of(path) == "report" else SoakResult
    assert model.model_validate(vector).to_json_data() == vector


def criteria_table() -> dict[str, tuple[str, float]]:
    rows = re.findall(r"^\| (C\d+) \|(.*)$", (BASELINE / "README.md").read_text(), re.M)
    out = {}
    for cid, rest in rows:
        cells = [c.strip() for c in rest.split("|")]
        out[cid] = (cells[1], float(cells[2]))
    return out


def test_the_readme_table_owns_each_direction_and_bound_the_vectors_use():
    table = criteria_table()
    vector = json.loads((BASELINE / "vectors/soak/valid/all-fifteen-pass.json").read_text())
    schema = json.loads((BASELINE / "soak.schema.json").read_text())
    assert sorted(table, key=lambda c: int(c[1:])) == [f"C{i}" for i in range(1, 16)]
    in_vector = {cid: (c["direction"], float(c["bound"])) for cid, c in vector["criteria"].items()}
    criteria = schema["$defs"]["Criteria"]["properties"]
    in_schema = {
        cid: schema["$defs"][ref["$ref"].rsplit("/", 1)[1]]["properties"]["direction"]["const"]
        for cid, ref in criteria.items()
    }
    assert (in_vector, in_schema) == (table, {cid: d for cid, (d, _) in table.items()})


def test_the_c8_bound_is_the_schedule_to_start_of_every_pool():
    pools = yaml.safe_load((ROOT / "contracts/temporal/pools.yaml").read_text())["pools"]
    assert {p["schedule_to_start_s"] for p in pools.values()} == {criteria_table()["C8"][1]}


def known_metrics() -> set[str]:
    metrics = yaml.safe_load((ROOT / "contracts/instrumentation/metrics.yaml").read_text())[
        "metrics"
    ]
    names = set()
    for name, spec in metrics.items():
        names.add(name)
        if spec["type"] == "histogram":
            names |= {f"{name}_{s}" for s in ("bucket", "sum", "count")}
    return names


def unknown_metric_names(query: str) -> list[str]:
    return sorted(
        n for n in set(re.findall(r"\bdsy_[a-z0-9_]+", query)) if n not in known_metrics()
    )


def test_every_dsy_metric_a_vector_query_names_is_in_the_instrumentation_contract():
    queries = [
        m["query"]
        for p in VALID + INVALID
        if kind_of(p) == "report"
        for m in json.loads(p.read_text()).get("measurements", [])
        if m.get("query")
    ]
    assert any("dsy_" in q for q in queries)
    assert [(q, unknown_metric_names(q)) for q in queries if unknown_metric_names(q)] == []


def test_a_metric_that_moved_is_found():
    assert unknown_metric_names(
        "sum(rate(dsy_admission_wait_seconds_bucket[5m])) + dsy_no_such_total"
    ) == ["dsy_no_such_total"]


@needs_catalogue
def test_the_timetable_scenario_ids_are_read_from_the_catalogue_on_main(loader):
    ids = loader.catalogue_ids()
    assert "worker_crash_hard" in ids
    used = {
        e["scenario"]
        for p in VALID
        if kind_of(p) == "timetable"
        for e in json.loads(p.read_text())["entries"]
    }
    assert used <= ids


def test_the_committed_report_and_soak_schemas_are_the_ones_the_model_generates(tmp_path):
    assert gen.main(["--check"]) == 0
    assert gen.main(["--check", "--root", str(tmp_path)]) == 1
