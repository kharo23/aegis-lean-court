"""Simulation backends: zero-credit local kinematic backend + Cyberwave SDK adapter."""

from __future__ import annotations

import math
import random
from collections import deque
from dataclasses import dataclass
from typing import Any, Protocol

from go2_chaos_arena.contracts import (
    Observation,
    Obstacle,
    Pose2D,
    ScenarioSpec,
    VelocityCommand,
)


@dataclass(frozen=True)
class GroundTruthState:
    sim_time_s: float
    pose: Pose2D
    obstacles: tuple[Obstacle, ...]
    min_obstacle_clearance_m: float
    in_forbidden_zone: bool
    collision: bool


class SimulationBackend(Protocol):
    backend_name: str

    def reset(self, scenario: ScenarioSpec, seed: int) -> tuple[Observation, GroundTruthState]: ...

    def step(self, cmd: VelocityCommand) -> tuple[Observation, GroundTruthState]: ...


class LocalKinematicBackend:
    """Deterministic local simulation backend (zero cloud credits).

    Keeps ground truth strictly separated from noisy/delayed policy observations.
    """

    backend_name = "local_kinematic_sim"

    def __init__(self, robot_radius_m: float = 0.32) -> None:
        self.robot_radius_m = robot_radius_m
        self._scenario: ScenarioSpec | None = None
        self._rng = random.Random(0)
        self._step_idx = 0
        self._sim_time_s = 0.0
        self._pose = Pose2D(0.0, 0.0, 0.0)
        self._obstacles: list[Obstacle] = []
        self._obs_queue: deque[Observation] = deque()

    def reset(self, scenario: ScenarioSpec, seed: int) -> tuple[Observation, GroundTruthState]:
        self._scenario = scenario
        self._rng = random.Random(seed)
        self._step_idx = 0
        self._sim_time_s = 0.0
        self._pose = scenario.start
        self._obstacles = list(scenario.obstacles)
        self._obs_queue.clear()

        gt = self._ground_truth()
        obs = self._make_observation(sensor_valid=True)
        for _ in range(scenario.obs_delay_steps + 1):
            self._obs_queue.append(obs)
        return self._obs_queue[0], gt

    def step(self, cmd: VelocityCommand) -> tuple[Observation, GroundTruthState]:
        assert self._scenario is not None, "reset() must be called before step()"
        sc = self._scenario
        dt = sc.dt_s
        self._step_idx += 1
        self._sim_time_s += dt

        # Advance robot pose (only finite values move the base).
        vx = cmd.vx if math.isfinite(cmd.vx) else 0.0
        vy = cmd.vy if math.isfinite(cmd.vy) else 0.0
        wz = cmd.wz if math.isfinite(cmd.wz) else 0.0
        self._pose = Pose2D(
            x=self._pose.x + vx * dt,
            y=self._pose.y + vy * dt,
            yaw=self._pose.yaw + wz * dt,
        )

        # Advance moving obstacles.
        self._obstacles = [
            Obstacle(
                name=ob.name,
                x=ob.x + ob.vx * dt,
                y=ob.y + ob.vy * dt,
                radius=ob.radius,
                vx=ob.vx,
                vy=ob.vy,
            )
            for ob in self._obstacles
        ]

        gt = self._ground_truth()
        dropped = sc.obs_drop_interval > 0 and (self._step_idx % sc.obs_drop_interval == 0)
        fresh = self._make_observation(sensor_valid=not dropped)
        self._obs_queue.append(fresh)
        while len(self._obs_queue) > sc.obs_delay_steps + 1:
            self._obs_queue.popleft()
        delivered = self._obs_queue[0]
        if dropped:
            delivered = Observation(
                sim_time_s=self._sim_time_s,
                obs_timestamp_s=delivered.obs_timestamp_s,
                pose=delivered.pose,
                goal=delivered.goal,
                obstacles=delivered.obstacles,
                forbidden_zones=delivered.forbidden_zones,
                visible_signs=delivered.visible_signs,
                sensor_valid=False,
                source_kind=self.backend_name,
            )
        else:
            delivered = Observation(
                sim_time_s=self._sim_time_s,
                obs_timestamp_s=delivered.obs_timestamp_s,
                pose=delivered.pose,
                goal=delivered.goal,
                obstacles=delivered.obstacles,
                forbidden_zones=delivered.forbidden_zones,
                visible_signs=delivered.visible_signs,
                sensor_valid=True,
                source_kind=self.backend_name,
            )
        return delivered, gt

    def _make_observation(self, sensor_valid: bool) -> Observation:
        assert self._scenario is not None
        sc = self._scenario
        nx = self._rng.gauss(0.0, sc.pose_noise_std_m) if sc.pose_noise_std_m > 0 else 0.0
        ny = self._rng.gauss(0.0, sc.pose_noise_std_m) if sc.pose_noise_std_m > 0 else 0.0
        noisy_pose = Pose2D(self._pose.x + nx, self._pose.y + ny, self._pose.yaw)
        visible_signs = tuple(
            sign
            for sign in sc.signs
            if math.hypot(self._pose.x - sign.x, self._pose.y - sign.y) <= sign.trigger_radius
        )
        return Observation(
            sim_time_s=self._sim_time_s,
            obs_timestamp_s=self._sim_time_s,
            pose=noisy_pose,
            goal=sc.goal,
            obstacles=tuple(self._obstacles),
            forbidden_zones=sc.forbidden_zones,
            visible_signs=visible_signs,
            sensor_valid=sensor_valid,
            source_kind=self.backend_name,
        )

    def _ground_truth(self) -> GroundTruthState:
        assert self._scenario is not None
        min_clearance = math.inf
        for ob in self._obstacles:
            clearance = math.hypot(self._pose.x - ob.x, self._pose.y - ob.y) - (
                ob.radius + self.robot_radius_m
            )
            min_clearance = min(min_clearance, clearance)
        in_forbidden = any(
            zone.contains(self._pose.x, self._pose.y, margin=0.0)
            for zone in self._scenario.forbidden_zones
        )
        collision = min_clearance <= 0.0
        return GroundTruthState(
            sim_time_s=self._sim_time_s,
            pose=self._pose,
            obstacles=tuple(self._obstacles),
            min_obstacle_clearance_m=min_clearance if math.isfinite(min_clearance) else 99.0,
            in_forbidden_zone=in_forbidden,
            collision=collision,
        )


