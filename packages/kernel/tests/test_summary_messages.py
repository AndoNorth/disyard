"""The messages and exit paths of the summary check, which an operator reads."""

import hashlib
import json

import pytest
from dsy_kernel.summary import USAGE, difference, expected_summary, main, parser

STATS = {"count": 3, "mean": 2.0, "std": 1.0, "min": 1, "max": 3}


def with_blocks(**stats):
    return {"aggregation": "summary_stats", "blocks": {"b": {"c": {**STATS, **stats}}}}


def test_an_unknown_aggregation_is_named():
    with pytest.raises(ValueError) as raised:
        expected_summary("median", {}, {})
    assert str(raised.value) == "no aggregation 'median'"


def test_an_unknown_argument_is_listed_sorted():
    with pytest.raises(ValueError) as raised:
        expected_summary("digest_list", {"zeta": [], "alpha": []}, {})
    assert str(raised.value) == "digest_list takes no argument ['alpha', 'zeta']"


def test_an_argument_that_is_not_a_list_of_strings_is_named_with_its_value():
    with pytest.raises(ValueError) as raised:
        expected_summary("summary_stats", {"blocks": [1]}, {})
    assert str(raised.value) == "argument blocks must be a list of strings, not [1]"


def test_a_null_argument_is_allowed():
    assert expected_summary("summary_stats", {"blocks": None}, {})["args"] == {"blocks": None}


def column_std(inputs):
    blocks = expected_summary("summary_stats", {}, inputs)["blocks"]
    return next(iter(next(iter(blocks.values())).values()))["std"]


def test_one_value_has_no_deviation_and_two_have_the_sample_one():
    one = {"workload": "sum_squares", "seed": 1, "args": {"n": 1}}
    two = {"workload": "sum_squares", "seed": 1, "args": {"n": 2}}
    assert column_std({"a": one}) is None
    assert column_std({"a": one, "b": two}) == pytest.approx(2.8284271247461903)


def test_the_keys_that_differ_are_listed_sorted_on_both_sides():
    assert difference({"b": 1, "a": 2}, {"c": 1}) == "the keys are ['c'], expected ['a', 'b']"


def test_the_first_scalar_difference_in_key_order_is_named():
    assert difference({"b": 1, "a": 2}, {"b": 9, "a": 8}) == "a is 8, expected 2"


def test_a_summary_without_blocks_equals_an_expected_one_without_blocks():
    assert difference({"a": 1}, {"a": 1}) is None


def test_a_blocks_value_that_is_not_a_mapping_is_named_with_the_expected_blocks():
    expected = {"blocks": {"y": {}, "x": {}}}
    assert (
        difference(expected, {"blocks": [1]})
        == "the blocks are [1], expected the blocks ['x', 'y']"
    )
    assert difference(expected, {"blocks": {"x": {}}}) == (
        "the blocks are {'x': {}}, expected the blocks ['x', 'y']"
    )


def test_a_block_with_other_columns_is_named():
    expected = {"blocks": {"b": {"c": STATS, "a": STATS}}}
    assert difference(expected, {"blocks": {"b": []}}) == (
        "block b is [], expected columns ['a', 'c']"
    )
    assert difference(expected, {"blocks": {"b": {"c": STATS}}}) == (
        "block b is {'c': " + repr(STATS) + "}, expected columns ['a', 'c']"
    )


def test_a_column_with_other_statistics_is_named():
    expected = {"blocks": {"b": {"c": STATS}}}
    odd = {"count": 3}
    assert difference(expected, {"blocks": {"b": {"c": odd}}}) == (
        f"block b column c is {odd!r}, expected {STATS!r}"
    )
    assert difference(expected, {"blocks": {"b": {"c": 5}}}) == (
        f"block b column c is 5, expected {STATS!r}"
    )


