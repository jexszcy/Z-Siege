"""Dijkstra flow field: one search from the player serves every zombie."""

import heapq
from collections.abc import Iterator

Cell = tuple[int, int]


def neighbours(cell: Cell, cols: int, rows: int):
    x, y = cell
    for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
        if 0 <= nx < cols and 0 <= ny < rows:
            yield nx, ny


def flow_search(goal: Cell, cols: int, rows: int, walls: set[Cell], extra: dict[Cell, float],
                chunk: int = 700, also: tuple = (), reach: float = float("inf")) -> Iterator[dict[Cell, float] | None]:
    """Search a slice per step so a big map never stalls one frame.

    Yields None while working, then the finished cost from every reachable cell to goal.
    extra = penalty for entering a cell (barricades). also = more goals: the cost is to the nearest.
    """
    cost = {cell: 0.0 for cell in (goal, *also)}
    queue = sorted((0.0, cell) for cell in cost)
    done = 0
    known, far = cost.get, float("inf")
    while queue:
        total, cell = heapq.heappop(queue)
        if total > reach:
            break  # farther than anyone needs to find a way from
        if total > cost[cell]:
            continue
        step = total + 1.0 + extra.get(cell, 0.0)  # moving from a neighbour into cell
        x, y = cell
        for nxt in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):  # spelt out: the hot loop
            if step < known(nxt, far) and nxt not in walls and 0 <= nxt[0] < cols and 0 <= nxt[1] < rows:
                cost[nxt] = step
                heapq.heappush(queue, (step, nxt))
        done += 1
        if done % chunk == 0:
            yield None
    yield cost


def flow_field(goal: Cell, cols: int, rows: int, walls: set[Cell], extra: dict[Cell, float]) -> dict[Cell, float]:
    """The whole search at once (map generation and tests)."""
    return next(result for result in flow_search(goal, cols, rows, walls, extra) if result is not None)
