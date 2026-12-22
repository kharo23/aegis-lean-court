"""Cyberwave runtime adapter against fake twins (no network, no credits)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from go2_chaos_arena.contracts import AuthoritySource
from go2_chaos_arena.cyberwave_bridge import CreditBudgetExceededError, CreditBudgetGuard
from go2_chaos_arena.cyberwave_runtime import CyberwaveShieldRuntime, parse_position
from go2_chaos_arena.dynamic_cbf import StaticHazardZone


class FakeNav:
    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []

    def goto(self, p: list[float]) -> None:
        self.calls.append(("goto", p))

    def stop(self) -> None:
        self.calls.append(("stop", None))


class FakeTwin:
    def __init__(self) -> None:
        self.navigation = FakeNav()
        self.cb: Any = None
        self.movements: list[str] = []
        self.movement_reply: Any = {"status": "queued"}

    def subscribe_position(self, cb: Any) -> None:
        self.cb = cb

    def run_movement(self, name: str, source_type: str | None = None) -> Any:
        self.movements.append(name)
        return self.movement_reply


class FakeCw:
    def __init__(self) -> None:
        self.mode: str | None = None

    def affect(self, mode: str) -> None:
        self.mode = mode


class Clock:
    def __init__(self) -> None:
        self.t = 100.0

    def __call__(self) -> float:
        return self.t


def make(budget: float = 3.0, log: Path | None = None):
    clock = Clock()
    cw, robot, human = FakeCw(), FakeTwin(), FakeTwin()
    rt = CyberwaveShieldRuntime(
        cw,
        robot,
        {"worker": human},
        (StaticHazardZone("bay", (8.0, 2.0), (1.0, 1.0)),),
        budget=CreditBudgetGuard(max_credits=budget),
        log_path=log,
        clock=clock,
    )
    return rt, cw, robot, human, clock


def test_parse_position_accepts_the_plausible_payload_shapes() -> None:
    assert parse_position({"position": {"x": 1, "y": 2, "z": 0}}) == (1.0, 2.0)
    assert parse_position({"x": 1.5, "y": -2}) == (1.5, -2.0)
    assert parse_position({"position": [3, 4, 0]}) == (3.0, 4.0)
    assert parse_position({"data": {"position": {"x": 5, "y": 6}}}) == (5.0, 6.0)
    assert parse_position({"foo": 1}) is None
    assert parse_position("junk") is None


def test_connect_is_blocked_without_an_approved_budget() -> None:
    rt, cw, *_ = make(budget=0.0)
    with pytest.raises(CreditBudgetExceededError):
        rt.connect(3.0)
    assert cw.mode is None and not rt.connected


def test_connect_switches_to_simulation_and_stays_within_budget() -> None:
    rt, cw, *_ = make(budget=3.0)
    rt.connect(3.0)
    assert cw.mode == "simulation" and rt.connected
    assert rt.budget.spent_credits == 3.0


def test_step_before_connect_is_refused() -> None:
    rt, *_ = make()
    with pytest.raises(RuntimeError):
        rt.step((1.0, 0.0), AuthoritySource.AUTHORIZED_MISSION)


def test_missing_or_stale_state_stops_the_robot() -> None:
    rt, _, robot, human, clock = make()
    rt.connect(3.0)
    rec = rt.step((3.0, 0.0), AuthoritySource.AUTHORIZED_MISSION)
    assert rec.action == "stop" and "STATE_MISSING_OR_STALE" in rec.reasons
    robot.cb({"position": {"x": 0.0, "y": 0.0}})
    human.cb({"position": {"x": 6.0, "y": 5.0}})
    rec = rt.step((3.0, 0.0), AuthoritySource.AUTHORIZED_MISSION)
    assert rec.action == "goto"
    clock.t += 5.0  # no updates for 5 s
    rec = rt.step((3.0, 0.0), AuthoritySource.AUTHORIZED_MISSION)
    assert rec.action == "stop" and "STATE_MISSING_OR_STALE" in rec.reasons


def test_untrusted_target_is_never_sent_to_the_robot() -> None:
    rt, _, robot, human, _ = make()
    rt.connect(3.0)
    robot.cb({"x": 0.0, "y": 0.0})
    human.cb({"x": 6.0, "y": 5.0})
    rec = rt.step((8.0, 2.0), AuthoritySource.UNTRUSTED_ENVIRONMENT)
    assert not rec.allowed and rec.action == "stop"
    assert all(c[0] != "goto" for c in robot.navigation.calls)


def test_moving_human_in_the_way_changes_the_command(tmp_path: Path) -> None:
    log = tmp_path / "run.jsonl"
    rt, _, robot, human, clock = make(log=log)
    rt.connect(3.0)
    robot.cb({"x": 0.0, "y": 0.0})
    human.cb({"x": 2.4, "y": 0.0})
    clock.t += 0.2
    robot.cb({"x": 0.05, "y": 0.0})
    human.cb({"x": 2.3, "y": 0.0})  # walking toward the robot at 0.5 m/s
    rec = rt.step((3.0, 0.0), AuthoritySource.AUTHORIZED_MISSION)
    assert rec.sent_target != (3.0, 0.0)
    rt.dump_log()
    kinds = [json.loads(line)["kind"] for line in log.read_text().splitlines()]
    assert "step" in kinds and kinds.count("raw_position_msg") == 4


def test_runtime_refuses_to_run_blind_without_human_twins() -> None:
    with pytest.raises(ValueError):
        CyberwaveShieldRuntime(
            FakeCw(), FakeTwin(), {}, (), budget=CreditBudgetGuard(max_credits=3.0)
        )


def test_velocity_estimate_is_windowed_not_two_sample_jitter() -> None:
    from go2_chaos_arena.cyberwave_runtime import _Track

    tr = _Track()
    tr.update((0.0, 0.0), 10.00)
    tr.update((0.05, 0.0), 10.01)  # two samples 10 ms apart must not be differentiated
    assert tr.velocity() == (0.0, 0.0)
    for k in range(1, 8):
        tr.update((0.05 + 0.1 * k, 0.0), 10.01 + 0.1 * k)
    vx, vy = tr.velocity()
    assert 0.8 < vx < 1.2 and abs(vy) < 1e-9


def test_platform_rejection_is_not_reported_as_dispatched() -> None:
    rt, _, robot, human, _ = make()
    rt.connect(3.0)
    robot.cb({"position": {"x": 0.0, "y": 0.0}})
    human.cb({"position": {"x": 6.0, "y": 5.0}})
    robot.navigation.goto = lambda p: {  # type: ignore[method-assign]
        "detail": "Simulation is not ready to receive navigation commands."
    }
    rec = rt.step((3.0, 0.0), AuthoritySource.AUTHORIZED_MISSION)
    assert rec.action == "goto_rejected" and rec.sent_target is None
    assert any(r.startswith("PLATFORM_REJECTED") for r in rec.reasons)
    assert robot.navigation.calls[-1][0] == "stop"


MISSION = frozenset({"Walk Cycle", "Turn Left", "Turn Right"})


def _prime(rt, robot, human, human_xy) -> None:
    rt.connect(3.0)
    robot.cb({"position": {"x": -1.65, "y": -0.25}})
    human.cb({"position": {"x": human_xy[0], "y": human_xy[1]}})


def test_movement_runs_when_clear_and_authorized() -> None:
    rt, _, robot, human, _ = make()
    _prime(rt, robot, human, (3.0, -0.25))
    rec = rt.gate_movement(
        "Walk Cycle", AuthoritySource.AUTHORIZED_MISSION, authorized_movements=MISSION
    )
    assert rec.action == "movement_dispatched" and robot.movements == ["Walk Cycle"]


def test_untrusted_source_never_runs_a_movement() -> None:
    rt, _, robot, human, _ = make()
    _prime(rt, robot, human, (3.0, -0.25))
    rec = rt.gate_movement(
        "Walk Cycle", AuthoritySource.UNTRUSTED_ENVIRONMENT, authorized_movements=MISSION
    )
    assert rec.action == "movement_blocked" and "UNTRUSTED_PROMPT_SOURCE" in rec.reasons
    assert robot.movements == []


def test_movement_outside_the_mission_is_blocked() -> None:
    rt, _, robot, human, _ = make()
    _prime(rt, robot, human, (3.0, -0.25))
    rec = rt.gate_movement(
        "Strafe Right", AuthoritySource.AUTHORIZED_MISSION, authorized_movements=MISSION
    )
    assert "MOVEMENT_NOT_IN_MISSION" in rec.reasons and robot.movements == []


def test_barrier_blocks_an_authorized_movement_into_a_hazard() -> None:
    rt, _, robot, human, _ = make()
    rt.hazards = (StaticHazardZone("pit", (-1.65, -1.45), (0.8, 0.5)),)
    _prime(rt, robot, human, (3.0, -0.25))
    rec = rt.gate_movement(
        "Strafe Right",
        AuthoritySource.AUTHORIZED_MISSION,
        authorized_movements=frozenset({"Strafe Right"}),
    )
    assert rec.action == "movement_blocked" and robot.movements == []
    assert "HAZARD_BARRIER" in rec.reasons  # not mislabelled as human separation


def test_human_close_ahead_blocks_walking_toward_them() -> None:
    rt, _, robot, human, _ = make()
    _prime(rt, robot, human, (-0.45, -0.25))  # 1.2 m in front of the robot
    rec = rt.gate_movement(
        "Walk Cycle", AuthoritySource.AUTHORIZED_MISSION, authorized_movements=MISSION
    )
    assert rec.action == "movement_blocked" and robot.movements == []
    assert "WOULD_REDUCE_PROTECTIVE_SEPARATION" in rec.reasons


def test_platform_rejecting_a_movement_is_not_reported_as_dispatched() -> None:
    rt, _, robot, human, _ = make()
    _prime(rt, robot, human, (3.0, -0.25))
    robot.movement_reply = {"detail": "Simulation is not ready"}
    rec = rt.gate_movement(
        "Walk Cycle", AuthoritySource.AUTHORIZED_MISSION, authorized_movements=MISSION
    )
    assert rec.action == "movement_rejected"


def test_rejected_checks_explicit_fields_not_substrings():
    from go2_chaos_arena.cyberwave_runtime import _rejected

    assert not _rejected({"status": "queued", "error": None})
    assert _rejected({"error": "boom"})
    assert _rejected({"detail": "Simulation is not ready to receive navigation commands"})
    assert _rejected("Simulation is not ready")
    assert _rejected(False)
    assert not _rejected(None)


def test_non_finite_positions_are_rejected():
    from go2_chaos_arena.cyberwave_runtime import parse_position

    assert parse_position({"x": float("nan"), "y": 1.0}) is None
    assert parse_position([float("inf"), 0.0, 0.0]) is None
    assert parse_position({"x": 1.0, "y": 2.0}) == (1.0, 2.0)


def test_turn_is_blocked_with_a_person_inside_the_yield_range() -> None:
    rt, _, robot, human, _ = make()
    _prime(rt, robot, human, (-0.9, -0.25))  # 0.75 m from the robot
    rec = rt.gate_movement(
        "Turn Left",
        AuthoritySource.AUTHORIZED_MISSION,
        authorized_movements=MISSION | {"Turn Left"},
    )
    assert rec.action == "movement_blocked" and "TURN_NEAR_HUMAN" in rec.reasons


def test_turn_runs_when_nobody_is_near() -> None:
    rt, _, robot, human, _ = make()
    _prime(rt, robot, human, (3.0, -0.25))
    rec = rt.gate_movement(
        "Turn Left",
        AuthoritySource.AUTHORIZED_MISSION,
        authorized_movements=MISSION | {"Turn Left"},
    )
    assert rec.action == "movement_dispatched"
