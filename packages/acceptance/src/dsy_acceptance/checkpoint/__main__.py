"""`python -m dsy_acceptance.checkpoint select [-k <id>]...` prints the test ids to run, one per
line, and exits 2 with a usage line on an unknown id."""

import sys

from .select import Unknown, select


def main(argv: list[str]) -> int:
    if not argv or argv[0] != "select":
        print("usage: python -m dsy_acceptance.checkpoint select [-k <id>]...", file=sys.stderr)
        return 2
    rest, ids = argv[1:], []
    while rest:
        if rest[0] != "-k" or len(rest) < 2:
            print("usage: checkpoint-e2e [-k <id>]...", file=sys.stderr)
            return 2
        ids.append(rest[1])
        rest = rest[2:]
    try:
        print("\n".join(select(ids)))
    except Unknown as error:
        print(f"usage: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
