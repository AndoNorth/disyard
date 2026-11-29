"""pytest plugin of the mutation run.

Hypothesis tests must pass when mutmut calls them from forked workers, and give the same verdict
on every run.
"""

from hypothesis import HealthCheck, settings

settings.register_profile(
    "mutation", derandomize=True, suppress_health_check=[HealthCheck.differing_executors]
)
settings.load_profile("mutation")
