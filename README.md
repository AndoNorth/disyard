# Disyard

Dump in your jobs. Disyard runs them in order.

<p align="center">
  <a href="https://github.com/AndoNorth/disyard/actions/workflows/ci.yml"><img alt="ci" src="https://github.com/AndoNorth/disyard/actions/workflows/ci.yml/badge.svg?branch=main"></a>
  <a href="https://github.com/AndoNorth/disyard/actions/workflows/kind-smoke.yml"><img alt="kind-smoke" src="https://github.com/AndoNorth/disyard/actions/workflows/kind-smoke.yml/badge.svg?branch=main"></a>
  <a href="https://github.com/AndoNorth/disyard/actions/workflows/state-modules.yml"><img alt="state-modules" src="https://github.com/AndoNorth/disyard/actions/workflows/state-modules.yml/badge.svg?branch=main"></a>
  <a href="https://scorecard.dev/viewer/?uri=github.com/AndoNorth/disyard"><img alt="OpenSSF Scorecard" src="https://api.scorecard.dev/projects/github.com/AndoNorth/disyard/badge"></a>
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/github/license/AndoNorth/disyard"></a>
</p>

Disyard is a proof of concept that runs large scale digital validation as durable batch jobs on Temporal: a job compiles a testbench, runs it across many seeds and configurations, and aggregates the results, aiming at millions of jobs and at jobs that run for weeks on a fixed-size local Kubernetes cluster.
Millions of jobs and weeks of runtime are the aim, not a measured result: the [throughput characterization](docs/characterization/2026-12-13-soak-throughput-d5465aa7.md) saturated at about 0.27 level 0 jobs per second, and the [72 hour soak](docs/characterization/soak-2026-12-20.md) is the longest run so far.
Guest workloads run as WebAssembly components.

![System context](docs/architecture/01-system-context.drawio.svg)

The [architecture overview](docs/architecture/README.md) indexes all the diagrams and records how the design changed since the first sketch.

The name comes from dispatch scrapyard: a load is tipped in, sorted, and processed in order.
The amber frame is the observability stack, which runs only on a cluster brought up with `DSY_OBS=on`.
[Diagram 05](docs/architecture/05-observability-data-flow.drawio.svg) draws the stack's data flow.

## Worked example

This animation follows one job from submission to completion.

![One job, end to end](docs/animations/media/job-walkthrough.gif)

## Getting started

See [docs/dev-setup.md](docs/dev-setup.md) for the host and the dev shell, and [docs/runbooks](docs/runbooks/README.md) to bring the system up, prove it, triage a failure and tear it down.

## License

Licensed under the [Apache License 2.0](LICENSE).
