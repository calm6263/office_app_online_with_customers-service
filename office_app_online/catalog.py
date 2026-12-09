"""Live, database-backed service catalogue exposed through read-only mappings.

The rest of the app keeps using PUBLIC_SERVICES, SERVICES_BY_NAME, SERVICE_GROUPS, ...;
they now read the catalogue the admin edits. The loader is registered by the app.
"""

from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class ServiceView:
    slug: str
    name: str
    description: str
    icon: str
    translation: bool
    kind: str
    price: int
    unit: str
    group: str


_loader = None


def configure(loader):
    global _loader
    _loader = loader


def current():
    return _loader()


class _Live(Mapping):
    def __init__(self, key):
        self._key = key

    def _data(self):
        return current()[self._key]

    def __getitem__(self, item):
        return self._data()[item]

    def __iter__(self):
        return iter(self._data())

    def __len__(self):
        return len(self._data())

    def __repr__(self):
        return f"<live catalogue {self._key}>"


PUBLIC_SERVICES = _Live("services")          # slug -> ServiceView, active only
SERVICES_BY_NAME = _Live("all_by_name")      # arabic name -> ServiceView, incl. inactive (history)
ACTIVE_SERVICES_BY_NAME = _Live("by_name")   # arabic name -> ServiceView, active only (new orders)
SERVICE_GROUPS = _Live("groups")             # key -> (arabic label, tuple of active slugs)
SERVICE_PRICES = _Live("prices")             # slug -> (price, unit)
SERVICE_KIND = _Live("kinds")                # arabic name -> kind
