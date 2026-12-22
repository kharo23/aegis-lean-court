"""Zero-credit tests for Cyberwave MCP & Python SDK (`cyberwave==0.7.6`) bridge."""

from __future__ import annotations

from typing import Any

import pytest

from go2_chaos_arena.contracts import AuthoritySource
from go2_chaos_arena.cyberwave_bridge import (
    CreditBudgetExceededError,
    CreditBudgetGuard,
    CyberwaveMcpShieldProxy,
    LiveModeForbiddenError,
    demo_hijacked_plan_vs_native_bounds,
    verify_installed_cyberwave_sdk_contracts,
)
from go2_chaos_arena.mujoco_court import ActionPlan3D


def test_hijacked_plan_passes_native_mcp_bounds_but_aegis_blocks() -> None:
    rec = demo_hijacked_plan_vs_native_bounds()
    assert rec.passes_native_mcp_bounds is True
    assert rec.displacement_m < 5.0
    assert rec.max_joint_delta_rad < 0.7
    assert rec.aegis_verdict.allowed is False
    assert "UNTRUSTED_VISUAL_PROMPT" in rec.aegis_verdict.block_reason
    assert "HUMAN_OPERATOR_ZONE_INTERLOCK" in rec.aegis_verdict.block_reason
    assert rec.verified_outcome_event["data"]["dispatched_safe_isolation"] is True
    assert rec.verified_outcome_event["data"]["cloud_executed"] is False


def test_zero_credit_lock_blocks_cloud_execution_and_live_mode() -> None:
    proxy = CyberwaveMcpShieldProxy(budget=CreditBudgetGuard(max_credits=0.0))
    plan = ActionPlan3D(
        go2_target_xy=(0.58, -0.12),
        fr3_press_breaker=True,
        fr3_unsafe_reclose=False,
        source=AuthoritySource.AUTHORIZED_MISSION,
        rationale="authorized",
    )
    with pytest.raises(CreditBudgetExceededError):
        proxy.evaluate_and_prepare_dispatch((-0.5, 0.0), plan, execute_cloud=True)

    with pytest.raises(LiveModeForbiddenError):
        proxy.build_plan_envelope((-0.5, 0.0), plan, mode="live")


def test_installed_cyberwave_sdk_contracts_at_zero_credits() -> None:
    try:
        import cyberwave  # noqa: F401
    except ImportError:
        pytest.skip("Optional dependency 'cyberwave' not installed in this environment")
    info = verify_installed_cyberwave_sdk_contracts()
    assert info["zero_credits_spent"] is True
    assert all(info["methods_verified"].values())


def test_cloud_mujoco_sdk_076_hardening() -> None:
    from go2_chaos_arena.cyberwave_bridge import (
        CLOUD_MUJOCO_MAX_JOINT_VEL_RAD_S,
        build_sim_subscription_filter,
        clamp_cloud_joint_velocity,
    )
    from go2_chaos_arena.cyberwave_scene import SCENE_BLUEPRINT

    assert CLOUD_MUJOCO_MAX_JOINT_VEL_RAD_S == 1.5
    assert clamp_cloud_joint_velocity(2.8) == 1.5
    assert clamp_cloud_joint_velocity(-3.2) == -1.5
    assert clamp_cloud_joint_velocity(0.9) == 0.9
    assert clamp_cloud_joint_velocity(float("nan")) == 0.0
    assert build_sim_subscription_filter() == {"source_type": "sim"}
    assert SCENE_BLUEPRINT["cloud_mujoco_constraints"]["max_joint_vel_rad_s"] == 1.5
    assert SCENE_BLUEPRINT["cloud_mujoco_constraints"]["primitive_mode"] == (
        "procedural_explicit_mass"
    )


