import pytest
from dsy_plan import ParamsInvalid, bind, canonical_bytes, check_job_params, plan_hash

PARAMS = {"seed": 7, "parameters": {"n": 1000, "tags": ["pi", "e"]}}


@pytest.fixture
def template(good, plan_of):
    good["parameters"] = {"seed": "seed", "n": "integer", "tags": "string-list"}
    good["tasks"]["sim"]["params"]["args"] = {"n": {"param": "n"}}
    good["tasks"]["agg"]["params"]["args"] = {"blocks": {"param": "tags"}}
    return plan_of(good)


def differences(template, bound, path=()):
    """The paths where two JSON values differ, and the pair at each."""
    if isinstance(template, dict) and isinstance(bound, dict) and template.keys() == bound.keys():
        return {
            p: d
            for k in template
            for p, d in differences(template[k], bound[k], (*path, k)).items()
        }
    if isinstance(template, list) and isinstance(bound, list) and len(template) == len(bound):
        return {
            p: d
            for i, (a, b) in enumerate(zip(template, bound, strict=True))
            for p, d in differences(a, b, (*path, i)).items()
        }
    return {path: (template, bound)} if template != bound else {}


def test_bind_replaces_placeholders_by_whole_value(template, ci):
    bound = bind(template, PARAMS, ci)
    sim = next(t for t in bound.tasks if t.id == "sim")
    agg = next(t for t in bound.tasks if t.id == "agg")
    assert (sim.params.seed, sim.params.args) == (7, {"n": 1000})
    assert agg.params.args.blocks == ["pi", "e"]


def test_bind_replaces_only_placeholders(template, ci):
    before = template.model_dump(mode="json", exclude_none=True)
    after = bind(template, PARAMS, ci).model_dump(mode="json", exclude_none=True)
    changed = differences(before, after)
    placeholder = {"param": "seed"}
    assert {p: d for p, d in changed.items()} == {
        ("tasks", 1, "params", "seed"): (placeholder, 7),
        ("tasks", 1, "params", "args", "n"): ({"param": "n"}, 1000),
        ("tasks", 2, "params", "args", "blocks"): ({"param": "tags"}, ["pi", "e"]),
    }
    assert before["parameters"] == after["parameters"]


def test_bind_is_idempotent(template, ci):
    once = bind(template, PARAMS, ci)
    assert bind(template, PARAMS, ci) == once
    assert bind(once, PARAMS, ci) == once
    assert canonical_bytes(bind(once, PARAMS, ci)) == canonical_bytes(once)


def test_bind_leaves_the_template_unchanged(template, ci):
    before = plan_hash(template)
    for seed in range(5):
        bind(template, {**PARAMS, "seed": seed}, ci)
    assert plan_hash(template) == before


def test_row_seed_binds_the_reserved_parameter(template, ci):
    seeds = {
        s: next(t for t in bind(template, {**PARAMS, "seed": s}, ci).tasks if t.id == "sim")
        for s in (0, 41, 2**53 - 1)
    }
    assert {s: t.params.seed for s, t in seeds.items()} == {0: 0, 41: 41, 2**53 - 1: 2**53 - 1}


def test_a_template_without_the_seed_parameter_ignores_the_row_seed(good, plan_of, ci):
    good["parameters"] = {}
    good["tasks"]["sim"]["params"]["seed"] = 5
    plan = plan_of(good)
    assert bind(plan, {"seed": 99}, ci) == plan
    assert [i.code for i in check_job_params(plan, {"seed": 2**53}, ci)] == ["bad-seed"]


def test_different_values_give_different_job_plans(template, ci):
    assert plan_hash(bind(template, PARAMS, ci)) != plan_hash(
        bind(template, {**PARAMS, "seed": 8}, ci)
    )


def test_bind_refuses_a_block_that_does_not_fit(template, ci):
    with pytest.raises(ParamsInvalid) as info:
        bind(template, {"seed": 1, "parameters": {"n": "x", "tags": []}}, ci)
    assert [i.code for i in info.value.issues] == ["parameter-type-mismatch"]


