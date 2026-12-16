"""Shared fixtures: a small world with one RTA, RSUs and vehicles, and a controllable clock."""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field

import pytest

from psoosc.pseudonym import LedgerDirectory, LocalRegistry
from psoosc.rsu import RSU
from psoosc.rta import RTA, make_system
from psoosc.vehicle import Vehicle

T0 = 1_765_000_000_000  # fixed "now" in unix ms


class FakeClock:
    def __init__(self, t: int = T0):
        self.t = t

    def __call__(self) -> int:
        return self.t


@dataclass
class World:
    rta: RTA
    registry: LocalRegistry
    directory: LedgerDirectory  # the vehicles' view of the ledger
    clock: FakeClock
    rsus: dict = field(default_factory=dict)
    vehicles: list = field(default_factory=list)

    @property
    def params(self):
        return self.rta.params

    def add_rsu(self, mode="faithful", us4_variant="literal", ID=None) -> RSU:
        ID = ID or secrets.token_bytes(16)
        d = LedgerDirectory(self.registry, self.rta)  # each RSU has its own ledger view and cache
        rsu = RSU(ID, self.params, d, mode=mode, clock=self.clock, us4_variant=us4_variant)
        rsu.finish_registration(self.rta.register_rsu(rsu.make_request()))
        self.rsus[ID] = rsu
        return rsu

    def add_vehicle(self, mode="faithful") -> Vehicle:
        v = Vehicle(secrets.token_bytes(16), self.params, self.directory, mode=mode, clock=self.clock)
        v.finish_registration(self.rta.register_vehicle(v.make_request()))
        self.vehicles.append(v)
        return v

    def msg(self) -> bytes:
        return secrets.token_bytes(self.params.msg_len)


@pytest.fixture
def world() -> World:
    clock = FakeClock()
    rta, registry, d = make_system(clock=clock)
    return World(rta=rta, registry=registry, directory=d, clock=clock)


def make_batch(world: World, rsu: RSU, n: int, n_vehicles: int = 5, mode="faithful"):
    """n ciphertexts to ``rsu`` from up to n_vehicles vehicles (round robin), with distinct Ts."""
    vs = [world.add_vehicle(mode) for _ in range(min(n, n_vehicles))]
    msgs, cts = [], []
    for i in range(n):
        m = world.msg()
        msgs.append(m)
        cts.append(vs[i % len(vs)].signcrypt(m, rsu.ID_rsu, Ts=world.clock() - i))
    return msgs, cts
