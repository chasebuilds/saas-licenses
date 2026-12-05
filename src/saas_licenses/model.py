"""Plain data types for the input schema."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

BILLING_CYCLES = ("monthly", "annual")
STATUSES = ("active", "terminated")


@dataclass(frozen=True)
class Tier:
    name: str
    price: Decimal  # list price per seat per month
    features: frozenset[str]


@dataclass(frozen=True)
class App:
    id: str
    name: str
    vendor: str
    category: str
    billing: str
    renewal_date: date
    notice_days: int
    tiers: tuple[Tier, ...]
    true_down: bool | None = None  # None: use the policy default

    def tier(self, name: str) -> Tier:
        for t in self.tiers:
            if t.name == name:
                return t
        raise KeyError(f"{self.id}: no tier {name!r}")

    def has_tier(self, name: str) -> bool:
        return any(t.name == name for t in self.tiers)


@dataclass(frozen=True)
class Contract:
    app: str
    tier: str
    seats: int
    unit_price: Decimal  # per seat per month
    start: date
    end: date  # last day of the current term
    auto_renew: bool


@dataclass(frozen=True)
class Assignment:
    app: str
    user: str
    tier: str
    assigned: date


@dataclass(frozen=True)
class Activity:
    app: str
    user: str
    last_active: date
    actions: int | None = None
    features: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Person:
    user: str
    department: str
    status: str
    termination_date: date | None
    manager: str


@dataclass(frozen=True)
class Policy:
    org_name: str = "Your organization"
    as_of: date | None = None
    inactive_days: int = 90
    buffer_pct: Decimal = Decimal("10")
    annual_true_down: bool = False
    lookahead_days: int = 90
    urgent_days: int = 14
    horizon_days: int = 365
    ignore_features: frozenset[str] = frozenset()
    ignore_by_app: dict[str, frozenset[str]] = field(default_factory=dict)

    def true_down(self, app: App) -> bool:
        return self.annual_true_down if app.true_down is None else app.true_down

    def ignored(self, app_id: str) -> frozenset[str]:
        return self.ignore_features | self.ignore_by_app.get(app_id, frozenset())


@dataclass
class Dataset:
    apps: dict[str, App]
    contracts: dict[tuple[str, str], Contract]
    assignments: list[Assignment]
    activity: dict[tuple[str, str], Activity]
    roster: dict[str, Person]
    policy: Policy = field(default_factory=Policy)
    warnings: list[str] = field(default_factory=list)

    def contract(self, app: str, tier: str) -> Contract | None:
        return self.contracts.get((app, tier))

    def unit_price(self, app: str, tier: str) -> Decimal:
        c = self.contract(app, tier)
        return c.unit_price if c else self.apps[app].tier(tier).price