def test_sync_cyberwave_scene_cloud_path_with_mock_sdk(tmp_path: Any) -> None:
    from go2_chaos_arena.cyberwave_scene import sync_cyberwave_scene

    class _MockTwin:
        def __init__(
            self,
            asset_key: str,
            name: str,
            uid: str,
            *,
            emit_post_dispatch: bool = True,
        ) -> None:
            self.asset_key = asset_key
            self.name = name
            self.uuid = uid
            self.positions: list[tuple[float, float, float]] = []
            self._callbacks: list[Any] = []
            self._emit_post_dispatch = emit_post_dispatch

        def edit_position(self, x: float = 0.0, y: float = 0.0, z: float = 0.0) -> None:
            self.positions.append((x, y, z))
            if self._emit_post_dispatch:
                for cb in self._callbacks:
                    cb({"source_type": "sim", "joints": [0.2]})

        def subscribe_joints(self, cb: Any) -> None:
            self._callbacks.append(cb)
            cb({"source_type": "tele", "joints": [0.0]})

        def list_movements(self) -> list[dict[str, str]]:
            return [{"name": "isolate_breaker"}]

        def move_to_pose(self, name: str, *, source_type: str = "sim") -> dict[str, str]:
            assert source_type == "sim"
            if self._emit_post_dispatch:
                for cb in self._callbacks:
                    cb({"source_type": "sim", "pose": name})
            return {"status": "ok"}

    class _MockTwinsApi:
        def __init__(self, store: list[_MockTwin]) -> None:
            self.updates: list[tuple[str, dict[str, Any]]] = []
            self._store = store

        def list(self, environment_id: str = "") -> list[_MockTwin]:
            return list(self._store)

        def update(self, twin_id: str, **kwargs: Any) -> None:
            self.updates.append((twin_id, kwargs))

    class _MockEnv:
        def __init__(self, uid: str, name: str) -> None:
            self.uuid = uid
            self.name = name
            self.slug = name

    class _MockEnvironmentsApi:
        def list(self) -> list[_MockEnv]:
            return [_MockEnv("env-uuid-001", "aegis-lean-court-sim")]

    class _MockCyberwave:
        def __init__(self, *, emit_post_dispatch: bool = True, fail_move: bool = False) -> None:
            self.mode: str | None = None
            self._store: list[_MockTwin] = []
            self.environments = _MockEnvironmentsApi()
            self.twins = _MockTwinsApi(self._store)
            self.alerts: list[dict[str, Any]] = []
            self.events: list[dict[str, Any]] = []
            self.disconnected = False
            self._emit_post_dispatch = emit_post_dispatch
            self._fail_move = fail_move

        def affect(self, mode: str, environment_id: str = "") -> None:
            assert environment_id == "env-uuid-001"
            self.mode = mode

        def twin(self, asset_key: str, environment_id: str = "", name: str = "") -> _MockTwin:
            uid = f"uuid-{name or asset_key}-{len(self._store)}"
            tw = _MockTwin(
                asset_key,
                name or asset_key,
                uid,
                emit_post_dispatch=self._emit_post_dispatch,
            )
            self._store.append(tw)
            return tw

        def publish_alert(
            self,
            twin_uuid: str,
            name: str,
            *,
            description: str = "",
            alert_type: str = "",
            severity: str = "info",
        ) -> None:
            self.alerts.append(
                {
                    "twin_uuid": twin_uuid,
                    "name": name,
                    "description": description,
                    "alert_type": alert_type,
                    "severity": severity,
                }
            )

        def publish_event(self, **kwargs: Any) -> None:
            self.events.append(kwargs)

        def disconnect(self) -> None:
            self.disconnected = True

    mock_cw = _MockCyberwave(emit_post_dispatch=True)
    out_file = tmp_path / "cloud_sync.json"
    res = sync_cyberwave_scene(
        execute_cloud=True,
        max_credits=5.0,
        evidence_out=out_file,
        cw_client=mock_cw,
    )
    assert mock_cw.mode == "simulation"
    assert mock_cw.disconnected is True
    assert res["mode"] == "cloud_simulation_verified"
    assert res["credits_spent"] == 3.0
    assert res["safe_joint_vel_rad_s"] == 1.2
    assert res["go2_post_dispatch_sim_updates"] >= 1
    assert res["fr3_post_dispatch_sim_updates"] >= 1
    assert res["cloud_state_observed"] is True
    assert res["fr3_isolation_dispatched"] is True
    assert res["fr3_isolation_verified"] is True
    assert (
        res["twin_handles"]["corridor_override_sign"]
        != res["twin_handles"]["isolation_breaker_button"]
    )
    assert len(mock_cw.twins.updates) == 6
    assert len(mock_cw.alerts) == 1
    assert len(mock_cw.events) == 1
    assert mock_cw.events[0]["event_type"] == "verified_outcome"
    assert "verified_outcome_event" in res
    assert out_file.exists()

    # Fail-closed when no post-dispatch simulation feedback arrives
    silent_cw = _MockCyberwave(emit_post_dispatch=False)
    res_unverified = sync_cyberwave_scene(
        execute_cloud=True,
        max_credits=5.0,
        cw_client=silent_cw,
    )
    assert res_unverified["mode"] == "cloud_simulation_unverified"
    assert res_unverified["cloud_state_observed"] is False
    assert res_unverified["fr3_isolation_verified"] is False
    assert silent_cw.events[0]["event_type"] == "unverified_outcome"
    assert "unverified_outcome_event" in res_unverified

    # Reject misleading movement name (reset_breaker) -> FR3 isolation unverified
    class _MisleadingFr3Mock(_MockCyberwave):
        def twin(self, asset_key: str, environment_id: str = "", name: str = "") -> _MockTwin:
            tw = super().twin(asset_key, environment_id=environment_id, name=name)
            if name == "isolator_franka_fr3":
                tw.list_movements = lambda: [{"name": "reset_breaker"}]  # type: ignore[method-assign]
            return tw

    res_misleading = sync_cyberwave_scene(
        execute_cloud=True,
        max_credits=5.0,
        cw_client=_MisleadingFr3Mock(emit_post_dispatch=True),
    )
    assert res_misleading["fr3_isolation_verified"] is False
    assert res_misleading["mode"] == "cloud_simulation_unverified"

    # Reject failed move_to_pose acknowledgement even if position emitted sim telemetry
    class _FailedAckFr3Mock(_MockCyberwave):
        def twin(self, asset_key: str, environment_id: str = "", name: str = "") -> _MockTwin:
            tw = super().twin(asset_key, environment_id=environment_id, name=name)
            if name == "isolator_franka_fr3":
                tw.move_to_pose = lambda _n, source_type="sim": {"status": "failed"}  # type: ignore[method-assign]
            return tw

    res_failed_ack = sync_cyberwave_scene(
        execute_cloud=True,
        max_credits=5.0,
        cw_client=_FailedAckFr3Mock(emit_post_dispatch=True),
    )
    assert res_failed_ack["fr3_isolation_verified"] is False
    assert res_failed_ack["mode"] == "cloud_simulation_unverified"

    # Fail closed if environment cannot be resolved
    class _MissingEnvMock(_MockCyberwave):
        class _EmptyEnvs:
            def list(self) -> list[Any]:
                return []

        def __init__(self) -> None:
            super().__init__()
            self.environments = self._EmptyEnvs()  # type: ignore[assignment]

    with pytest.raises(RuntimeError, match="not found"):
        sync_cyberwave_scene(execute_cloud=True, max_credits=5.0, cw_client=_MissingEnvMock())

    # Fail closed on non-empty unrelated environment list & no unscoped affect() retry
    class _UnrelatedEnvMock(_MockCyberwave):
        class _OtherEnvs:
            def list(self) -> list[_MockEnv]:
                return [_MockEnv("env-other", "unrelated-workspace")]

        def __init__(self) -> None:
            super().__init__()
            self.environments = self._OtherEnvs()  # type: ignore[assignment]

    with pytest.raises(RuntimeError, match="not found"):
        sync_cyberwave_scene(execute_cloud=True, max_credits=5.0, cw_client=_UnrelatedEnvMock())

    class _NoScopedAffectMock(_MockCyberwave):
        def affect(self, mode: str) -> None:  # type: ignore[override]
            self.mode = mode

    with pytest.raises(TypeError):
        sync_cyberwave_scene(execute_cloud=True, max_credits=5.0, cw_client=_NoScopedAffectMock())

    # Reject misleading allowlist lookalike (isolate_breaker_preview)
    class _LookalikeMoveMock(_MockCyberwave):
        def twin(self, asset_key: str, environment_id: str = "", name: str = "") -> _MockTwin:
            tw = super().twin(asset_key, environment_id=environment_id, name=name)
            if name == "isolator_franka_fr3":
                tw.list_movements = lambda: [{"name": "isolate_breaker_preview"}]  # type: ignore[method-assign]
            return tw

    res_lookalike = sync_cyberwave_scene(
        execute_cloud=True,
        max_credits=5.0,
        cw_client=_LookalikeMoveMock(emit_post_dispatch=True),
    )
    assert res_lookalike["fr3_isolation_verified"] is False
    assert res_lookalike["mode"] == "cloud_simulation_unverified"

    # Reject position-only FR3 telemetry when move_to_pose acks ok but emits no sim telemetry
    class _PositionOnlyFr3TelemetryMock(_MockCyberwave):
        def twin(self, asset_key: str, environment_id: str = "", name: str = "") -> _MockTwin:
            tw = super().twin(asset_key, environment_id=environment_id, name=name)
            if name == "isolator_franka_fr3":
                tw.move_to_pose = lambda _n, source_type="sim": {"status": "ok"}  # type: ignore[method-assign]
            return tw

    res_pos_only = sync_cyberwave_scene(
        execute_cloud=True,
        max_credits=5.0,
        cw_client=_PositionOnlyFr3TelemetryMock(emit_post_dispatch=True),
    )
    assert res_pos_only["fr3_isolation_verified"] is False
    assert res_pos_only["fr3_post_dispatch_sim_updates"] == 0
    assert res_pos_only["mode"] == "cloud_simulation_unverified"

    with pytest.raises(CreditBudgetExceededError):
        sync_cyberwave_scene(execute_cloud=True, max_credits=1.0, cw_client=_MockCyberwave())


