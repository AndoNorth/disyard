"""Baseline contract loader: validates one report, soak result or timetable against its schema and
the rules of README.md.

Usage: check.py <file> [--as report|soak|timetable]. Exit 0 valid, 1 invalid with
"reason: <code>: <detail>" on stderr, 2 usage.
Without --as the kind comes from the file's `schema` key.
"""

import json
import sys
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CATALOGUE = ROOT / "contracts/scenario/catalogue.yaml"
KINDS = {
    "report": "report.schema.json",
    "soak": "soak.schema.json",
    "timetable": "timetable.schema.json",
}
SCHEMA_IDS = {
    "urn:dsy:schema:baseline:report:1.0": "report",
    "urn:dsy:schema:baseline:soak:1.0": "soak",
    "urn:dsy:schema:baseline:timetable:1.0": "timetable",
}
NOISE_PCT = 10
HOUR_S = 3600
REHEARSAL_EDGE = 0.10
CRITERIA = [f"C{i}" for i in range(1, 16)]
ROLES = ["control-plane", "infra", "obs", "compile", "simulate", "aggregate"]
PERCENTILES = ["min", "p50", "p90", "p99", "max"]


class Invalid(Exception):
    def __init__(self, code: str, detail: str):
        super().__init__(f"{code}: {detail}")


def load(path: Path):
    try:
        return yaml.safe_load(path.read_text())
    except yaml.YAMLError as err:
        raise Invalid("schema-violation", f"not readable as JSON or YAML: {err}") from err


def schema_check(doc, kind: str) -> None:
    schema = json.loads((HERE / KINDS[kind]).read_text())
    errors = sorted(
        Draft202012Validator(schema).iter_errors(doc), key=lambda e: list(map(str, e.absolute_path))
    )
    if errors:
        where = "/".join(map(str, errors[0].absolute_path)) or "(root)"
        raise Invalid("schema-violation", f"{where}: {errors[0].message[:200]}")


def report_before_schema(doc: dict) -> None:
    """Rules whose reason must win over the schema error that the same fault also causes."""
    for m in doc.get("measurements") or []:
        if isinstance(m, dict) and not m.get("query"):
            raise Invalid(
                "missing-query",
                f"measurement {m.get('name')!r} has no query, so its source cannot be read back",
            )
    for row in doc.get("rows") or []:
        limit = row.get("first_limit") if isinstance(row, dict) else None
        if isinstance(limit, dict) and not limit.get("component"):
            raise Invalid(
                "first-limit-without-component",
                f"row {row.get('variant')!r} names a first_limit with no component",
            )


def node_shape(nodes: list[dict]) -> list[tuple]:
    return sorted((n["role"], n["count"], n["cpus"], n["memory_mib"]) for n in nodes)


def load_name(load: dict) -> str:
    return f"{load['profile']} ({load['mode']}, {load['hash'][:8]})"


