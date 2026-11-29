"""The exact messages of `breaking_changes`, one rule at a time."""

import pytest
from dsy_compat.evolution import breaking_changes


def obj(**props):
    return {"type": "object", "properties": props}


def test_a_narrowed_type_lists_the_types_that_are_gone_sorted():
    old = {"type": ["string", "integer", "null"]}
    new = {"type": "string"}
    assert breaking_changes(old, new) == ["data: type narrowed, integer, null no longer accepted"]


@pytest.mark.parametrize("keyword", ["anyOf", "oneOf"])
def test_the_types_of_the_members_of_a_union_count(keyword):
    old = {keyword: [{"type": "string"}, {"type": "integer"}]}
    new = {keyword: [{"type": "string"}]}
    assert breaking_changes(old, new) == ["data: type narrowed, integer no longer accepted"]
    assert breaking_changes(new, old) == []


def test_any_of_wins_over_one_of_and_a_member_may_be_a_reference():
    old = {
        "anyOf": [{"$ref": "#/$defs/n"}, {"type": "string"}],
        "oneOf": [{"type": "boolean"}],
        "$defs": {"n": {"type": "integer"}},
    }
    new = {"anyOf": [{"type": "string"}], "oneOf": [{"type": "boolean"}]}
    assert breaking_changes(old, new) == ["data: type narrowed, integer no longer accepted"]


def test_a_union_inside_a_union_is_flattened_through_the_definitions_of_its_own_side():
    old = {
        "anyOf": [{"$ref": "#/$defs/u"}],
        "$defs": {"u": {"anyOf": [{"$ref": "#/$defs/i"}], "$defs": {}}, "i": {"type": "integer"}},
    }
    new = {"type": "string"}
    assert breaking_changes(old, new) == ["data: type narrowed, integer no longer accepted"]


def test_a_reference_is_resolved_against_the_definitions_of_its_own_schema():
    old = {"$ref": "#/$defs/a", "$defs": {"a": {"type": "integer"}}}
    new = {"$ref": "#/$defs/a", "$defs": {"a": {"type": "string"}}}
    assert breaking_changes(old, new) == ["data: type narrowed, integer no longer accepted"]


def test_a_schema_without_definitions_is_walked():
    assert breaking_changes({"type": "integer"}, {"type": "integer"}) == []
    assert breaking_changes({"type": "integer"}, {"type": "string"}) == [
        "data: type narrowed, integer no longer accepted"
    ]


def test_a_narrowed_enum_lists_the_values_that_are_gone_sorted():
    old = {"enum": ["a", "b", "c"]}
    new = {"enum": ["a"]}
    assert breaking_changes(old, new) == ["data: enum narrowed, 'b', 'c' no longer accepted"]


def test_a_const_is_a_one_value_enum():
    assert breaking_changes({"const": 1}, {"const": 2}) == [
        "data: enum narrowed, 1 no longer accepted"
    ]
    assert breaking_changes({"const": 1}, {"enum": [1, 2]}) == []
    assert breaking_changes({"enum": [1, 2]}, {"const": 1}) == [
        "data: enum narrowed, 2 no longer accepted"
    ]


def test_a_new_schema_without_values_does_not_narrow_an_enum():
    assert breaking_changes({"enum": [1]}, {"type": "integer"}) == []


@pytest.mark.parametrize(
    ("key", "old", "new"),
    [
        ("maxLength", 10, 5),
        ("maximum", 10, 5),
        ("maxItems", 10, 5),
        ("maxProperties", 10, 5),
        ("minLength", 1, 5),
        ("minimum", 1, 5),
        ("minItems", 1, 5),
        ("minProperties", 1, 5),
    ],
)
def test_a_tightened_bound_is_named_and_a_loosened_or_equal_one_is_not(key, old, new):
    assert breaking_changes({key: old}, {key: new}) == [f"data: {key} tightened"]
    assert breaking_changes({key: new}, {key: old}) == []
    assert breaking_changes({key: old}, {key: old}) == []
    assert breaking_changes({}, {key: new}) == [f"data: {key} tightened"]
    assert breaking_changes({key: old}, {}) == []


