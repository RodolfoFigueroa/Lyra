"""Byte-budgeted LRU of complete, execution-owned values."""

from collections import OrderedDict
from collections.abc import Mapping
from sys import getsizeof
from typing import TypeVar

import pandas as pd
from geopandas.array import GeometryDtype
from shapely import get_coordinate_dimension, get_num_coordinates

Payload = TypeVar("Payload")
_ENTRY_OVERHEAD = getsizeof(OrderedDict.fromkeys([""])) - getsizeof(OrderedDict())


def _size(value: object, seen: set[int]) -> int:
    """Return estimated reachable storage once per object within a memo entry."""
    if id(value) in seen:
        return 0
    seen.add(id(value))
    size = getsizeof(value)
    if isinstance(value, pd.DataFrame):
        # pandas.__sizeof__ includes deep column and index usage. Geometry
        # arrays count pointers, so also estimate their native coordinates.
        for name, dtype in value.dtypes.items():
            if isinstance(dtype, GeometryDtype):
                geometries = value[name].array
                coordinates = get_num_coordinates(geometries)
                dimensions = get_coordinate_dimension(geometries)
                size += int((coordinates * dimensions).sum()) * 8
        return size + _size(value.attrs, seen) + getsizeof(value.columns)
    if isinstance(value, Mapping):
        return size + sum(
            _size(key, seen) + _size(item, seen) for key, item in value.items()
        )
    if isinstance(value, (tuple, list, set, frozenset)):
        return size + sum(_size(item, seen) for item in value)
    if hasattr(value, "__dict__") and not isinstance(value, type):
        return size + _size(vars(value), seen)
    return size


class SessionMemo:
    """Own validated immutable payloads until eviction or session close."""

    def __init__(self, budget: int) -> None:
        """Start with no charged entries."""
        self.budget = budget
        self.used = 0
        self._entries: OrderedDict[str, tuple[int, object]] = OrderedDict()

    def get(self, key: str, kind: type[Payload]) -> Payload | None:
        """Return a borrowed private payload and refresh its recency on a hit."""
        entry = self._entries.get(key)
        if entry is None or not isinstance(entry[1], kind):
            return None
        self._entries.move_to_end(key)
        return entry[1]

    def put(self, key: str, value: object) -> None:
        """Admit a new immutable unit if it fits after oldest-first eviction."""
        if not self.budget or key in self._entries:
            return
        # Include the ordered mapping node and the (charge, payload) pair.
        charge = _ENTRY_OVERHEAD + _size((0, key, value), set())
        if charge > self.budget:
            return
        while self.used + charge > self.budget:
            _, (released, _) = self._entries.popitem(last=False)
            self.used -= released
        self._entries[key] = (charge, value)
        self.used += charge

    def clear(self) -> None:
        """Release every retained value and its charge."""
        self._entries.clear()
        self.used = 0