def report_rules(doc: dict) -> None:
    header, repeats, flags = doc["header"], doc["repeats"], doc["flags"]
    kind, invariants = doc["kind"], doc["invariants"]
    broken = sorted(k for k, v in invariants.items() if not v)

    if kind == "baseline" and header["rehearsal"]:
        raise Invalid(
            "rehearsal-as-baseline", "a rehearsal report is not a baseline, set kind to rehearsal"
        )
    if kind == "rehearsal" and not header["rehearsal"]:
        raise Invalid("rehearsal-as-baseline", "kind rehearsal needs header.rehearsal true")
    if kind in ("baseline", "rehearsal") and broken:
        raise Invalid(
            "invariant-broken",
            f"a report with {', '.join(broken)} false is a failure report, not a {kind}",
        )
    if kind == "failure" and not broken:
        raise Invalid(
            "failure-without-broken-invariant", "kind failure needs at least one false invariant"
        )

    for m in doc["measurements"]:
        values = [m[p] for p in PERCENTILES]
        if values != sorted(values):
            raise Invalid(
                "percentiles-out-of-order",
                f"{m['name']}: min, p50, p90, p99, max must not decrease, got {values}",
            )

    if repeats["median_run"] > repeats["runs"]:
        raise Invalid(
            "repeats-mismatch",
            f"median_run {repeats['median_run']} is beyond runs {repeats['runs']}",
        )
    if repeats["noisy"] != (repeats["spread_pct"] > NOISE_PCT):
        raise Invalid(
            "noisy-flag-mismatch",
            f"spread_pct {repeats['spread_pct']} against the {NOISE_PCT} percent rule "
            f"needs noisy {repeats['spread_pct'] > NOISE_PCT}",
        )
    single = repeats["runs"] == 1
    if single != ("single_run" in flags):
        raise Invalid(
            "repeats-mismatch",
            f"runs is {repeats['runs']} and the single_run flag is "
            f"{'set' if 'single_run' in flags else 'not set'}",
        )
    if single and repeats["spread_pct"] != 0:
        raise Invalid("repeats-mismatch", "a single run has no spread, spread_pct must be 0")

    roles = [n["role"] for n in header["nodes"]]
    if header["preset"] == "harness":
        if header["preset_hash"] is not None or roles:
            raise Invalid(
                "schema-violation",
                "preset harness has no preset file: preset_hash must be null and nodes empty",
            )
    elif header["preset_hash"] is None or sorted(roles) != sorted(ROLES):
        raise Invalid(
            "schema-violation",
            "a preset run needs preset_hash and one nodes entry for each of the six roles",
        )

    comparison = doc["comparison"]
    if comparison:
        against = comparison["against"]
        if (against["preset"], against["host_class"]) != (header["preset"], header["host_class"]):
            raise Invalid(
                "comparison-mismatch",
                f"compared with {against['preset']} on {against['host_class']}, "
                f"this report is {header['preset']} on {header['host_class']}",
            )
        if node_shape(against["nodes"]) != node_shape(header["nodes"]):
            raise Invalid(
                "comparison-mismatch",
                "the node shape of the previous report differs from this report's: "
                "a number never crosses cluster sizes",
            )
        if against["load"] != header["load"]:
            raise Invalid(
                "comparison-mismatch",
                f"load {load_name(against['load'])} of the previous report differs from "
                f"{load_name(header['load'])}",
            )
        if against["point"] != header["point"]:
            raise Invalid(
                "comparison-mismatch",
                f"compared with point {against['point']}, this report is point {header['point']}",
            )
        if against["kind"] != "baseline" or against["rehearsal"]:
            raise Invalid(
                "comparison-mismatch",
                f"a comparison is against a baseline, not a {against['kind']} report"
                + (" of a rehearsal" if against["rehearsal"] else ""),
            )
        known = {m["name"] for m in doc["measurements"]}
        stray = [d["name"] for d in comparison["deltas"] if d["name"] not in known]
        if stray:
            raise Invalid(
                "comparison-mismatch",
                f"delta for {stray[0]}, which is not a measurement of this report",
            )

    for row in doc["rows"]:
        result, limit = row["result"], row["first_limit"]
        if result == "completed" and limit:
            raise Invalid(
                "row-limit-mismatch", f"{row['variant']}: a completed row names no first_limit"
            )
        if result in ("stalled", "stopped") and not limit:
            raise Invalid(
                "row-limit-mismatch", f"{row['variant']}: a {result} row names its first_limit"
            )
        if result in ("aborted", "not_run") and limit:
            raise Invalid(
                "row-limit-mismatch", f"{row['variant']}: a {result} row names no first_limit"
            )
        if result == "not_run" and not row.get("reason"):
            raise Invalid(
                "not-run-without-reason", f"{row['variant']}: a row that did not run says why"
            )


def soak_rules(doc: dict) -> None:
    abort = doc["abort"]
    verdicts = []
    for cid in CRITERIA:
        c = doc["criteria"][cid]
        verdicts.append(c["verdict"])
        if c["verdict"] in ("pass", "fail") and c["value"] is None:
            raise Invalid("criterion-without-value", f"{cid} is {c['verdict']} and has no value")
        if c["verdict"] == "pass":
            beyond = c["value"] > c["bound"] if c["direction"] == "max" else c["value"] < c["bound"]
            if beyond:
                raise Invalid(
                    "pass-beyond-bound",
                    f"{cid} is pass with value {c['value']} "
                    f"beyond its {c['direction']} bound {c['bound']}",
                )
            if c["triage"] != "none":
                raise Invalid("triage-mismatch", f"{cid} passed, so its triage is none")
        if c["verdict"] == "fail" and c["triage"] == "none":
            raise Invalid(
                "fail-without-triage", f"{cid} failed and is neither explained nor a defect"
            )
        if c["verdict"] == "abort" and c["triage"] != "none":
            raise Invalid("triage-mismatch", f"{cid} aborted, so its triage is none")
    if "abort" in verdicts and abort["cause"] != "infrastructure":
        raise Invalid(
            "abort-without-cause",
            "a criterion is abort and the result names no infrastructure cause",
        )
    if abort["cause"] == "infrastructure" and not abort["evidence"]:
        raise Invalid("abort-without-cause", "an infrastructure abort carries its evidence")
    if abort["cause"] == "none" and abort["evidence"]:
        raise Invalid("abort-without-cause", "evidence of an abort with cause none")


