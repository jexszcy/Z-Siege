"""Dijkstra flow field: one search from the player serves every zombie."""

import heapq

Cell = tuple[int, int]


def neighbours(cell: Cell, cols: int, rows: int):
    x, y = cell
    for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
        if 0 <= nx < cols and 0 <= ny < rows:
            yield nx, ny


def flow_field(goal: Cell, cols: int, rows: int, walls: set[Cell], extra: dict[Cell, float]) -> dict[Cell, float]:
    """Cost from every reachable cell to goal. extra = penalty for entering a cell (barricades)."""
    cost = {goal: 0.0}
    queue = [(0.0, goal)]
    while queue:
        total, cell = heapq.heappop(queue)
        if total > cost[cell]:
            continue
        step = total + 1.0 + extra.get(cell, 0.0)  # moving from a neighbour into cell
        for nxt in neighbours(cell, cols, rows):
            if nxt not in walls and step < cost.get(nxt, float("inf")):
                cost[nxt] = step
                heapq.heappush(queue, (step, nxt))
    return cost