def test_a_lower_bound_that_is_loosened_is_compatible_only_when_it_is_not_larger():
    assert breaking_changes({"minimum": 5}, {"minimum": 6}) == ["data: minimum tightened"]
    assert breaking_changes({"minimum": 5}, {"minimum": 4}) == []
    assert breaking_changes({"maximum": 5}, {"maximum": 4}) == ["data: maximum tightened"]
    assert breaking_changes({"maximum": 5}, {"maximum": 6}) == []


def test_a_changed_pattern_is_named_and_a_dropped_one_is_not():
    assert breaking_changes({"pattern": "^a"}, {"pattern": "^b"}) == ["data: pattern changed"]
    assert breaking_changes({}, {"pattern": "^b"}) == ["data: pattern changed"]
    assert breaking_changes({"pattern": "^a"}, {}) == []
    assert breaking_changes({"pattern": "^a"}, {"pattern": "^a"}) == []


def test_a_removed_field_and_a_new_required_field_are_named_with_their_path():
    old = obj(a={"type": "string"}, b={"type": "string"})
    new = {**obj(a={"type": "string"}, c={"type": "string"}), "required": ["c"]}
    assert breaking_changes(old, new) == [
        "data.b: field removed or renamed",
        "data.c: new required field",
    ]


def test_a_field_that_was_already_required_is_not_new():
    old = {**obj(a={"type": "string"}), "required": ["a"]}
    assert breaking_changes(old, old) == []


def test_a_change_inside_a_field_carries_the_path_of_the_field():
    old = obj(a=obj(b={"type": "integer"}))
    new = obj(a=obj(b={"type": "string"}))
    assert breaking_changes(old, new) == ["data.a.b: type narrowed, integer no longer accepted"]


def test_a_change_inside_items_carries_the_path_with_brackets():
    old = {"type": "array", "items": {"type": "integer"}}
    new = {"type": "array", "items": {"type": "string"}}
    assert breaking_changes(old, new) == ["data[]: type narrowed, integer no longer accepted"]
    assert breaking_changes(old, {"type": "array"}) == []
    assert breaking_changes({"type": "array"}, new) == []


def test_items_resolve_references_against_their_own_definitions():
    old = {
        "type": "array",
        "items": {"$ref": "#/$defs/i"},
        "$defs": {"i": {"type": "integer"}},
    }
    new = {
        "type": "array",
        "items": {"$ref": "#/$defs/i"},
        "$defs": {"i": {"type": "string"}},
    }
    assert breaking_changes(old, new) == ["data[]: type narrowed, integer no longer accepted"]


def test_a_field_without_a_schema_object_is_not_compared():
    assert breaking_changes(obj(a=True), obj(a={"type": "string"})) == []
    assert breaking_changes(obj(a={"type": "string"}), obj(a=True)) == []


def test_the_messages_come_back_sorted():
    old = obj(b={"type": "integer"}, a={"type": "integer"})
    new = obj(b={"type": "string"}, a={"type": "string"})
    assert breaking_changes(old, new) == [
        "data.a: type narrowed, integer no longer accepted",
        "data.b: type narrowed, integer no longer accepted",
    ]


def test_a_new_schema_with_no_properties_removes_every_field():
    assert breaking_changes(obj(a={"type": "string"}), {"type": "object"}) == [
        "data.a: field removed or renamed"
    ]


def test_a_reference_to_a_missing_definition_is_a_key_error_on_either_side():
    dangling = {"$ref": "#/$defs/gone"}
    with pytest.raises(KeyError, match="gone"):
        breaking_changes(dangling, {"type": "string"})
    with pytest.raises(KeyError, match="gone"):
        breaking_changes({"type": "string"}, dangling)
