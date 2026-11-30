"""What the tool reads from the API after it acts, written to the ledger as `observation` lines."""

from datetime import datetime

from .ledger import LedgerWriter
from .models import ObservationLine
from .reconcile import Reads


def observe_batch(
    reads: Reads, writer: LedgerWriter, run_id: str, ts: datetime, tenant: str, batch_key: str
) -> ObservationLine | None:
    """Reads the counts per status of a batch and appends them. None when the batch is unknown."""
    batch = reads.batch(tenant, batch_key)
    if batch is None:
        return None
    line = ObservationLine(
        kind="observation", ts=ts, run_id=run_id, name="batch", tenant=tenant,
        batch_key=batch_key, value=batch["counts"],
    )  # fmt: skip
    writer.append(line)
    return line
