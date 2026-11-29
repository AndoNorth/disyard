# The workflow worker service. The context is the one image.sh prepares: requirements.txt, the hash-pinned
# third-party packages, and wheels/, the workspace packages built from the tree.
ARG BASE
FROM ${BASE}
# The pinned base can lag Debian security fixes, so every shipped image takes the current patched packages.
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
ARG DSY_BUILD_ID
COPY requirements.txt /tmp/build/
# The hash-pinned packages install from dists/, mounted rather than copied so its files add no layer, with no network.
RUN --network=none --mount=type=bind,source=dists,target=/tmp/dists \
    pip install --no-cache-dir --no-deps --require-hashes --no-index --find-links /tmp/dists \
    -r /tmp/build/requirements.txt
COPY wheels /tmp/build/wheels
RUN pip install --no-cache-dir --no-deps --no-index /tmp/build/wheels/*.whl && pip check && pip uninstall -y pip && rm -rf /tmp/build
ENV DSY_BUILD_ID=${DSY_BUILD_ID} PYTHONUNBUFFERED=1
USER 65532:65532
ENTRYPOINT ["python", "-m", "dsy_workflow.service"]
