"""Subset-sum: which open PO lines add up to one bundled invoice line?

POs have at most ~20 lines, so an exact search is cheap. We look for up to two solutions:
one solution -> the bundle is explained; two -> ambiguous (a human decides); none -> unmatched.
Depth-first search over values sorted largest-first, pruned when the remaining values can't reach
the target. Worst case 2^n, typical case a few dozen steps.
"""
from __future__ import annotations

from decimal import Decimal


def find_subsets(items: list[tuple[int, Decimal]], target: Decimal, tol: Decimal, limit: int = 2,
                 max_items: int = 20) -> list[list[int]]:
    items = [(k, v) for k, v in items if v > 0][:max_items]
    items.sort(key=lambda kv: kv[1], reverse=True)
    suffix = [Decimal(0)] * (len(items) + 1)
    for i in range(len(items) - 1, -1, -1):
        suffix[i] = suffix[i + 1] + items[i][1]
    solutions: list[list[int]] = []

    def dfs(i: int, chosen: list[int], total: Decimal) -> None:
        if len(solutions) >= limit:
            return
        if chosen and abs(total - target) <= tol:
            solutions.append(sorted(chosen))
            return
        if i == len(items) or total + suffix[i] < target - tol or total > target + tol:
            return
        key, value = items[i]
        dfs(i + 1, chosen + [key], total + value)   # take it
        dfs(i + 1, chosen, total)                   # skip it

    dfs(0, [], Decimal(0))
    return solutions
