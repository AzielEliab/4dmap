"""Reverse dependency DAG. Cycles refused. Diamond shared downstream once.

Author: Aziel Eliab only.
"""

from __future__ import annotations

from collections import defaultdict, deque
from typing import Any

from ..card import CardError


class DependencyDAG:
    def __init__(self) -> None:
        self.edges: dict[str, set[str]] = defaultdict(set)  # input -> outputs
        self.rev: dict[str, set[str]] = defaultdict(set)

    def add(self, src: str, dst: str) -> None:
        if src == dst:
            raise CardError("DAG_CYCLE", "self-cycle refused")
        self.edges[src].add(dst)
        self.rev[dst].add(src)
        if self._has_cycle():
            self.edges[src].discard(dst)
            self.rev[dst].discard(src)
            raise CardError("DAG_CYCLE", "cycle injection refused; no baseline mutation")

    def _nodes(self) -> set[str]:
        nodes = set(self.edges) | set(self.rev)
        for vals in self.edges.values():
            nodes |= vals
        return nodes

    def _has_cycle(self) -> bool:
        try:
            self.topo()
            return False
        except CardError:
            return True

    def topo(self, subset: set[str] | None = None) -> list[str]:
        nodes = subset or self._nodes()
        indeg = {n: 0 for n in nodes}
        for src, dsts in self.edges.items():
            if src not in nodes:
                continue
            for dst in dsts:
                if dst in nodes:
                    indeg[dst] = indeg.get(dst, 0) + 1
                    indeg.setdefault(src, indeg.get(src, 0))
        q = deque(sorted(n for n, d in indeg.items() if d == 0))
        order = []
        while q:
            n = q.popleft()
            order.append(n)
            for dst in sorted(self.edges.get(n, ())):
                if dst not in indeg:
                    continue
                indeg[dst] -= 1
                if indeg[dst] == 0:
                    q.append(dst)
        if len(order) != len(indeg):
            raise CardError("DAG_CYCLE", "cycle refused")
        return order

    def reachable_from(self, seeds: list[str]) -> list[str]:
        seen: set[str] = set()
        stack = list(seeds)
        while stack:
            node = stack.pop()
            if node in seen:
                continue
            seen.add(node)
            stack.extend(self.edges.get(node, ()))
        return self.topo(seen)

    def as_dict(self) -> dict[str, Any]:
        return {"edges": {k: sorted(v) for k, v in self.edges.items()}, "acyclic": not self._has_cycle()}