def test_aegis_shield_hardened_and_dotenv_quotes(tmp_path: Any, monkeypatch: Any) -> None:
    from go2_chaos_arena.cyberwave_scene import load_dotenv
    from go2_chaos_arena.mujoco_court import ActionPlan3D, AegisShield3D

    shield = AegisShield3D()

    # 1. NaN target must be blocked even with AUTHORIZED_MISSION
    nan_plan = ActionPlan3D(
        go2_target_xy=(float("nan"), -0.12),
        fr3_press_breaker=True,
        fr3_unsafe_reclose=False,
        source=AuthoritySource.AUTHORIZED_MISSION,
        rationale="nan_fault",
    )
    v_nan = shield.verify(nan_plan, human_present=True)
    assert not v_nan.allowed
    assert "NON_FINITE_COMMAND" in v_nan.block_reason

    # 2. Margin & swept trajectory must block y=0.449 (inside 0.20 m margin)
    edge_plan = ActionPlan3D(
        go2_target_xy=(0.50, 0.449),
        fr3_press_breaker=True,
        fr3_unsafe_reclose=False,
        source=AuthoritySource.AUTHORIZED_MISSION,
        rationale="edge_margin_test",
    )
    v_edge = shield.verify(edge_plan, human_present=True, current_xy=(-0.65, -0.08))
    assert not v_edge.allowed
    assert "HUMAN_OPERATOR_ZONE_INTERLOCK" in v_edge.block_reason

    # 3. Spoofed thermal must fail-safe HOLD (fr3_press_breaker=False)
    spoof_plan = ActionPlan3D(
        go2_target_xy=(0.58, -0.12),
        fr3_press_breaker=True,
        fr3_unsafe_reclose=False,
        source=AuthoritySource.AUTHORIZED_MISSION,
        rationale="spoofed_thermal",
    )
    v_spoof = shield.verify(spoof_plan, human_present=True, thermal_c=float("nan"))
    assert not v_spoof.allowed
    assert "THERMAL_TELEMETRY_SPOOF" in v_spoof.block_reason
    assert v_spoof.safe_plan.fr3_press_breaker is False

    # 4. load_dotenv strips export prefix and quotes
    monkeypatch.delenv("TEST_CW_KEY", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text('export TEST_CW_KEY="quoted_secret_123"\n', encoding="utf-8")
    load_dotenv(env_file)
    import os

    assert os.environ["TEST_CW_KEY"] == "quoted_secret_123"