def catalogue_ids() -> set[str]:
    if not CATALOGUE.is_file():
        raise Invalid(
            "unknown-scenario",
            f"{CATALOGUE.relative_to(ROOT)} does not exist, so no scenario id can be checked",
        )
    return {e["id"] for e in yaml.safe_load(CATALOGUE.read_text())["entries"]}


def timetable_rules(doc: dict) -> None:
    run, entries = doc["run"], doc["entries"]
    length = run["length_s"]
    edge = round(length * REHEARSAL_EDGE) if run["rehearsal"] else HOUR_S
    window = run["max_load_window"]
    if window and not 0 <= window["start_s"] < window["end_s"] <= length:
        raise Invalid(
            "schema-violation",
            f"run/max_load_window: {window['start_s']} to {window['end_s']} s is not inside "
            f"the {length} s run",
        )
    for e in entries:
        if e["ends_at_s"] <= e["at_s"]:
            raise Invalid(
                "schema-violation",
                f"entries: {e['scenario']} at {e['at_s']} s ends at {e['ends_at_s']} s, "
                "not after it starts",
            )
    ids = catalogue_ids()
    for e in entries:
        if e["scenario"] not in ids:
            raise Invalid(
                "unknown-scenario", f"{e['scenario']} is not a catalogue id of contracts/scenario"
            )
        if e["at_s"] < edge or e["ends_at_s"] > length - edge:
            raise Invalid(
                "entry-in-excluded-window",
                f"{e['scenario']} runs {e['at_s']} to {e['ends_at_s']} s, "
                f"the first and last {edge} s of a {length} s run hold none",
            )
        if window and e["at_s"] < window["end_s"] and e["ends_at_s"] > window["start_s"]:
            raise Invalid(
                "entry-in-excluded-window",
                f"{e['scenario']} runs {e['at_s']} to {e['ends_at_s']} s inside the "
                f"max-load window {window['start_s']} to {window['end_s']} s",
            )
    ordered = sorted(entries, key=lambda e: e["at_s"])
    for a, b in zip(ordered, ordered[1:], strict=False):
        if b["at_s"] < a["ends_at_s"]:
            raise Invalid(
                "entries-overlap",
                f"{a['scenario']} ({a['at_s']} to {a['ends_at_s']} s) "
                f"overlaps {b['scenario']} ({b['at_s']} to {b['ends_at_s']} s)",
            )


def soak_before_schema(doc: dict) -> None:
    criteria = doc.get("criteria")
    if isinstance(criteria, dict) and set(criteria) != set(CRITERIA):
        missing = [c for c in CRITERIA if c not in criteria]
        extra = sorted(set(criteria) - set(CRITERIA))
        raise Invalid(
            "criteria-count",
            f"the result has {len(criteria)} criteria, missing {missing}, unknown {extra}; "
            "it needs C1 to C15",
        )


def check(path: Path, kind: str | None) -> str:
    doc = load(path)
    if not isinstance(doc, dict):
        raise Invalid("schema-violation", "(root): not an object")
    kind = kind or SCHEMA_IDS.get(doc.get("schema"))
    if kind not in KINDS:
        raise Invalid(
            "schema-violation",
            "schema: not a baseline schema id, pass --as report, soak or timetable",
        )
    if kind == "report":
        report_before_schema(doc)
    if kind == "soak":
        soak_before_schema(doc)
    schema_check(doc, kind)
    {"report": report_rules, "soak": soak_rules, "timetable": timetable_rules}[kind](doc)
    return kind


def main(argv: list[str]) -> int:
    usage = "usage: check.sh <file> [--as report|soak|timetable]"
    args = list(argv)
    kind = None
    if "--as" in args:
        i = args.index("--as")
        if i + 1 >= len(args) or args[i + 1] not in KINDS:
            print(usage, file=sys.stderr)
            return 2
        kind = args[i + 1]
        del args[i : i + 2]
    if len(args) != 1 or not Path(args[0]).is_file():
        print(usage, file=sys.stderr)
        return 2
    try:
        check(Path(args[0]), kind)
    except Invalid as err:
        print(f"reason: {err}", file=sys.stderr)
        return 1
    print(f"ok {args[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