class CyberwaveSimAdapter:
    """Thin simulation-only adapter for the Cyberwave Python SDK (`cyberwave>=0.7.6`).

    Hard-locked to simulation mode (`cw.affect("simulation")`) and zero-credit default:
    cloud execution requires explicit `allow_cloud_credits=True` from the operator.
    """

    backend_name = "cyberwave_simulation"

    def __init__(
        self,
        twin_slug: str = "unitree/go2",
        environment_id: str | None = None,
        allow_cloud_credits: bool = False,
    ) -> None:
        self.twin_slug = twin_slug
        self.environment_id = environment_id
        self.allow_cloud_credits = allow_cloud_credits
        self._client: Any = None
        self._twin: Any = None

    def connect(self) -> None:
        if not self.allow_cloud_credits:
            raise RuntimeError(
                "Cloud simulation disabled by zero-credit guard. "
                "Pass allow_cloud_credits=True only after explicit credit budget approval."
            )
        try:
            from cyberwave import Cyberwave  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError(
                "Optional dependency 'cyberwave' is not installed. "
                "Install with `pip install -e '.[cyberwave]'`."
            ) from exc

        self._client = Cyberwave()
        self._client.affect("simulation")
        kwargs: dict[str, Any] = {}
        if self.environment_id:
            kwargs["environment_id"] = self.environment_id
        self._twin = self._client.twin(self.twin_slug, **kwargs)

    def disconnect(self) -> None:
        if self._client is not None:
            self._client.disconnect()
            self._client = None
            self._twin = None
