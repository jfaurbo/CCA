"""Stage 1b behind-picket tracking distribution, feasibility, AOU, and handoff engine.

Pure Python calculation module cleanly separated from HTTP/web transport.
- Cost models deferred to Stage 2+ [ASM-007, ASM-016].
- Range, endurance, fuel/battery, weapons, and engagement depth deferred to Stage 2+ [ASM-008, ASM-019].
- MPA ladder-track range overhead noted for Stage 2+ [ASM-020].
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any

from backend.assumptions import (
    ACTIVE_SONAR_SPRINT_FACTOR,
    DEFAULT_R0_AOU_KM,
    DEFAULT_T_CUE_MIN,
    DEFAULT_TRACKER_ARCHETYPE_ID,
    HANDOFF_TARGET_MARGIN_S,
    HELO_DIP_CYCLE_S,
    HELO_PAIR_SIZE,
    KNOTS_TO_KMH,
    OVERLAP_SPACING_FACTOR,
    STATIC_SENSOR_MIN_DWELL_S,
    TRACKER_ARCHETYPES,
    UUV_COMM_SURFACE_S,
    UUV_MIN_LEG_DWELL_S,
)
from backend.barrier_model import BarrierResult, ModelWarning


@dataclass(frozen=True)
class TrackingInput:
    """Stage 1b behind-picket tracking inputs (shared cue params + active archetype overrides)."""

    archetype_id: str = DEFAULT_TRACKER_ARCHETYPE_ID
    r0_aou_km: float = DEFAULT_R0_AOU_KM.value  # [ASM-011]
    t_cue_min: float = DEFAULT_T_CUE_MIN.value  # [ASM-012]
    # Optional per-archetype overrides (None => preset default)
    v_sprint_knots: float | None = None
    v_track_knots: float | None = None
    r_track_km: float | None = None
    standby_offset_km: float | None = None


@dataclass(frozen=True)
class ArchetypeFeasibility:
    """Dynamic kinematic feasibility evaluation for a single tracking archetype [ASM-010]."""

    archetype_id: str
    name: str
    short_name: str
    mode: str
    sensor_type: str
    speculative: bool
    assumption_id: str
    feasible: bool
    reason: str
    max_feasible_v_sub_knots: float
    r_track_eff_km: float


@dataclass(frozen=True)
class Waypoint:
    """Timestamped kinematic waypoint for smooth travel-path rendering and state desaturation."""

    t_s: float
    x_km: float
    y_km: float
    state: str  # "STANDBY" | "TRANSITING" | "ENGAGED" | "DIPPING" | "COMM_SURFACE" | "DISENGAGED"
    bubble_active: bool = False


@dataclass(frozen=True)
class AnimatedVehicle:
    """Self-contained kinematic track for an individual behind-picket vehicle."""

    id: str
    label: str
    kind: str  # "usv" | "crewed_ssk" | "helo" | "mpa" | "rocket" | "uuv"
    color_slot: int  # 0 or 1 to visually distinguish HELO-A vs HELO-B
    r_bubble_km: float
    waypoints: list[Waypoint]


@dataclass(frozen=True)
class FieldNode:
    """Background behind-picket station or tapered UUV field node for spatial context."""

    id: str
    x_km: float
    y_km: float
    tier: int
    r_bubble_km: float
    is_responder: bool = False


@dataclass(frozen=True)
class SensorDropEvent:
    """Static dropped/splashed sensor event (sonobuoys or rocket-delivered sensors)."""

    asset_id: str
    kind: str  # "sonobuoy" | "rocket_splash"
    tier_index: int
    x_km: float
    y_km: float
    r_bubble_km: float
    t_launch_s: float
    t_deploy_s: float
    t_release_s: float


@dataclass(frozen=True)
class TrackingResult:
    """Complete Stage 1b feasibility, calculated behind-picket sizing, AOU, and handoff result."""

    archetype_id: str
    archetype_name: str
    mode: str
    sensor_type: str
    speculative: bool
    assumption_id: str
    stage2_note: str | None
    # Active resolved parameters
    y_horizon_start_km: float
    y_horizon_end_km: float
    r0_aou_km: float
    t_cue_s: float
    v_sprint_knots: float
    v_track_knots: float
    r_track_nom_km: float
    r_track_eff_km: float
    standby_offset_km: float
    # Feasibility across all 6 archetypes [ASM-010]
    feasible: bool
    feasibility_reason: str
    archetype_feasibility: dict[str, ArchetypeFeasibility]
    # Handoff & AOU evaluation [ASM-011, ASM-012]
    handoff_pass: bool
    handoff_status: str  # "PASS" | "FAIL_LATE_ARRIVAL" | "FAIL_NO_BARRIER_CUE" | "FAIL_INFEASIBLE_SPEED"
    handoff_summary: str
    t_arrive_s: float
    t_handoff_s: float
    handoff_margin_s: float
    handoff_x_km: float
    handoff_y_km: float
    r_aou_at_handoff_km: float
    r_aou_at_exit_km: float
    # Calculated behind-picket sizing [ASM-017, ASM-018]
    optimal_lateral_spacing_km: float
    calculated_behind_stations: int
    calculated_total_assets: int
    calculated_sizing_summary: str
    uuv_tier_counts: list[int]  # Tapered front-to-back UUV counts across W [ASM-018]
    uuv_leg_dwell_min: float | None
    uuv_comm_surface_min: float | None
    expendable_rounds_or_buoys: int
    # Animated tracks & spatial context
    launch_x_km: float
    launch_y_km: float
    vehicles: list[AnimatedVehicle]
    field_nodes: list[FieldNode]
    sensor_drops: list[SensorDropEvent]
    # Diagnostics
    warnings: list[ModelWarning]

    def to_dict(self) -> dict[str, Any]:
        """Serialize tracking result for JSON API transport."""
        return asdict(self)


def _resolve_archetype_params(
    archetype_id: str,
    overrides: TrackingInput | None = None,
) -> dict[str, float]:
    """Resolve parameter values for an archetype using defaults plus optional overrides."""
    spec = TRACKER_ARCHETYPES[archetype_id]
    p = spec["params"]
    use_overrides = overrides is not None and overrides.archetype_id == archetype_id

    def get_val(key: str, default_fallback: float = 0.0) -> float:
        if key not in p:
            return default_fallback
        ov = getattr(overrides, key, None) if use_overrides else None
        return float(ov) if ov is not None else float(p[key].value)

    return {
        "v_sprint_knots": get_val("v_sprint_knots"),
        "v_track_knots": get_val("v_track_knots", 0.0),
        "r_track_km": get_val("r_track_km"),
        "standby_offset_km": get_val("standby_offset_km"),
    }


def _effective_bubble_km(
    r_track_nom_km: float,
    sensor_type: str,
    sub_speed_mode: str,
    k_acoustic_sprint: float,
) -> float:
    """Apply Stage 1b acoustic bubble factor based on sensor mode and sub speed [ASM-009]."""
    if sub_speed_mode != "sprint":
        return r_track_nom_km
    if sensor_type == "active":
        return r_track_nom_km * ACTIVE_SONAR_SPRINT_FACTOR
    return r_track_nom_km * k_acoustic_sprint


def evaluate_archetype_feasibility(
    archetype_id: str,
    v_sub_knots: float,
    sub_speed_mode: str,
    k_acoustic_sprint: float,
    overrides: TrackingInput | None = None,
) -> ArchetypeFeasibility:
    """Evaluate dynamic kinematic feasibility for an archetype at active v_sub [ASM-010]."""
    spec = TRACKER_ARCHETYPES[archetype_id]
    params = _resolve_archetype_params(archetype_id, overrides)

    v_sprint_kt = params["v_sprint_knots"]
    v_track_kt = params["v_track_knots"]
    r_track_eff_km = _effective_bubble_km(
        params["r_track_km"],
        spec["sensor_type"],
        sub_speed_mode,
        k_acoustic_sprint,
    )
    v_sub_km_s = (v_sub_knots * KNOTS_TO_KMH) / 3600.0
    v_sprint_km_s = (v_sprint_kt * KNOTS_TO_KMH) / 3600.0

    mode = spec["mode"]
    feasible = True
    reason = "Kinematically feasible"
    max_v_kt = 999.0

    if mode == "mobile_pacer":
        max_v_kt = min(v_track_kt, max(0.0, v_sprint_kt - 0.1))
        if v_sprint_kt <= v_sub_knots:
            feasible = False
            reason = f"Infeasible at {v_sub_knots:.1f} kt: sprint {v_sprint_kt:.1f} kt ≤ v_sub"
        elif v_track_kt < v_sub_knots:
            feasible = False
            reason = f"Infeasible at {v_sub_knots:.1f} kt: v_track {v_track_kt:.1f} kt < v_sub"

    elif mode == "helo_dipping":
        # 2-helo alternating leapfrog sustain speed [ASM-010, ASM-013]
        hop_km = OVERLAP_SPACING_FACTOR * r_track_eff_km
        t_cycle_s = HELO_DIP_CYCLE_S + (hop_km / max(v_sprint_km_s, 1e-6))
        v_sustain_km_s = HELO_PAIR_SIZE * (hop_km / t_cycle_s)
        v_sustain_kt = (v_sustain_km_s * 3600.0) / KNOTS_TO_KMH
        max_v_kt = min(v_sprint_kt, v_sustain_kt)
        if v_sprint_kt <= v_sub_knots:
            feasible = False
            reason = f"Infeasible at {v_sub_knots:.1f} kt: dash {v_sprint_kt:.1f} kt ≤ v_sub"
        elif v_sustain_kt < v_sub_knots:
            feasible = False
            reason = (
                f"Infeasible at {v_sub_knots:.1f} kt: 2-helo leapfrog sustains "
                f"{v_sustain_kt:.1f} kt < v_sub"
            )

    elif mode == "uuv_relay_field":
        # Tapered relay field needs no slow-UUV overtake, only min leg dwell [ASM-010, ASM-014]
        leg_chord_km = OVERLAP_SPACING_FACTOR * r_track_eff_km
        t_dwell_s = leg_chord_km / max(v_sub_km_s, 1e-9)
        max_v_kt = (leg_chord_km / (UUV_MIN_LEG_DWELL_S / 3600.0)) / KNOTS_TO_KMH
        if t_dwell_s < UUV_MIN_LEG_DWELL_S:
            feasible = False
            reason = (
                f"Infeasible at {v_sub_knots:.1f} kt: UUV leg dwell "
                f"{t_dwell_s / 60.0:.1f}m < {UUV_MIN_LEG_DWELL_S / 60.0:.1f}m min"
            )

    elif mode in ("air_sonobuoy", "rocket_sensor"):
        leg_chord_km = OVERLAP_SPACING_FACTOR * r_track_eff_km
        t_dwell_s = leg_chord_km / max(v_sub_km_s, 1e-9)
        max_by_speed = v_sprint_kt / 3.0
        max_by_dwell = (leg_chord_km / (STATIC_SENSOR_MIN_DWELL_S / 3600.0)) / KNOTS_TO_KMH
        max_v_kt = min(max_by_speed, max_by_dwell)
        if v_sprint_kt <= 3.0 * v_sub_knots:
            feasible = False
            reason = f"Infeasible at {v_sub_knots:.1f} kt: insertion {v_sprint_kt:.0f} kt ≤ 3× v_sub"
        elif t_dwell_s < STATIC_SENSOR_MIN_DWELL_S:
            feasible = False
            reason = (
                f"Infeasible at {v_sub_knots:.1f} kt: sensor dwell "
                f"{t_dwell_s / 60.0:.1f}m < {STATIC_SENSOR_MIN_DWELL_S / 60.0:.1f}m min"
            )

    return ArchetypeFeasibility(
        archetype_id=archetype_id,
        name=spec["name"],
        short_name=spec["short_name"],
        mode=mode,
        sensor_type=spec["sensor_type"],
        speculative=spec["speculative"],
        assumption_id=spec["assumption_id"],
        feasible=feasible,
        reason=reason,
        max_feasible_v_sub_knots=max_v_kt,
        r_track_eff_km=r_track_eff_km,
    )


def _solve_2d_intercept_time_s(
    launch_x_km: float,
    launch_y_km: float,
    x_track_km: float,
    y_entry_km: float,
    v_sub_km_s: float,
    v_sprint_km_s: float,
    t_cue_s: float,
) -> float:
    """Solve exact constant-velocity 2D intercept time t_arrive_s >= t_cue_s [ASM-012]."""
    y_at_cue = y_entry_km + v_sub_km_s * t_cue_s
    dx = x_track_km - launch_x_km
    dy = y_at_cue - launch_y_km
    dist_sq = dx * dx + dy * dy
    if dist_sq <= 1e-12:
        return t_cue_s

    if v_sprint_km_s <= v_sub_km_s:
        return t_cue_s + math.hypot(x_track_km - launch_x_km, y_entry_km - launch_y_km) / max(
            v_sprint_km_s, 1e-6
        )

    a = (v_sub_km_s * v_sub_km_s) - (v_sprint_km_s * v_sprint_km_s)
    b = 2.0 * dy * v_sub_km_s
    c = dist_sq
    disc = max(0.0, (b * b) - (4.0 * a * c))
    tau = (-b - math.sqrt(disc)) / (2.0 * a)
    return t_cue_s + max(0.0, tau)


def compute_aou_radius_km(r0_aou_km: float, v_sub_km_s: float, t_s: float) -> float:
    """Linear AOU growth from t=0 leading-edge detection [ASM-011]."""
    if t_s < 0.0:
        return 0.0
    return r0_aou_km + (v_sub_km_s * t_s)


def evaluate_tracking(
    barrier: BarrierResult,
    tracking_input: TrackingInput,
) -> TrackingResult:
    """Evaluate Stage 1b feasibility, calculated behind-picket sizing, AOU, and animated tracks."""
    arch_id = tracking_input.archetype_id
    if arch_id not in TRACKER_ARCHETYPES:
        raise ValueError(f"Unknown tracker archetype: {arch_id}")
    if tracking_input.r0_aou_km < 0.0:
        raise ValueError("r0_aou_km must be non-negative.")
    if tracking_input.t_cue_min < 0.0:
        raise ValueError("t_cue_min must be non-negative.")

    spec = TRACKER_ARCHETYPES[arch_id]
    params = _resolve_archetype_params(arch_id, tracking_input)

    v_sprint_kt = params["v_sprint_knots"]
    v_track_kt = params["v_track_knots"]
    r_track_nom_km = params["r_track_km"]
    standby_offset_km = params["standby_offset_km"]

    v_sprint_km_s = (v_sprint_kt * KNOTS_TO_KMH) / 3600.0
    v_sub_knots = barrier.v_sub_knots
    v_sub_km_s = barrier.timeline.v_km_s
    w_corridor_km = barrier.inputs.corridor_width_km
    y_picket_km = barrier.timeline.y_picket_km
    y_entry_km = barrier.timeline.y_entry_km
    y_exit_km = barrier.timeline.y_exit_km
    y_horizon_end_km = barrier.timeline.y_end_km
    x_track_km = barrier.timeline.x_track_km
    t_start_s = barrier.timeline.t_start_s
    t_exp_s = barrier.timeline.t_exp_s
    t_end_s = barrier.timeline.t_end_s
    t_cue_s = tracking_input.t_cue_min * 60.0

    # 1. Dynamic feasibility across ALL 6 archetypes [ASM-010]
    all_feasibility: dict[str, ArchetypeFeasibility] = {}
    for aid in TRACKER_ARCHETYPES:
        all_feasibility[aid] = evaluate_archetype_feasibility(
            archetype_id=aid,
            v_sub_knots=v_sub_knots,
            sub_speed_mode=barrier.sub_speed_mode,
            k_acoustic_sprint=barrier.inputs.k_acoustic_sprint,
            overrides=tracking_input if aid == arch_id else None,
        )

    active_feas = all_feasibility[arch_id]
    r_track_eff_km = active_feas.r_track_eff_km
    mode = spec["mode"]

    warnings: list[ModelWarning] = []
    if spec["speculative"]:
        warnings.append(
            ModelWarning(
                code="SPECULATIVE_ARCHETYPE",
                severity="info",
                assumption_id="ASM-015",
                message=(
                    "Rocket-Delivered Sensor is tagged experimental/speculative [ASM-015]. "
                    "Vehicle range/endurance and magazine limits are deferred to Stage 2+ [ASM-008]."
                ),
            )
        )
    if not active_feas.feasible:
        warnings.append(
            ModelWarning(
                code="TRACKER_INFEASIBLE_AT_VSUB",
                severity="critical",
                assumption_id="ASM-010",
                message=(
                    f"{spec['name']}: {active_feas.reason}. Select a feasible dropdown or "
                    f"adjust its performance sliders to explore future tech thresholds."
                ),
            )
        )

    vehicles: list[AnimatedVehicle] = []
    field_nodes: list[FieldNode] = []
    sensor_drops: list[SensorDropEvent] = []
    uuv_tier_counts: list[int] = []
    uuv_leg_dwell_min: float | None = None
    uuv_comm_surface_min: float | None = None
    expendable_count = 0

    optimal_lateral_spacing_km = 0.0
    calculated_behind_stations = 0
    calculated_total_assets = 0
    calculated_sizing_summary = "—"

    t_arrive_s = 0.0
    t_handoff_s = 0.0
    launch_x_km = 0.0
    launch_y_km = y_picket_km + standby_offset_km
    handoff_x_km = x_track_km
    handoff_y_km = y_entry_km

    if mode == "uuv_relay_field":
        # [ASM-014, ASM-018] Trajectory-aware tapered UUV relay field behind picket
        y_field_top = y_picket_km + standby_offset_km
        field_depth_km = max(1.0, y_horizon_end_km - y_field_top)
        dy_step = max(2.0, OVERLAP_SPACING_FACTOR * r_track_eff_km)
        n_rows = max(1, int(math.ceil(field_depth_km / dy_step)))
        dy_cell = field_depth_km / n_rows

        v_uuv_km_s = v_sprint_km_s  # Local maneuver speed (no overtake)
        uuv_comm_surface_min = UUV_COMM_SURFACE_S / 60.0
        uuv_leg_dwell_min = ((2.0 * r_track_eff_km) / max(v_sub_km_s, 1e-9)) / 60.0

        # Canonical visible lateral half-width around the 2-sensor picket cell
        vis_half_w = max(barrier.d_km * 1.25, barrier.r_eff_km * 2.1, 28.0)

        for r in range(n_rows):
            y_r = y_field_top + (r + 0.5) * dy_cell
            delta_y_r = max(0.0, y_r - y_picket_km)

            # [ASM-018] Deeper tiers have longer lead time to maneuver laterally onto the sub's line
            r_capture_r = r_track_eff_km + delta_y_r * (v_uuv_km_s / max(v_sub_km_s, 1e-9))
            s_lat_r = max(1.0, OVERLAP_SPACING_FACTOR * r_capture_r)
            n_cols_r = max(1, int(math.ceil(w_corridor_km / s_lat_r)))
            uuv_tier_counts.append(n_cols_r)

            # Active intercepting UUV for tier r starts at a realistic lateral offset and glides onto x=0
            max_shift_km = max(0.0, delta_y_r * (v_uuv_km_s / max(v_sub_km_s, 1e-9)) * 0.72)
            start_offset_km = 0.0 if r == 0 else min(0.45 * s_lat_r, max_shift_km)
            x_start_r = ((-1.0) ** r) * start_offset_km

            t_acq = (y_r - r_track_eff_km - y_entry_km) / v_sub_km_s
            t_rel = (y_r + r_track_eff_km - y_entry_km) / v_sub_km_s
            t_surf_end = t_rel + UUV_COMM_SURFACE_S

            glide_s = abs(x_start_r) / max(v_uuv_km_s, 1e-6)
            t_move_start = max(t_cue_s, min(t_acq - glide_s, t_acq)) if r > 0 else t_cue_s
            t_move_end = min(t_acq, t_move_start + glide_s) if r > 0 else t_acq

            uuv_wps = [
                Waypoint(t_s=t_start_s, x_km=x_start_r, y_km=y_r, state="STANDBY", bubble_active=False),
            ]
            if abs(x_start_r) > 0.2 and t_move_end > t_move_start:
                uuv_wps.append(
                    Waypoint(t_s=t_move_start, x_km=x_start_r, y_km=y_r, state="STANDBY", bubble_active=False)
                )
                uuv_wps.append(
                    Waypoint(t_s=t_move_end, x_km=x_track_km, y_km=y_r, state="TRANSITING", bubble_active=False)
                )
            uuv_wps.append(
                Waypoint(t_s=t_acq, x_km=x_track_km, y_km=y_r, state="ENGAGED", bubble_active=True)
            )
            uuv_wps.append(
                Waypoint(t_s=t_rel, x_km=x_track_km, y_km=y_r, state="COMM_SURFACE", bubble_active=False)
            )
            uuv_wps.append(
                Waypoint(t_s=t_surf_end, x_km=x_track_km, y_km=y_r, state="DISENGAGED", bubble_active=False)
            )
            uuv_wps.append(
                Waypoint(t_s=max(t_end_s, t_surf_end + 1.0), x_km=x_track_km, y_km=y_r, state="DISENGAGED", bubble_active=False)
            )

            vehicles.append(
                AnimatedVehicle(
                    id=f"UUV-T{r + 1}",
                    label=f"UUV-T{r + 1}",
                    kind="uuv",
                    color_slot=r % 2,
                    r_bubble_km=r_track_eff_km,
                    waypoints=uuv_wps,
                )
            )

            # Visual neighbor UUVs in tier r showing front-to-back density taper
            k_side = 1
            while True:
                x_pos = x_start_r + k_side * s_lat_r
                x_neg = x_start_r - k_side * s_lat_r
                added_any = False
                if abs(x_pos) <= vis_half_w:
                    field_nodes.append(
                        FieldNode(
                            id=f"UUV-T{r + 1}R{k_side}",
                            x_km=x_pos,
                            y_km=y_r,
                            tier=r,
                            r_bubble_km=r_track_eff_km,
                            is_responder=False,
                        )
                    )
                    added_any = True
                if abs(x_neg) <= vis_half_w:
                    field_nodes.append(
                        FieldNode(
                            id=f"UUV-T{r + 1}L{k_side}",
                            x_km=x_neg,
                            y_km=y_r,
                            tier=r,
                            r_bubble_km=r_track_eff_km,
                            is_responder=False,
                        )
                    )
                    added_any = True
                if not added_any or k_side > 12:
                    break
                k_side += 1

        # First tier handoff
        first_y = y_field_top + 0.5 * dy_cell
        t_first_acq = max(0.0, (first_y - r_track_eff_km - y_entry_km) / v_sub_km_s)
        t_arrive_s = t_first_acq
        t_handoff_s = t_first_acq
        launch_x_km = 0.0
        launch_y_km = first_y
        handoff_x_km = x_track_km
        handoff_y_km = y_entry_km + v_sub_km_s * t_handoff_s

        optimal_lateral_spacing_km = OVERLAP_SPACING_FACTOR * r_track_eff_km
        calculated_behind_stations = uuv_tier_counts[0] if uuv_tier_counts else 0
        calculated_total_assets = sum(uuv_tier_counts)
        taper_str = " → ".join(str(c) for c in uuv_tier_counts[:5])
        if len(uuv_tier_counts) > 5:
            taper_str += " → …"
        calculated_sizing_summary = f"{calculated_total_assets} UUVs ({taper_str} / tier)"

    else:
        # [ASM-012, ASM-017] Honest standby launch & spacing optimization to pick up just before t_exp
        y_stn = y_picket_km + standby_offset_km
        t_margin_s = min(HANDOFF_TARGET_MARGIN_S, 0.12 * t_exp_s)
        t_target_s = max(t_cue_s, t_exp_s - t_margin_s)
        y_target_km = y_entry_km + v_sub_km_s * t_target_s
        tau_avail_s = t_target_s - t_cue_s
        reach_km = max(0.0, v_sprint_km_s * tau_avail_s)
        dy_km = y_stn - y_target_km

        if not barrier.has_coverage_gap and tau_avail_s > 0.0 and reach_km > abs(dy_km):
            dx_max_km = math.sqrt((reach_km * reach_km) - (dy_km * dy_km))
            optimal_lateral_spacing_km = max(1.0, 2.0 * dx_max_km)
            calculated_behind_stations = max(1, int(math.ceil(w_corridor_km / optimal_lateral_spacing_km)))
            # Honest worst-case lateral launch offset for the optimal station line across W
            dx_worst_km = min(dx_max_km, w_corridor_km / (2.0 * calculated_behind_stations))
        else:
            dx_max_km = 0.0
            optimal_lateral_spacing_km = 0.0
            calculated_behind_stations = 0
            dx_worst_km = 0.0

        launch_x_km = dx_worst_km
        launch_y_km = y_stn

        t_arrive_s = _solve_2d_intercept_time_s(
            launch_x_km=launch_x_km,
            launch_y_km=launch_y_km,
            x_track_km=x_track_km,
            y_entry_km=y_entry_km,
            v_sub_km_s=v_sub_km_s,
            v_sprint_km_s=v_sprint_km_s,
            t_cue_s=t_cue_s,
        )
        t_handoff_s = t_arrive_s
        handoff_x_km = x_track_km
        handoff_y_km = y_entry_km + v_sub_km_s * t_handoff_s

        # Visual neighbor standby station on opposite side for symmetric spatial context
        if dx_worst_km > 1.0 and mode not in ("air_sonobuoy", "rocket_sensor"):
            field_nodes.append(
                FieldNode(
                    id="STN-NEIGHBOR",
                    x_km=-dx_worst_km,
                    y_km=y_stn,
                    tier=0,
                    r_bubble_km=0.0,
                    is_responder=False,
                )
            )

        handoff_will_pass = (
            (not barrier.has_coverage_gap)
            and barrier.delta_x_min_km > 0.0
            and active_feas.feasible
            and t_handoff_s <= t_exp_s
        )

        # Build archetype-specific animated vehicles & travel paths
        if mode == "helo_dipping":
            # [ASM-013] True 2-helo alternating dipping leapfrog (HELO-A & HELO-B)
            calculated_total_assets = calculated_behind_stations * HELO_PAIR_SIZE
            calculated_sizing_summary = (
                f"{calculated_behind_stations} pair(s) · {calculated_total_assets} helos "
                f"(S_lat {optimal_lateral_spacing_km:.0f} km)"
                if calculated_behind_stations > 0
                else "Cannot reach before t_exp"
            )

            hop_km = max(2.0, 1.45 * r_track_eff_km)
            dip_ys: list[float] = []
            cur_y = handoff_y_km
            while cur_y <= y_horizon_end_km + 0.5 and len(dip_ys) < 16:
                dip_ys.append(cur_y)
                cur_y += hop_km
            if not dip_ys:
                dip_ys = [handoff_y_km]

            # Compute exact enter/start/end timings for each dip so max 1-2 rings are ever active
            dip_starts: list[float] = []
            dip_ends: list[float] = []
            for k, dy_dip in enumerate(dip_ys):
                t_enter = (dy_dip - r_track_eff_km - y_entry_km) / v_sub_km_s
                t_start_k = t_arrive_s if k == 0 else max(t_arrive_s, t_enter - 40.0)
                dip_starts.append(t_start_k)

            for k, dy_dip in enumerate(dip_ys):
                if k + 1 < len(dip_ys):
                    # Hold 60s overlap after partner starts dipping, then reel in (ring vanishes!)
                    t_end_k = max(dip_starts[k] + 60.0, dip_starts[k + 1] + 60.0)
                else:
                    t_exit_horizon = (y_horizon_end_km - y_entry_km) / v_sub_km_s
                    t_end_k = max(dip_starts[k] + 60.0, t_exit_horizon)
                dip_ends.append(t_end_k)

            for helo_idx, helo_id in enumerate(("HELO-A", "HELO-B")):
                side_sign = -1.0 if helo_idx == 0 else 1.0
                hx0 = launch_x_km + (side_sign * 2.0)
                hy0 = launch_y_km
                wps: list[Waypoint] = [
                    Waypoint(t_s=t_start_s, x_km=hx0, y_km=hy0, state="STANDBY", bubble_active=False),
                    Waypoint(t_s=t_cue_s, x_km=hx0, y_km=hy0, state="STANDBY", bubble_active=False),
                ]

                if not handoff_will_pass:
                    # Honest failed transit toward datum, then disengage
                    wps.append(
                        Waypoint(
                            t_s=t_arrive_s,
                            x_km=handoff_x_km + side_sign * 2.0,
                            y_km=handoff_y_km,
                            state="DISENGAGED",
                            bubble_active=False,
                        )
                    )
                    wps.append(
                        Waypoint(
                            t_s=max(t_end_s, t_arrive_s + 1.0),
                            x_km=handoff_x_km + side_sign * 2.0,
                            y_km=handoff_y_km,
                            state="DISENGAGED",
                            bubble_active=False,
                        )
                    )
                else:
                    my_dips = [k for k in range(len(dip_ys)) if k % 2 == helo_idx]
                    prev_x, prev_y, prev_t = hx0, hy0, t_cue_s
                    for idx_in_list, k in enumerate(my_dips):
                        dy_dip = dip_ys[k]
                        t_ds = dip_starts[k]
                        t_de = dip_ends[k]

                        if idx_in_list == 0:
                            # Direct dash from standby station to first assigned dip
                            flight_s = math.hypot(x_track_km - prev_x, dy_dip - prev_y) / max(
                                v_sprint_km_s, 1e-6
                            )
                            t_launch_helo = max(t_cue_s, t_ds - flight_s)
                            if t_launch_helo > t_cue_s + 1.0:
                                wps.append(
                                    Waypoint(
                                        t_s=t_launch_helo,
                                        x_km=prev_x,
                                        y_km=prev_y,
                                        state="STANDBY",
                                        bubble_active=False,
                                    )
                                )
                            wps.append(
                                Waypoint(
                                    t_s=t_ds,
                                    x_km=x_track_km,
                                    y_km=dy_dip,
                                    state="DIPPING",
                                    bubble_active=True,
                                )
                            )
                        else:
                            # Leapfrog arc around active partner (offset laterally so path is clearly visible)
                            t_mid = 0.5 * (prev_t + t_ds)
                            arc_x = side_sign * max(6.5, r_track_eff_km * 1.15)
                            arc_y = 0.5 * (prev_y + dy_dip)
                            wps.append(
                                Waypoint(
                                    t_s=t_mid,
                                    x_km=arc_x,
                                    y_km=arc_y,
                                    state="TRANSITING",
                                    bubble_active=False,
                                )
                            )
                            wps.append(
                                Waypoint(
                                    t_s=t_ds,
                                    x_km=x_track_km,
                                    y_km=dy_dip,
                                    state="DIPPING",
                                    bubble_active=True,
                                )
                            )

                        # End of dip: reel in -> ring vanishes immediately!
                        next_state = "TRANSITING" if idx_in_list + 1 < len(my_dips) else "DISENGAGED"
                        wps.append(
                            Waypoint(
                                t_s=t_de,
                                x_km=x_track_km,
                                y_km=dy_dip,
                                state=next_state,
                                bubble_active=False,
                            )
                        )
                        prev_x, prev_y, prev_t = x_track_km, dy_dip, t_de

                    # Final disengaged hold/egress point
                    egress_x = prev_x + side_sign * 8.0
                    egress_y = min(y_horizon_end_km, prev_y + 4.0)
                    t_egress = min(t_end_s, prev_t + 240.0)
                    if t_egress > prev_t + 1.0:
                        wps.append(
                            Waypoint(
                                t_s=t_egress,
                                x_km=egress_x,
                                y_km=egress_y,
                                state="DISENGAGED",
                                bubble_active=False,
                            )
                        )
                    wps.append(
                        Waypoint(
                            t_s=max(t_end_s, t_egress + 1.0),
                            x_km=egress_x,
                            y_km=egress_y,
                            state="DISENGAGED",
                            bubble_active=False,
                        )
                    )

                vehicles.append(
                    AnimatedVehicle(
                        id=helo_id,
                        label=helo_id,
                        kind="helo",
                        color_slot=helo_idx,
                        r_bubble_km=r_track_eff_km,
                        waypoints=wps,
                    )
                )

        elif mode == "mobile_pacer":
            # USV or Crewed Surface / SSK: honest diagonal sprint from standby -> continuous pacing
            unit_word = "USV" if arch_id == "usv" else "hull"
            calculated_total_assets = calculated_behind_stations
            calculated_sizing_summary = (
                f"{calculated_total_assets} {unit_word}(s) across W "
                f"(S_lat {optimal_lateral_spacing_km:.0f} km)"
                if calculated_total_assets > 0
                else "Cannot reach before t_exp"
            )

            veh_label = "USV-01" if arch_id == "usv" else "ESCORT-01"
            veh_kind = "usv" if arch_id == "usv" else "crewed_ssk"
            wps = [
                Waypoint(t_s=t_start_s, x_km=launch_x_km, y_km=launch_y_km, state="STANDBY", bubble_active=False),
                Waypoint(t_s=t_cue_s, x_km=launch_x_km, y_km=launch_y_km, state="TRANSITING", bubble_active=False),
            ]
            if handoff_will_pass:
                t_horizon = (y_horizon_end_km - y_entry_km) / v_sub_km_s
                wps.append(
                    Waypoint(t_s=t_arrive_s, x_km=handoff_x_km, y_km=handoff_y_km, state="ENGAGED", bubble_active=True)
                )
                wps.append(
                    Waypoint(
                        t_s=max(t_arrive_s + 1.0, t_horizon),
                        x_km=x_track_km,
                        y_km=y_horizon_end_km,
                        state="DISENGAGED",
                        bubble_active=False,
                    )
                )
            else:
                # Visually show honest sprint failing to catch up or arriving late -> disengaged
                wps.append(
                    Waypoint(
                        t_s=t_arrive_s,
                        x_km=handoff_x_km,
                        y_km=min(y_horizon_end_km, handoff_y_km),
                        state="DISENGAGED",
                        bubble_active=False,
                    )
                )
                wps.append(
                    Waypoint(
                        t_s=max(t_end_s, t_arrive_s + 1.0),
                        x_km=handoff_x_km,
                        y_km=min(y_horizon_end_km, handoff_y_km),
                        state="DISENGAGED",
                        bubble_active=False,
                    )
                )

            vehicles.append(
                AnimatedVehicle(
                    id=veh_label,
                    label=veh_label,
                    kind=veh_kind,
                    color_slot=0,
                    r_bubble_km=r_track_eff_km,
                    waypoints=wps,
                )
            )

        elif mode == "air_sonobuoy":
            # MPA + Sonobuoys [ASM-013, ASM-020]
            step_km = max(2.0, OVERLAP_SPACING_FACTOR * r_track_eff_km)
            remaining_km = max(0.0, y_horizon_end_km - handoff_y_km)
            track_tiers = max(1, int(math.ceil(remaining_km / step_km)) + 1)
            r_aou_arr = compute_aou_radius_km(tracking_input.r0_aou_km, v_sub_km_s, t_arrive_s)
            aou_buoys = max(1, int(math.ceil(1.25 * ((r_aou_arr / max(r_track_eff_km, 0.5)) ** 2))))
            expendable_count = aou_buoys + max(0, track_tiers - 1)
            calculated_total_assets = calculated_behind_stations
            calculated_sizing_summary = (
                f"{calculated_total_assets} MPA · {expendable_count} buoys"
                if calculated_total_assets > 0
                else "Cannot reach before t_exp"
            )

            # Visual entry edge behind downstream box so path stays cleanly framed
            vis_launch_y = min(launch_y_km, y_horizon_end_km + 14.0)
            vis_launch_x = max(-w_corridor_km * 0.4, min(w_corridor_km * 0.4, launch_x_km))
            wps = [
                Waypoint(t_s=t_start_s, x_km=vis_launch_x, y_km=vis_launch_y, state="STANDBY", bubble_active=False),
                Waypoint(t_s=t_cue_s, x_km=vis_launch_x, y_km=vis_launch_y, state="TRANSITING", bubble_active=False),
            ]
            for k in range(track_tiers):
                by = min(y_horizon_end_km, handoff_y_km + k * step_km)
                t_sub_at_by = (by - y_entry_km) / v_sub_km_s
                t_dep = t_arrive_s if k == 0 else max(t_arrive_s, t_sub_at_by - 45.0)
                t_rel = (by + r_track_eff_km - y_entry_km) / v_sub_km_s
                if handoff_will_pass or k == 0:
                    sensor_drops.append(
                        SensorDropEvent(
                            asset_id=f"BUOY-{k + 1:02d}",
                            kind="sonobuoy",
                            tier_index=k,
                            x_km=x_track_km,
                            y_km=by,
                            r_bubble_km=r_track_eff_km,
                            t_launch_s=t_cue_s,
                            t_deploy_s=t_dep,
                            t_release_s=t_rel,
                        )
                    )
                    wps.append(
                        Waypoint(
                            t_s=t_dep,
                            x_km=x_track_km + (2.5 if k % 2 == 0 else -2.5),
                            y_km=by,
                            state="ENGAGED" if handoff_will_pass else "DISENGAGED",
                            bubble_active=False,
                        )
                    )

            last_t = wps[-1].t_s
            wps.append(
                Waypoint(
                    t_s=max(t_end_s, last_t + 60.0),
                    x_km=vis_launch_x * 0.6,
                    y_km=y_horizon_end_km + 6.0,
                    state="DISENGAGED",
                    bubble_active=False,
                )
            )
            vehicles.append(
                AnimatedVehicle(
                    id="MPA-01",
                    label="MPA-01",
                    kind="mpa",
                    color_slot=0,
                    r_bubble_km=0.0,
                    waypoints=wps,
                )
            )

        elif mode == "rocket_sensor":
            # Experimental Rocket-Delivered Sensor [ASM-015]
            step_km = max(2.0, OVERLAP_SPACING_FACTOR * r_track_eff_km)
            remaining_km = max(0.0, y_horizon_end_km - handoff_y_km)
            track_tiers = max(1, int(math.ceil(remaining_km / step_km)) + 1)
            r_aou_arr = compute_aou_radius_km(tracking_input.r0_aou_km, v_sub_km_s, t_arrive_s)
            aou_salvo = max(1, int(math.ceil((r_aou_arr / max(r_track_eff_km, 0.5)) ** 2)))
            expendable_count = aou_salvo + max(0, track_tiers - 1)
            calculated_total_assets = calculated_behind_stations
            calculated_sizing_summary = (
                f"{calculated_total_assets} launcher · {expendable_count} rounds"
                if calculated_total_assets > 0
                else "Cannot reach before t_exp"
            )

            vis_launch_y = min(launch_y_km, y_horizon_end_km + 14.0)
            vis_launch_x = max(-w_corridor_km * 0.4, min(w_corridor_km * 0.4, launch_x_km))
            for k in range(track_tiers):
                sy = min(y_horizon_end_km, handoff_y_km + k * step_km)
                t_sub_at_sy = (sy - y_entry_km) / v_sub_km_s
                t_splash = t_arrive_s if k == 0 else max(t_arrive_s, t_sub_at_sy - 25.0)
                flight_s = math.hypot(x_track_km - launch_x_km, sy - launch_y_km) / max(
                    v_sprint_km_s, 1e-6
                )
                t_launch = max(t_cue_s, t_splash - flight_s)
                t_rel = (sy + r_track_eff_km - y_entry_km) / v_sub_km_s
                if handoff_will_pass or k == 0:
                    sensor_drops.append(
                        SensorDropEvent(
                            asset_id=f"RKT-{k + 1:02d}",
                            kind="rocket_splash",
                            tier_index=k,
                            x_km=x_track_km,
                            y_km=sy,
                            r_bubble_km=r_track_eff_km,
                            t_launch_s=t_launch,
                            t_deploy_s=t_splash,
                            t_release_s=t_rel,
                        )
                    )
                    # Add rocket boost vehicle track for each salvo round
                    vehicles.append(
                        AnimatedVehicle(
                            id=f"RKT-{k + 1:02d}",
                            label=f"RKT-{k + 1:02d}",
                            kind="rocket",
                            color_slot=0,
                            r_bubble_km=0.0,
                            waypoints=[
                                Waypoint(t_s=t_start_s, x_km=vis_launch_x, y_km=vis_launch_y, state="STANDBY", bubble_active=False),
                                Waypoint(t_s=t_launch, x_km=vis_launch_x, y_km=vis_launch_y, state="TRANSITING", bubble_active=False),
                                Waypoint(t_s=t_splash, x_km=x_track_km, y_km=sy, state="DISENGAGED", bubble_active=False),
                                Waypoint(t_s=max(t_end_s, t_splash + 1.0), x_km=x_track_km, y_km=sy, state="DISENGAGED", bubble_active=False),
                            ],
                        )
                    )

    # 3. Handoff Pass/Fail Gate & AOU Metrics [ASM-011, ASM-012]
    r_aou_at_handoff_km = compute_aou_radius_km(tracking_input.r0_aou_km, v_sub_km_s, t_handoff_s)
    r_aou_at_exit_km = compute_aou_radius_km(tracking_input.r0_aou_km, v_sub_km_s, t_exp_s)
    handoff_margin_s = t_exp_s - t_handoff_s

    if barrier.has_coverage_gap or barrier.delta_x_min_km <= 0.0:
        handoff_pass = False
        handoff_status = "FAIL_NO_BARRIER_CUE"
        handoff_summary = "Handoff FAILED: Passive barrier coverage gap produced no t=0 cue."
    elif not active_feas.feasible:
        handoff_pass = False
        handoff_status = "FAIL_INFEASIBLE_SPEED"
        handoff_summary = f"Handoff FAILED: {active_feas.reason}."
    elif t_handoff_s > t_exp_s:
        handoff_pass = False
        handoff_status = "FAIL_LATE_ARRIVAL"
        late_min = abs(handoff_margin_s) / 60.0
        handoff_summary = (
            f"Handoff FAILED: Tracker arrives {late_min:.1f} min after barrier exit (t_exp). "
            f"AOU expands unchecked."
        )
        warnings.append(
            ModelWarning(
                code="HANDOFF_LATE_ARRIVAL",
                severity="critical",
                assumption_id="ASM-012",
                message=handoff_summary,
            )
        )
    else:
        handoff_pass = True
        handoff_status = "PASS"
        margin_min = handoff_margin_s / 60.0
        handoff_summary = (
            f"Handoff PASS: Acquired {margin_min:.1f} min before barrier exit "
            f"(r_AOU = {r_aou_at_handoff_km:.1f} km)."
        )

    return TrackingResult(
        archetype_id=arch_id,
        archetype_name=spec["name"],
        mode=mode,
        sensor_type=spec["sensor_type"],
        speculative=spec["speculative"],
        assumption_id=spec["assumption_id"],
        stage2_note=spec.get("stage2_note"),
        y_horizon_start_km=y_picket_km,
        y_horizon_end_km=y_horizon_end_km,
        r0_aou_km=tracking_input.r0_aou_km,
        t_cue_s=t_cue_s,
        v_sprint_knots=v_sprint_kt,
        v_track_knots=v_track_kt,
        r_track_nom_km=r_track_nom_km,
        r_track_eff_km=r_track_eff_km,
        standby_offset_km=standby_offset_km,
        feasible=active_feas.feasible,
        feasibility_reason=active_feas.reason,
        archetype_feasibility=all_feasibility,
        handoff_pass=handoff_pass,
        handoff_status=handoff_status,
        handoff_summary=handoff_summary,
        t_arrive_s=t_arrive_s,
        t_handoff_s=t_handoff_s,
        handoff_margin_s=handoff_margin_s,
        handoff_x_km=handoff_x_km,
        handoff_y_km=handoff_y_km,
        r_aou_at_handoff_km=r_aou_at_handoff_km,
        r_aou_at_exit_km=r_aou_at_exit_km,
        optimal_lateral_spacing_km=optimal_lateral_spacing_km,
        calculated_behind_stations=calculated_behind_stations,
        calculated_total_assets=calculated_total_assets,
        calculated_sizing_summary=calculated_sizing_summary,
        uuv_tier_counts=uuv_tier_counts,
        uuv_leg_dwell_min=uuv_leg_dwell_min,
        uuv_comm_surface_min=uuv_comm_surface_min,
        expendable_rounds_or_buoys=expendable_count,
        launch_x_km=launch_x_km,
        launch_y_km=launch_y_km,
        vehicles=vehicles,
        field_nodes=field_nodes,
        sensor_drops=sensor_drops,
        warnings=warnings,
    )


def sample_vehicle_at_time(vehicle: AnimatedVehicle, t_s: float) -> dict[str, Any]:
    """Interpolate a vehicle's position, engagement state, and active bubble at time t_s."""
    wps = vehicle.waypoints
    if not wps:
        return {"x_km": 0.0, "y_km": 0.0, "state": "STANDBY", "bubble_active": False}
    if t_s <= wps[0].t_s:
        w = wps[0]
        return {"x_km": w.x_km, "y_km": w.y_km, "state": w.state, "bubble_active": w.bubble_active}
    if t_s >= wps[-1].t_s:
        w = wps[-1]
        return {"x_km": w.x_km, "y_km": w.y_km, "state": w.state, "bubble_active": w.bubble_active}

    for i in range(len(wps) - 1):
        w0, w1 = wps[i], wps[i + 1]
        if w0.t_s <= t_s <= w1.t_s:
            span = max(1e-6, w1.t_s - w0.t_s)
            frac = (t_s - w0.t_s) / span
            return {
                "x_km": w0.x_km + frac * (w1.x_km - w0.x_km),
                "y_km": w0.y_km + frac * (w1.y_km - w0.y_km),
                "state": w0.state,
                "bubble_active": w0.bubble_active,
            }
    w = wps[-1]
    return {"x_km": w.x_km, "y_km": w.y_km, "state": w.state, "bubble_active": w.bubble_active}
