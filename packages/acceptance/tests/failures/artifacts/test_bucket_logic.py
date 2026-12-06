"""What the bucket scenario reads from the metrics of the object store, on the lines of a real
store kept in `fixtures/store_metrics.txt`."""

from pathlib import Path

from dsy_acceptance.failures.artifacts import cluster_reads as reads

METRICS = (Path(__file__).parent / "fixtures/store_metrics.txt").read_text()


def test_the_counts_are_read_by_bucket_and_verb_and_a_refused_request_has_no_bucket():
    counts = reads.parse_store_counts(METRICS)
    assert counts[("dsy-components", "PUT")] == 150
    assert counts[("dsy-results", "DELETE")] == 6
    assert counts[("", "PUT")] == 3
