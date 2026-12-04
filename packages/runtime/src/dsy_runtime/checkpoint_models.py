"""The models of the checkpoint contract files, the source of their generated schemas."""

import re
from typing import Annotated, Literal

from dsy_jobdoc.models import SHA256_PATTERN
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PositiveInt,
    StrictBool,
    StrictFloat,
    StrictInt,
    StrictStr,
)

# The stderr line of a guest that has written a checkpoint, compact JSON with the keys sorted.
LINE_WORD = "CHECKPOINT"
LINE = re.compile(rf"{LINE_WORD} (\{{.*\}})")
# A path names a file under /ckpt, directly or below a directory of it.
PATH_PATTERN = r"^[A-Za-z0-9._-][A-Za-z0-9._/-]{0,127}$"
TEMP_SUFFIX = ".tmp"
STOP_MARKER = ".stop"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class CheckpointLine(_Model):
    """The JSON after the word CHECKPOINT on one stderr line of a guest."""

    sequence: StrictInt = Field(
        ge=1, description="The position of the checkpoint among those of one attempt, from 1."
    )
    progress: StrictInt | StrictFloat = Field(
        ge=0, le=1, description="The share of the task done at this checkpoint."
    )
    path: str = Field(
        pattern=PATH_PATTERN, description="The file written, relative to the mount /ckpt."
    )
    sha256: Annotated[str, Field(pattern=SHA256_PATTERN)] = Field(
        description="The hex digest of the file's bytes."
    )
    format_version: PositiveInt = Field(
        description="The format of the file, a number the module's build info lists in reads."
    )


class Mount(_Model):
    path: str = Field(pattern="^/[a-z]+$")
    access: Literal["read-write", "read-only"]
    holds: str = Field(min_length=1)


class Mounts(_Model):
    checkpoint: Mount
    resume: Mount


class Interval(_Model):
    file: StrictStr = Field(description="The file of the guest contract that carries the field.")
    field: StrictStr = Field(description="The dotted path of the field in that file.")


class Layout(_Model):
    """layout.yaml: the mounts, names and bounds every lane reads instead of retyping them."""

    mounts: Mounts
    line_word: Literal["CHECKPOINT"]
    temp_suffix: Literal[".tmp"]
    stop_marker: str = Field(pattern=r"^/ckpt/\.stop$")
    stopped_exit_class: Literal["stopped"]
    object_cap_bytes: PositiveInt = Field(
        description="The most one checkpoint file may hold, the checkpoint cap of staging.yaml."
    )
    object_name: str = Field(
        pattern="^[A-Za-z0-9._-]{1,64}$",
        description="The name of every checkpoint reference, whatever the file is called in /ckpt.",
    )
    interval: Interval
    segment: Interval
    sequence_from: Literal[1]
    resume_absent_when_none: StrictBool


# Each contract file with its model and the schema generated from it.
FILES = {
    "line": (CheckpointLine, "contracts/checkpoint/line.schema.json"),
    "meta": (Layout, "contracts/checkpoint/meta.schema.json"),
}
