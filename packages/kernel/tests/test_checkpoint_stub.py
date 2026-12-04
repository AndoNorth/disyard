"""Until lane G delivers the guest side of the checkpoint contract, each name says who owns it."""

import pytest
from dsy_kernel import checkpoint

CALLS = {
    "write_checkpoint": ("/ckpt", "checkpoint.bin", b"state", 1, 0.5, 1),
    "resume_file": ("/resume", "checkpoint.bin"),
    "stop_requested": ("/ckpt/.stop",),
}


def test_every_name_of_the_module_is_called_here():
    assert set(CALLS) == set(checkpoint.STUBBED)


@pytest.mark.parametrize("name", CALLS)
def test_a_stub_raises_and_names_lane_g(name):
    with pytest.raises(NotImplementedError, match="not implemented: owned by lane G"):
        getattr(checkpoint, name)(*CALLS[name])