def test_every_fault_is_reported_at_once(template, ci):
    params = {"seed": -1, "parameters": {"n": True, "colour": "red"}, "class_override": "medium"}
    assert [(i.code, i.path) for i in check_job_params(template, params, ci)] == [
        ("unknown-class", "/class_override"),
        ("unknown-parameter", "/parameters/colour"),
        ("parameter-type-mismatch", "/parameters/n"),
        ("unbound-parameter", "/parameters/tags"),
        ("bad-seed", "/seed"),
    ]


def test_a_long_value_is_refused_as_plan_too_large(template, ci):
    params = {**PARAMS, "parameters": {"n": 1, "tags": ["x" * ci.max_plan_bytes]}}
    (issue,) = check_job_params(template, params, ci)
    assert (issue.code, issue.path) == ("plan-too-large", "")
    with pytest.raises(ParamsInvalid):
        bind(template, params, ci)


def test_a_class_of_the_profile_is_accepted(template, ci):
    for name in ci.classes:
        assert check_job_params(template, {**PARAMS, "class_override": name}, ci) == ()


@pytest.mark.parametrize(
    ("params", "path"),
    [
        ({"seed": 1, "parameters": [1]}, "/parameters"),
        ({"seed": 1, "parameters": "x"}, "/parameters"),
        ({"seed": 1, "parameters": 0}, "/parameters"),
        ([], ""),
        (None, ""),
        ("seed", ""),
    ],
)
def test_a_malformed_row_block_is_reported_not_raised(template, ci, params, path):
    issues = check_job_params(template, params, ci)
    assert [(i.code, i.path) for i in issues] == [("params-malformed", path)]
    with pytest.raises(ParamsInvalid):
        bind(template, params, ci)


@pytest.fixture
def text_template(good, plan_of):
    good["parameters"] = {"seed": "seed", "note": "string", "tags": "string-list"}
    good["tasks"]["sim"]["params"]["args"] = {"note": {"param": "note"}}
    good["tasks"]["agg"]["params"]["args"] = {"blocks": {"param": "tags"}}
    return plan_of(good)


@pytest.mark.parametrize(
    ("value", "code", "path"),
    [
        ("é", "not-nfc", "/parameters/note"),
        ("\ud800", "lone-surrogate", "/parameters/note"),
        (["ok", "é"], "not-nfc", "/parameters/tags/1"),
        (["\udfff"], "lone-surrogate", "/parameters/tags/0"),
    ],
)
def test_a_string_value_the_loader_would_refuse_is_refused(text_template, ci, value, code, path):
    key = "tags" if isinstance(value, list) else "note"
    row = {"seed": 1, "parameters": {"note": "a", "tags": ["a"], key: value}}
    issues = check_job_params(text_template, row, ci)
    assert [(i.code, i.path) for i in issues] == [(code, path)]


def test_one_logical_text_binds_to_one_plan_hash(text_template, ci):
    row = {"seed": 1, "parameters": {"note": "\u00e9", "tags": ["a"]}}
    other = {"seed": 1, "parameters": {"note": "e\u0301", "tags": ["a"]}}
    assert check_job_params(text_template, row, ci) == ()
    with pytest.raises(ParamsInvalid):
        bind(text_template, other, ci)


def issues_of(plan, params, profile):
    return [(i.code, i.path, i.message) for i in check_job_params(plan, params, profile)]


def test_the_exception_counts_the_issues_and_names_the_first(template, ci):
    with pytest.raises(ParamsInvalid) as info:
        bind(template, {"seed": 1, "parameters": {"n": "x"}}, ci)
    assert str(info.value) == "2 issue(s), first: parameter-type-mismatch at /parameters/n"


def test_a_seed_that_is_not_an_integer_or_is_out_of_range_says_so(template, ci):
    base = {"parameters": {"n": 1, "tags": []}}
    assert issues_of(template, {**base, "seed": "1"}, ci) == [
        ("parameter-type-mismatch", "/seed", "a seed is an integer")
    ]
    assert issues_of(template, {**base, "seed": True}, ci) == [
        ("parameter-type-mismatch", "/seed", "a seed is an integer")
    ]
    assert issues_of(template, {**base, "seed": 2**53}, ci) == [
        ("bad-seed", "/seed", "a seed is an integer from 0 below 2**53")
    ]
    assert issues_of(template, {**base, "seed": 2**53 - 1}, ci) == []


