"""The etcd of the fleet: any mapping with get, item assignment, pop and keys.

A plain dict serves tests and local runs; a ``modal.Dict`` serves the fleet.
"""

from __future__ import annotations

from typing import Any, Iterator, MutableMapping

RV_KEY = "__rv__"
EVENT_PREFIX = "__events__/"


class MappingStore:
    def __init__(self, mapping: MutableMapping[str, Any] | None = None):
        self.m = {} if mapping is None else mapping

    def get(self, key: str) -> Any:
        return self.m.get(key)

    def put(self, key: str, value: Any) -> None:
        self.m[key] = value

    def pop(self, key: str) -> Any:
        try:
            return self.m.pop(key)
        except KeyError:
            return None

    def keys(self, prefix: str) -> Iterator[str]:
        return (k for k in sorted(self.m.keys()) if k.startswith(prefix))

    def next_rv(self) -> int:
        rv = int(self.m.get(RV_KEY) or 0) + 1
        self.m[RV_KEY] = rv
        return rv
