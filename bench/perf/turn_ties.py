#!/usr/bin/env python3
"""How often two or more updaters open one job in the same block, and how long the first `Open` waits, under the updater's turns
(ADR 0078; `place`, `defer` and `first_part` of lez/updater/src/updater.rs), by simulation: n updaters that read every block and
send nothing else, over many jobs in a row, each finished by the updater that opened it. Prints the table of
docs/guides/operator-guide.md §3.4. No arguments; the draws are seeded, so the output is the same each time."""
import random

WINDOWS, COUNTS, JOBS = (8, 12, 20, 40), (2, 3, 5, 10), 40_000


def first_part(w: int) -> int:
    return 0 if w < 2 else max(1, min(w // 2 + 1, w - 2))


def wait(since: "int | None", w: int, state: int, rng: random.Random) -> int:
    """The blocks an updater waits: `since`, the jobs others finished since its own last one (None: it finished none)."""
    f = first_part(w)
    if since == 0:
        return f + (rng.randrange(1, w - f) if w - f > 1 else 0)
    return (state - since) % f if since is not None and since < f else rng.randrange(f)


def simulate(n: int, w: int, rng: random.Random) -> "tuple[float, float]":
    since: "list[int | None]" = [None] * n
    ties = waited = 0
    for _ in range(JOBS):
        state = rng.getrandbits(64)
        waits = [wait(s, w, state, rng) for s in since]
        first = min(waits)
        openers = [i for i, x in enumerate(waits) if x == first]
        ties += len(openers) > 1
        waited += first
        won = rng.choice(openers)
        since = [0 if i == won else None if s is None else s + 1 for i, s in enumerate(since)]
    return ties / JOBS, waited / JOBS


def table() -> str:
    rng = random.Random(78)
    lines = ["| `W`, blocks | mean wait of the first `Open`, blocks, `n` = " + " / ".join(map(str, COUNTS))
             + " | two or more in that block, `n` = " + " | ".join(map(str, COUNTS)) + " |",
             "|---:|---|" + "---:|" * len(COUNTS)]
    for w in WINDOWS:
        r = [simulate(n, w, rng) for n in COUNTS]
        lines.append(f"| {w} | " + " / ".join(f"{x[1]:.1f}" for x in r) + " | " + " | ".join(f"{x[0]:.2f}" if x[0] >= 0.005 else "< 0.01" if x[0] else "0" for x in r) + " |")
    return "\n".join(lines)


if __name__ == "__main__":
    print(table())