def test_a_template_that_declares_the_seed_needs_a_row_seed(template, ci):
    assert issues_of(template, {"parameters": {"n": 1, "tags": []}}, ci) == [
        ("unbound-parameter", "/seed", "the template declares seed, the row has none")
    ]


def test_the_reserved_name_and_an_undeclared_name_are_unknown_parameters(template, ci):
    params = {"seed": 1, "parameters": {"n": 1, "tags": [], "seed": 2, "other": 3}}
    assert issues_of(template, params, ci) == [
        ("unknown-parameter", "/parameters/other", "the template does not declare it"),
        ("unknown-parameter", "/parameters/seed", "seed is the row seed, not a parameter"),
    ]


def test_a_missing_value_and_a_wrong_type_say_what_is_wrong(template, ci):
    assert issues_of(template, {"seed": 1, "parameters": {"n": "x"}}, ci) == [
        (
            "parameter-type-mismatch",
            "/parameters/n",
            "the value is not of the declared type integer",
        ),
        ("unbound-parameter", "/parameters/tags", "no value"),
    ]


def test_an_unknown_class_lists_the_classes_of_the_profile(template, ci):
    params = {**PARAMS, "class_override": "huge"}
    assert issues_of(template, params, ci) == [
        ("unknown-class", "/class_override", f"not one of {', '.join(ci.classes)}")
    ]


def test_the_malformed_blocks_have_their_messages(template, ci):
    assert issues_of(template, [], ci) == [
        ("params-malformed", "", "the row block is not a mapping")
    ]
    assert issues_of(template, {"seed": 1, "parameters": 0}, ci) == [
        ("params-malformed", "/parameters", "the parameters are not a mapping")
    ]


@pytest.mark.parametrize(
    ("declared", "good_value", "bad_value"),
    [
        ("boolean", True, 1),
        ("integer", 3, True),
        ("string", "a", 1),
        ("string-list", ["a"], ["a", 1]),
    ],
)
def test_each_declared_type_accepts_its_values_and_refuses_others(
    good, plan_of, ci, declared, good_value, bad_value
):
    good["parameters"] = {"seed": "seed", "x": declared}
    plan = plan_of(good)
    assert issues_of(plan, {"seed": 1, "parameters": {"x": good_value}}, ci) == []
    assert issues_of(plan, {"seed": 1, "parameters": {"x": bad_value}}, ci) == [
        (
            "parameter-type-mismatch",
            "/parameters/x",
            f"the value is not of the declared type {declared}",
        )
    ]


def test_a_text_value_names_the_loader_rule_it_breaks(text_template, ci):
    row = {"seed": 1, "parameters": {"note": "e\u0301", "tags": ["a"]}}
    ((code, path, message),) = issues_of(text_template, row, ci)
    assert (code, path) == ("not-nfc", "/parameters/note")
    assert message == "a string is not in Unicode normalization form NFC"


def test_a_bound_plan_of_exactly_the_size_limit_is_accepted_and_one_more_byte_is_not(template, ci):
    def row(pad):
        return {**PARAMS, "parameters": {"n": 1, "tags": [pad]}}

    base = len(canonical_bytes(bind(template, row(""), ci)))
    room = ci.max_plan_bytes - base
    assert issues_of(template, row("x" * room), ci) == []
    assert issues_of(template, row("x" * (room + 1)), ci) == [
        (
            "plan-too-large",
            "",
            f"the bound plan is {ci.max_plan_bytes + 1} bytes, "
            f"at most {ci.max_plan_bytes} are allowed",
        )
    ]


def test_a_template_without_arguments_binds(good, plan_of, ci):
    good["parameters"] = {"seed": "seed"}
    good["tasks"]["agg"]["params"] = {"aggregation": "digest_list"}
    plan = plan_of(good)
    assert bind(plan, {"seed": 3}, ci) == bind(plan, {"seed": 3}, ci)
    assert next(t for t in bind(plan, {"seed": 3}, ci).tasks if t.id == "sim").params.seed == 3