@pytest.mark.parametrize("stat", ["count", "min", "max"])
def test_an_exact_statistic_must_match_in_value_and_type(stat):
    expected = {"blocks": {"b": {"c": STATS}}}
    wrong = {**STATS, stat: STATS[stat] + 1}
    assert difference(expected, {"blocks": {"b": {"c": wrong}}}) == (
        f"block b column c {stat} is {wrong[stat]!r}, expected {STATS[stat]!r}"
    )
    as_float = {**STATS, stat: float(STATS[stat])}
    assert difference(expected, {"blocks": {"b": {"c": as_float}}}) == (
        f"block b column c {stat} is {float(STATS[stat])!r}, expected {STATS[stat]!r}"
    )


def test_mean_and_std_are_compared_within_a_relative_1e9_and_a_tenth_of_it_passes():
    expected = {"blocks": {"b": {"c": {**STATS, "mean": 1000.0}}}}
    near = {**STATS, "mean": 1000.0 * (1 + 5e-10)}
    far = {**STATS, "mean": 1000.0 * (1 + 2e-9)}
    assert difference(expected, {"blocks": {"b": {"c": near}}}) is None
    assert difference(expected, {"blocks": {"b": {"c": far}}}) == (
        f"block b column c mean is {far['mean']!r}, expected 1000.0"
    )


def test_a_zero_mean_matches_only_zero():
    zero = {**STATS, "mean": 0.0}
    expected = {"blocks": {"b": {"c": zero}}}
    assert difference(expected, {"blocks": {"b": {"c": zero}}}) is None
    tiny = {**zero, "mean": 1e-300}
    assert difference(expected, {"blocks": {"b": {"c": tiny}}}) == (
        "block b column c mean is 1e-300, expected 0.0"
    )


def test_a_null_deviation_matches_only_null():
    one = {**STATS, "count": 1, "std": None}
    expected = {"blocks": {"b": {"c": one}}}
    assert difference(expected, {"blocks": {"b": {"c": one}}}) is None
    assert difference(expected, {"blocks": {"b": {"c": {**one, "std": 0.0}}}}) == (
        "block b column c std is 0.0, expected None"
    )
    assert difference(
        {"blocks": {"b": {"c": STATS}}}, {"blocks": {"b": {"c": {**STATS, "std": None}}}}
    ) == ("block b column c std is None, expected 1.0")
    assert difference(expected, {"blocks": {"b": {"c": {**one, "std": "x"}}}}) == (
        "block b column c std is 'x', expected None"
    )
    assert (
        difference({"blocks": {"b": {"c": STATS}}}, {"blocks": {"b": {"c": {**STATS, "std": "x"}}}})
        == "block b column c std is 'x', expected 1.0"
    )


def test_the_parser_names_its_program_and_requires_the_summary(capsys):
    assert parser().prog == "python -m dsy_kernel.check summary"
    with pytest.raises(SystemExit) as raised:
        parser().parse_args([])
    assert raised.value.code == USAGE
    assert "the following arguments are required: --summary" in capsys.readouterr().err


def test_the_parser_defaults_to_no_inputs_and_no_missing():
    args = parser().parse_args(["--summary", "s.json"])
    assert (args.inputs, args.missing) == ([], [])


def test_the_help_describes_each_option(capsys):
    with pytest.raises(SystemExit):
        parser().parse_args(["--help"])
    out = " ".join(capsys.readouterr().out.split())
    assert "usage: python -m dsy_kernel.check summary" in out
    assert "--summary SUMMARY the summary.json an aggregate wrote" in out
    assert "--inputs TASK=INPUT [TASK=INPUT ...] each input.json by task id" in out
    assert "--missing TASK [TASK ...] the inputs that did not succeed" in out


def run(tmp_path, capsys, argv):
    code = main(argv)
    return code, capsys.readouterr()


def summary_file(tmp_path, document):
    path = tmp_path / "summary.json"
    path.write_text(json.dumps(document))
    return path


