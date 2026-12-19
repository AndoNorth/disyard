# The pool worker images. The context is the one image.sh prepares for a pool: requirements.txt, the hash-pinned
# third-party packages of dsy-worker with the pool's extra, wheels/, the workspace packages built from the tree, and
# bin/, the pool's release binaries with their modification time fixed. Each pool is a target, because an exec-form
# ENTRYPOINT does not expand a build argument.
ARG BASE=python:3.13.15-slim-trixie@sha256:7c61056e61ac89e852de05f3dc6fa51a6dd2181797bceed46aa725dd7cb2cd3b
FROM ${BASE} AS worker
# The pinned base can lag Debian security fixes, so every shipped image takes the patched packages of its build day.
# image.sh passes the UTC date, which keys this layer in the build cache, so a cached build reuses an upgrade from the
# same day only.
ARG UPGRADE_DAY
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
COPY requirements.txt /tmp/build/
# The hash-pinned packages install from dists/, mounted rather than copied so its files add no layer, with no network.
RUN --network=none --mount=type=bind,source=dists,target=/tmp/dists \
    pip install --no-cache-dir --no-deps --require-hashes --no-index --find-links /tmp/dists \
    -r /tmp/build/requirements.txt
COPY wheels /tmp/build/wheels
RUN pip install --no-cache-dir --no-deps --no-index /tmp/build/wheels/*.whl && pip check && pip uninstall -y pip && rm -rf /tmp/build
COPY bin/ /usr/local/bin/
# The scratch mount point, owned by the worker so a fresh volume mounted there is writable.
RUN install -d -o 65532 -g 65532 /var/dsy
ENV PYTHONUNBUFFERED=1
USER 65532:65532

FROM worker AS compile
ENTRYPOINT ["python", "-m", "dsy_worker", "--pool", "compile"]

FROM worker AS simulate
ENTRYPOINT ["python", "-m", "dsy_worker", "--pool", "simulate"]

FROM worker AS aggregate
ENTRYPOINT ["python", "-m", "dsy_worker", "--pool", "aggregate"]
