# The dispatch and control API. The context is the one image.sh prepares: requirements.txt, the hash-pinned third-party
# packages other than python-qpid-proton, build-requirements.txt, proton.txt, the hash-pinned sdist of python-qpid-proton, dists/, the files of
# both, and wheels/, the workspace packages built from the tree.
ARG BASE=python:3.13.15-slim-trixie@sha256:7c61056e61ac89e852de05f3dc6fa51a6dd2181797bceed46aa725dd7cb2cd3b

# python-qpid-proton publishes no Linux wheel, so this stage builds one from the sdist that uv.lock pins, checked by its
# hash, and only the wheel reaches the service image, which has no compiler. The build tools come from the network,
# then the build runs with none, without build isolation, over the cffi of the hash-pinned packages.
FROM ${BASE} AS proton
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev && rm -rf /var/lib/apt/lists/*
COPY build-requirements.txt requirements.txt proton.txt /tmp/build/
RUN pip install --no-cache-dir --no-deps --require-hashes -r /tmp/build/build-requirements.txt
RUN --network=none --mount=type=bind,source=dists,target=/tmp/dists \
    pip install --no-cache-dir --no-deps --require-hashes --no-index --find-links /tmp/dists \
    -r /tmp/build/requirements.txt \
    && pip wheel --no-cache-dir --no-deps --require-hashes --no-index --find-links /tmp/dists \
    --no-build-isolation --no-binary python-qpid-proton -w /wheels -r /tmp/build/proton.txt

FROM ${BASE}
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
COPY --from=proton /wheels /tmp/build/proton
COPY wheels /tmp/build/wheels
RUN pip install --no-cache-dir --no-deps --no-index /tmp/build/proton/*.whl /tmp/build/wheels/*.whl && pip check \
    && pip uninstall -y pip && rm -rf /tmp/build
ENV PYTHONUNBUFFERED=1
USER 65532:65532
ENTRYPOINT ["python", "-m", "dsy_dispatchapi.service"]