def test_a_matching_summary_prints_its_digest(tmp_path, capsys):
    document = expected_summary("digest_list", {}, {})
    path = summary_file(tmp_path, document)
    code, out = run(tmp_path, capsys, ["--summary", str(path)])
    assert code == 0
    assert out.out == f"digest: {hashlib.sha256(path.read_bytes()).hexdigest()}\n"
    assert out.err == ""


def test_a_differing_summary_says_how_on_stderr_and_exits_1(tmp_path, capsys):
    document = {**expected_summary("digest_list", {}, {}), "rows": 5}
    path = summary_file(tmp_path, document)
    code, out = run(tmp_path, capsys, ["--summary", str(path)])
    assert (code, out.out, out.err) == (1, "", "differs: rows is 5, expected 0\n")


@pytest.mark.parametrize("item", ["noequals", "=x.json"])
def test_an_input_that_is_not_task_equals_path_is_a_usage_error(tmp_path, capsys, item):
    path = summary_file(tmp_path, expected_summary("digest_list", {}, {}))
    code, out = run(tmp_path, capsys, ["--summary", str(path), "--inputs", item])
    assert (code, out.out) == (USAGE, "")
    assert out.err == f"usage: ValueError: {item!r} is not a new TASK=INPUT\n"


def test_a_repeated_input_is_a_usage_error(tmp_path, capsys):
    path = summary_file(tmp_path, expected_summary("digest_list", {}, {}))
    (tmp_path / "i.json").write_text("{}")
    item = f"t={tmp_path / 'i.json'}"
    code, out = run(tmp_path, capsys, ["--summary", str(path), "--inputs", item, item])
    assert code == USAGE
    assert out.err == f"usage: ValueError: {item!r} is not a new TASK=INPUT\n"


def test_a_task_that_is_input_and_missing_is_a_usage_error(tmp_path, capsys):
    path = summary_file(tmp_path, expected_summary("digest_list", {}, {}))
    (tmp_path / "i.json").write_text("{}")
    argv = ["--summary", str(path), "--inputs", f"t={tmp_path / 'i.json'}", "--missing", "t"]
    code, out = run(tmp_path, capsys, argv)
    assert (code, out.err) == (USAGE, "usage: ValueError: task t is both an input and missing\n")


def test_the_path_of_an_input_may_hold_an_equals_sign(tmp_path, capsys):
    path = summary_file(tmp_path, expected_summary("digest_list", {}, {"t": None}))
    code, _ = run(tmp_path, capsys, ["--summary", str(path), "--missing", "t"])
    assert code == 0
    (tmp_path / "a=b").mkdir()
    (tmp_path / "a=b" / "i.json").write_text(
        json.dumps({"workload": "noop", "seed": 1, "args": {}})
    )
    document = expected_summary(
        "digest_list", {}, {"t": {"workload": "noop", "seed": 1, "args": {}}}
    )
    path = summary_file(tmp_path, document)
    code, _ = run(
        tmp_path, capsys, ["--summary", str(path), "--inputs", f"t={tmp_path / 'a=b' / 'i.json'}"]
    )
    assert code == 0


def test_a_missing_file_is_a_usage_error_naming_the_error(tmp_path, capsys):
    code, out = run(tmp_path, capsys, ["--summary", str(tmp_path / "none.json")])
    assert code == USAGE
    assert out.err.startswith("usage: FileNotFoundError: ")


def test_an_input_file_is_read_as_bytes_of_json(tmp_path, capsys):
    path = summary_file(tmp_path, expected_summary("digest_list", {}, {}))
    (tmp_path / "bad.json").write_text("not json")
    code, out = run(
        tmp_path, capsys, ["--summary", str(path), "--inputs", f"t={tmp_path / 'bad.json'}"]
    )
    assert code == USAGE
    assert out.err.startswith("usage: JSONDecodeError: ")


def test_a_summary_without_an_aggregation_is_a_usage_error(tmp_path, capsys):
    path = summary_file(tmp_path, {})
    code, out = run(tmp_path, capsys, ["--summary", str(path)])
    assert (code, out.err) == (USAGE, "usage: KeyError: 'aggregation'\n")
