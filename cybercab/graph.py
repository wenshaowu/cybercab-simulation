from typing import Protocol
from cybercab.types import Node, Edge

class CityGraph(Protocol):
    def nodes(self) -> list[int]: ...
    def coords(self, n: int) -> tuple[float, float]: ...
    def out_edges(self, n: int) -> list[Edge]: ...
    def edge(self, u: int, v: int) -> Edge: ...
    def chargers(self) -> list[int]: ...

class SimpleCityGraph(CityGraph):
    def __init__(self, nodes: list[Node], edges: list[Edge]):
        self._nodes = {n.id: n for n in nodes}
        self._edges = {(e.u, e.v): e for e in edges}
        self._out_edges = {n.id: [] for n in nodes}
        for e in edges:
            self._out_edges[e.u].append(e)
        for u in self._out_edges:
            self._out_edges[u].sort(key=lambda e: e.v)

    # nodes in graph
    def nodes(self) -> list[int]:
        return sorted(self._nodes.keys())

    # get coordinate position
    def coords(self, n: int) -> tuple[float, float]:
        node = self._nodes[n]
        return (node.x, node.y)

    # edges leaving node n, sorted by v
    def out_edges(self, n: int) -> list[Edge]:
        return self._out_edges[n]

    def edge(self, u: int, v: int) -> Edge:
        return self._edges[(u, v)]

    def chargers(self) -> list[int]:
        return sorted(n.id for n in self._nodes.values() if n.kind == "charger")

