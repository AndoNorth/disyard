"""The admission service as `python -m dsy_admission.service` runs it, except that a start goes to
a fake that records the job and answers `started`, or `duplicate` for a job it already recorded, as
Temporal does for a workflow id that exists. CRASH_STEP names where it blocks:

- `claim`: in the start of a job whose row admission has just claimed, before any workflow exists.
- `start_ack`: once the start is recorded, before admission acknowledges the message.
"""

import asyncio
import logging
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import gate  # noqa: E402

STARTS_ENV = "CRASH_STARTS"


async def start(row, accepted):
    gate.reached("claim")
    path = Path(os.environ[STARTS_ENV])
    seen = path.read_text().split() if path.exists() else []
    if row.job_id in seen:
        return "duplicate"
    gate.append(str(path), row.job_id)
    gate.reached("start_ack")
    return "started"


def main() -> None:
    from dsy_admission.service import Config, serve
    from dsy_broker.tenancy import load

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        filename=os.environ.get("CRASH_LOG"),
    )
    config = Config.from_env(os.environ)
    asyncio.run(serve(config, load(config.profile), start=start))


if __name__ == "__main__":
    main()
