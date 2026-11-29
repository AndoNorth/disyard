"""The resolver interface, its contract function and the bundle pass, over resolver.json."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from dsy_jobcheck import BundleInfo, BundleNotFound, StaticResolver, resolver_contract
from dsy_jobcheck.resolver import ResolverContractError, check_bundles
from dsy_jobdoc import parse_document

VECTORS = Path(__file__).resolve().parents[3] / "contracts/job/vectors"
TABLE = json.loads((VECTORS / "resolver.json").read_text())
FILES = sorted((VECTORS / "invalid/bundle").glob("*/*.json"))


@pytest.fixture
def resolver():
    return StaticResolver(TABLE)


def source(char):
    return type("Ref", (), {"sha256": char * 64})()


def test_the_static_resolver_passes_the_contract(resolver):
    resolver_contract(resolver, present=[source("a"), source("b")])


def test_the_good_bundle_has_a_lockfile_and_the_entry_modules(resolver):
    info = resolver.resolve_source(source("a"))
    assert info == BundleInfo("a" * 64, "1" * 64, frozenset({"echo", "sim"}))


def test_a_resolver_that_returns_a_bundle_with_the_wrong_hash_fails_the_contract(resolver):
    class Wrong:
        exists = resolver.exists

        def resolve_source(self, ref):
            return replace(resolver.resolve_source(ref), source_sha256="d" * 64)

    with pytest.raises(ResolverContractError, match="resolved to a bundle with the hash"):
        resolver_contract(Wrong(), present=[source("a")])


def test_a_resolver_that_invents_bundles_fails_the_contract(resolver):
    class Invents:
        exists = resolver.exists

        def resolve_source(self, ref):
            return BundleInfo(ref.sha256, None, frozenset())

    with pytest.raises(ResolverContractError, match="absent reference resolved"):
        resolver_contract(Invents())


def test_a_resolver_that_misses_a_known_bundle_fails_the_contract(resolver):
    with pytest.raises(ResolverContractError, match="was not found"):
        resolver_contract(resolver, present=[source("e")])


def test_a_resolver_whose_exists_says_yes_to_everything_fails_the_contract(resolver):
    class Yes:
        resolve_source = resolver.resolve_source

        def exists(self, ref):
            return True

    with pytest.raises(ResolverContractError, match="exists"):
        resolver_contract(Yes())


def test_the_static_resolver_raises_for_an_unknown_hash(resolver):
    with pytest.raises(BundleNotFound):
        resolver.resolve_source(source("e"))


def test_a_valid_document_has_no_bundle_issue(resolver, parse, good):
    assert check_bundles(parse(good), resolver) == ()


def test_the_pointers_name_the_source_and_the_entry(resolver, parse, good):
    good["tasks"]["build"]["params"]["entry"] = "ghost"
    assert [(i.code, i.path) for i in check_bundles(parse(good), resolver)] == [
        ("entry-not-in-bundle", "/tasks/build/params/entry")
    ]


@pytest.mark.parametrize("path", FILES, ids=lambda p: f"{p.parent.name}/{p.stem}")
def test_vectors_first_issue_has_the_code_of_its_directory(path):
    document = parse_document(path.read_bytes(), 1 << 20)
    assert check_bundles(document, StaticResolver(TABLE))[0].code == path.parent.name


def test_a_bundle_with_another_hash_reports_no_further_issue(resolver, parse, good):
    good["tasks"]["build"]["params"]["source"]["sha256"] = "c" * 64
    good["tasks"]["build"]["params"]["source"]["uri"] = f"s3://dsy-sources/sha256/cc/{'c' * 64}"
    assert [i.code for i in check_bundles(parse(good), resolver)] == ["bundle-hash-mismatch"]


def test_a_table_without_bundles_or_indexes_holds_nothing():
    empty = StaticResolver({})
    with pytest.raises(BundleNotFound):
        empty.resolve_source(source("a"))
    assert empty.exists(source("a")) is False


def test_a_bundle_without_modules_has_none_and_keeps_its_own_hash():
    bare = StaticResolver({"bundles": {"a" * 64: {"lockfile_sha256": None}}})
    assert bare.resolve_source(source("a")) == BundleInfo("a" * 64, None, frozenset())


def test_an_index_listed_in_the_table_exists():
    listed = StaticResolver({"indexes": ["a" * 64]})
    assert listed.exists(source("a")) is True
    assert listed.exists(source("b")) is False


def test_the_not_found_error_carries_the_hash(resolver):
    with pytest.raises(BundleNotFound) as raised:
        resolver.resolve_source(source("e"))
    assert str(raised.value) == "e" * 64


def test_the_contract_probes_with_the_absent_hash_and_lists_every_violation():
    seen = []

    class Everything:
        def resolve_source(self, ref):
            seen.append(ref.sha256)
            return BundleInfo(ref.sha256, None, frozenset())

        def exists(self, ref):
            return True

    with pytest.raises(ResolverContractError) as raised:
        resolver_contract(Everything())
    assert seen == ["0" * 64]
    assert str(raised.value) == (
        "an absent reference resolved instead of raising BundleNotFound"
        "; exists() is not False for an absent reference"
    )


def test_the_contract_checks_every_present_reference_not_only_the_first(resolver):
    with pytest.raises(ResolverContractError) as raised:
        resolver_contract(resolver, present=[source("e"), source("f"), source("a")])
    assert str(raised.value) == (
        f"{'e' * 64} is known to be present and was not found"
        f"; {'f' * 64} is known to be present and was not found"
    )


BUNDLE_ISSUES = {
    "resolver-returns-another-hash": (
        "bundle-hash-mismatch",
        "/tasks/build/params/source",
        f"{'c' * 64} resolved to a bundle with the hash {'d' * 64}",
    ),
    "unknown-hash": (
        "bundle-unresolved",
        "/tasks/build/params/source",
        f"no source bundle {'e' * 64}",
    ),
    "no-lockfile": (
        "bundle-without-lockfile",
        "/tasks/build/params/source",
        "the bundle has no lockfile",
    ),
    "module-missing": (
        "entry-not-in-bundle",
        "/tasks/build/params/entry",
        "ghost_module is not a module of the bundle",
    ),
    "unknown-index": (
        "index-unresolved",
        "/tasks/agg/params/index",
        f"no index object {'9' * 64}",
    ),
}


def test_every_bundle_vector_has_its_expected_issue():
    assert {p.stem for p in FILES} == set(BUNDLE_ISSUES)


@pytest.mark.parametrize("path", FILES, ids=lambda p: f"{p.parent.name}/{p.stem}")
def test_vectors_report_exactly_the_issue_of_the_table(path, resolver):
    document = parse_document(path.read_bytes(), 1 << 20)
    got = [(i.code, i.path, i.message) for i in check_bundles(document, resolver)]
    assert got == [BUNDLE_ISSUES[path.stem]]


def test_the_issues_of_every_task_are_collected(resolver, parse, good):
    good["tasks"]["build2"] = {
        **good["tasks"]["build"],
        "params": {**good["tasks"]["build"]["params"], "entry": "ghost"},
    }
    good["tasks"]["build"]["params"]["entry"] = "phantom"
    assert [i.path for i in check_bundles(parse(good), resolver)] == [
        "/tasks/build/params/entry",
        "/tasks/build2/params/entry",
    ]
