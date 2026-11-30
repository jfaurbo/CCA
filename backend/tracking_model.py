"""Stage 1b.v2 + Phase 1c.1 behind-picket tracking, max-spacing handoff, AOU, and acoustic comms.

Pure Python calculation module cleanly separated from HTTP/web transport.
- Core sizing rule: maximize deployment spacing / range while effective [ASM-028].
- Post-exit AOU growth: bounded at r_0 inside P-01/P-02, linear only after t_exp [ASM-011, ASM-012].
- Affordable-mass active-capable / best-mode behind-picket trackers [ASM-029].
- Underwater acoustic comms (R_comms) & heading-uncertainty (±Δψ) bounded tapering [ASM-030].
- Cost models, range/endurance cutoffs, and Wave-2 subs deferred to Stage 2+ [ASM-007, ASM-008, ASM-016, ASM-027].
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any

from backend.assumptions import (
    DEFAULT_R0_AOU_KM,
    DEFAULT_T_CUE_MIN,
    DEFAULT_T_RECOVER_MIN,
    DEFAULT_TRACKER_ARCHETYPE_ID,
    HANDOFF_TARGET_MARGIN_S,
    HELO_DIP_CYCLE_S,
    HELO_PAIR_SIZE,
    KNOTS_TO_KMH,
    OVERLAP_SPACING_FACTOR,
    STATIC_SENSOR_MIN_DWELL_S,
    TRACKER_ARCHETYPES,
    UUV_MIN_LEG_DWELL_S,
)
from backend.barrier_model import BarrierResult, ModelWarning, sub_position_at_time


@dataclass(frozen=True)
class TrackingInput:
    """Behind-picket tracking inputs (shared cue/recovery params + active archetype)."""

    archetype_id: str = DEFAULT_TRACKER_ARCHETYPE_ID
    r0_aou_km: float = DEFAULT_R0_AOU_KM.value  # [ASM-011]
    t_cue_min: float = DEFAULT_T_CUE_MIN.value  # [ASM-012]
    t_recover_min: float = DEFAULT_T_RECOVER_MIN.value  # [ASM-021]
    # Optional per-archetype overrides (None => preset default)
    v_sprint_knots: float | None = None
    v_track_knots: float | None = None
    r_track_km: float | None = None
    r_comms_km: float | None = None  # [ASM-030] UUV underwater acoustic comms range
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
    # States: "READY" | "STANDBY" | "TRANSITING" | "ENGAGED" | "DIPPING" | "COMM_SURFACE" | "RECOVERING" | "EXPENDED" | "DISENGAGED"
    state: str
    bubble_active: bool = False


@dataclass(frozen=True)
class AnimatedVehicle:
    """Self-contained kinematic track for an individual behind-picket vehicle or field peer."""

    id: str
    label: str
    kind: str  # "usv" | "crewed_ssk" | "helo" | "mpa" | "rocket" | "uuv" | "uuv_peer"
    color_slot: int
    r_bubble_km: float
    waypoints: list[Waypoint]


@dataclass(frozen=True)
class FieldNode:
    """Static background standby context marker."""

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
class CommsLink:
    """Underwater acoustic comms relay link between adjacent field tiers [ASM-030]."""

    from_id: str
    to_id: str
    from_x_km: float
    from_y_km: float
    to_x_km: float
    to_y_km: float
    distance_km: float
    t_start_s: float
    t_end_s: float


@dataclass(frozen=True)
class TrackingResult:
    """Complete behind-picket feasibility, max-spacing sizing, post-exit AOU, handoff & comms."""

    archetype_id: str
    archetype_name: str
    mode: str
    sensor_type: str
    speculative: bool
    platform_group_id: str  # [ASM-026] Co-location hook for future bundling
    assumption_id: str
    stage2_note: str | None
    # Active resolved parameters
    y_horizon_start_km: float
    y_horizon_end_km: float
    r0_aou_km: float
    t_cue_s: float
    t_recover_s: float
    v_sprint_knots: float
    v_track_knots: float
    r_track_nom_km: float
    r_track_eff_km: float
    r_comms_km: float | None
    standby_offset_km: float
    # Feasibility across all 6 archetypes [ASM-010]
    feasible: bool
    feasibility_reason: str
    archetype_feasibility: dict[str, ArchetypeFeasibility]
    # Handoff & post-exit AOU evaluation [ASM-011, ASM-012, ASM-028]
    handoff_pass: bool
    post_exit_reacq: bool
    handoff_status: str  # "PASS" | "FAIL_LATE_ARRIVAL" | "FAIL_NO_BARRIER_CUE" | "FAIL_INFEASIBLE_SPEED"
    handoff_summary: str
    t_arrive_s: float
    t_handoff_s: float
    t_max_handoff_s: float
    handoff_margin_s: float
    handoff_x_km: float
    handoff_y_km: float
    r_aou_at_handoff_km: float
    r_aou_at_exit_km: float
    # Calculated behind-picket sizing [ASM-017, ASM-018, ASM-021, ASM-028, ASM-030]
    optimal_lateral_spacing_km: float
    calculated_behind_stations: int
    calculated_total_assets: int
    calculated_sizing_summary: str
    uuv_tier_counts: list[int]
    uuv_initial_spacing_km: float | None
    uuv_respaced_spacing_km: float | None
    uuv_leg_dwell_min: float | None
    uuv_comm_surface_min: float | None
    uuv_comms_linked: bool | None
    expendable_rounds_or_buoys: int
    # Animated tracks & spatial context
    launch_x_km: float
    launch_y_km: float
    vehicles: list[AnimatedVehicle]
    field_nodes: list[FieldNode]
    sensor_drops: list[SensorDropEvent]
    comms_links: list[CommsLink]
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
        "r_comms_km": get_val("r_comms_km", 0.0),
        "standby_offset_km": get_val("standby_offset_km"),
    }


def _effective_bubble_km(
    r_track_nom_km: float,
    sensor_type: str,
    acoustic_multiplier: float,
) -> float:
    """Compute active-capable / best-mode tracking bubble R_track_eff [ASM-009, ASM-029].

    - Active dipping sonar stays at nominal active radius R_track_nom.
    - Best-mode (active/passive) uses max(R_active, R_passive(v_sub)) = R_track_nom * max(1.0, k(v_sub)).
    """
    if sensor_type == "active dipping":
        return r_track_nom_km
    return r_track_nom_km * max(1.0, acoustic_multiplier)


def compute_aou_radius_km(
    r0_aou_km: float,
    v_sub_km_s: float,
    t_s: float,
    t_exp_s: float = 0.0,
) -> float:
    """Bounded AOU inside passive picket [0, t_exp]; linear growth only after exit t_exp [ASM-011]."""
    if t_s < 0.0:
        return 0.0
    if t_s <= t_exp_s:
        return r0_aou_km
    return r0_aou_km + (v_sub_km_s * (t_s - t_exp_s))


def compute_even_respace_spacing_km(corridor_width_km: float, original_count: int) -> float:
    """Evenly re-space remaining active units across corridor W after 1 unit departs/expends [ASM-021]."""
    remaining = max(1, original_count - 1)
    return corridor_width_km / remaining


def _solve_linear_segment_intercept_s(
    launch_x_km: float,
    launch_y_km: float,
    t_launch_s: float,
    v_int_km_s: float,
    ref_x_km: float,
    ref_y_km: float,
    vx_km_s: float,
    vy_km_s: float,
    t_seg_start_s: float,
    t_seg_end_s: float | None = None,
) -> float | None:
    """Solve exact O(1) intercept t >= max(t_launch_s, t_seg_start_s) against a linear target segment."""
    # Target position for t in [t_seg_start_s, t_seg_end_s]:
    #   P(t) = (ref_x + vx * (t - t_seg_start), ref_y + vy * (t - t_seg_start))
    # Let tau = t - t_launch_s >= max(0, t_seg_start_s - t_launch_s).
    # Then P(t_launch + tau) = (x0 + vx * tau, y0 + vy * tau)
    dt_ref = t_launch_s - t_seg_start_s
    x0 = ref_x_km + vx_km_s * dt_ref
    y0 = ref_y_km + vy_km_s * dt_ref
    dx = x0 - launch_x_km
    dy = y0 - launch_y_km

    tau_min = max(0.0, t_seg_start_s - t_launch_s)
    tau_max = None if t_seg_end_s is None else max(0.0, t_seg_end_s - t_launch_s)

    v_tgt_sq = vx_km_s * vx_km_s + vy_km_s * vy_km_s
    a = v_tgt_sq - (v_int_km_s * v_int_km_s)
    b = 2.0 * (dx * vx_km_s + dy * vy_km_s)
    c = dx * dx + dy * dy

    if c <= 1e-12 and tau_min <= 1e-9:
        return t_launch_s

    candidates: list[float] = []
    if abs(a) <= 1e-15:
        if abs(b) > 1e-15:
            candidates.append(-c / b)
    else:
        disc = (b * b) - (4.0 * a * c)
        if disc >= 0.0:
            sq = math.sqrt(disc)
            candidates.append((-b - sq) / (2.0 * a))
            candidates.append((-b + sq) / (2.0 * a))

    valid = []
    for tau in candidates:
        if tau < tau_min - 1e-6:
            continue
        if tau_max is not None and tau > tau_max + 1e-6:
            continue
        valid.append(max(tau_min, tau))

    if not valid:
        return None
    return t_launch_s + min(valid)


def solve_piecewise_intercept_time_s(
    launch_x_km: float,
    launch_y_km: float,
    barrier: BarrierResult,
    v_interceptor_km_s: float,
    t_launch_s: float,
    t_evade_start_s: float | None = None,
) -> float:
    """Closed-form O(1) intercept against the submarine's piecewise angled/evasive trajectory [ASM-012, ASM-030]."""
    tl = barrier.timeline
    v_seg = tl.v_evade_km_s if (t_evade_start_s is not None and t_launch_s >= t_evade_start_s) else tl.v_km_s
    psi_rad = math.radians(tl.sub_exit_heading_deg)
    sin_p = math.sin(psi_rad)
    cos_p = math.cos(psi_rad)

    if v_interceptor_km_s <= v_seg:
        # Cannot overtake along parallel/diverging ray; fallback to direct dash toward current sub position
        sx, sy = sub_position_at_time(barrier, t_launch_s, t_evade_start_s=t_evade_start_s)
        return t_launch_s + math.hypot(sx - launch_x_km, sy - launch_y_km) / max(v_interceptor_km_s, 1e-6)

    # Segment 1: inside/before barrier exit (t <= t_exp, straight South)
    if t_launch_s <= tl.t_exp_s:
        sx1, sy1 = sub_position_at_time(barrier, t_launch_s, t_evade_start_s=t_evade_start_s)
        t_hit_1 = _solve_linear_segment_intercept_s(
            launch_x_km=launch_x_km,
            launch_y_km=launch_y_km,
            t_launch_s=t_launch_s,
            v_int_km_s=v_interceptor_km_s,
            ref_x_km=sx1,
            ref_y_km=sy1,
            vx_km_s=0.0,
            vy_km_s=v_seg,
            t_seg_start_s=t_launch_s,
            t_seg_end_s=tl.t_exp_s,
        )
        if t_hit_1 is not None:
            return t_hit_1

    # Segment 2: post-exit angled ray (t >= max(t_launch_s, t_exp), heading ψ)
    t_seg2 = max(t_launch_s, tl.t_exp_s)
    sx2, sy2 = sub_position_at_time(barrier, t_seg2, t_evade_start_s=t_evade_start_s)
    t_hit_2 = _solve_linear_segment_intercept_s(
        launch_x_km=launch_x_km,
        launch_y_km=launch_y_km,
        t_launch_s=t_launch_s,
        v_int_km_s=v_interceptor_km_s,
        ref_x_km=sx2,
        ref_y_km=sy2,
        vx_km_s=v_seg * sin_p,
        vy_km_s=v_seg * cos_p,
        t_seg_start_s=t_seg2,
        t_seg_end_s=None,
    )
    if t_hit_2 is not None:
        return t_hit_2

    return t_launch_s + math.hypot(sx2 - launch_x_km, sy2 - launch_y_km) / max(v_interceptor_km_s, 1e-6)


def sub_time_and_x_at_depth(
    barrier: BarrierResult,
    y_km: float,
    t_evade_start_s: float | None = None,
) -> tuple[float, float]:
    """Closed-form O(1) (t_s, x_km) when submarine reaches North-South depth y_km."""
    tl = barrier.timeline
    v0 = tl.v_km_s
    ve = tl.v_evade_km_s if t_evade_start_s is not None else v0
    psi_rad = math.radians(tl.sub_exit_heading_deg)
    sin_p = math.sin(psi_rad)
    cos_p = max(0.5, math.cos(psi_rad))

    # Position at t_exp (exit)
    x_exit, y_exit = sub_position_at_time(barrier, tl.t_exp_s, t_evade_start_s=t_evade_start_s)

    if y_km <= y_exit:
        # Straight South segment
        if t_evade_start_s is None:
            t_y = (y_km - tl.y_entry_km) / v0
        else:
            _, y_ev = sub_position_at_time(barrier, t_evade_start_s, t_evade_start_s=None)
            if y_km <= y_ev:
                t_y = (y_km - tl.y_entry_km) / v0
            else:
                t_y = t_evade_start_s + (y_km - y_ev) / ve
        return (t_y, tl.x_track_km)

    # Post-exit angled segment along ψ
    dy_post = y_km - y_exit
    dist_post = dy_post / cos_p
    x_y = x_exit + dist_post * sin_p

    if t_evade_start_s is None:
        t_y = tl.t_exp_s + dist_post / v0
    elif t_evade_start_s <= tl.t_exp_s:
        t_y = tl.t_exp_s + dist_post / ve
    else:
        dist_before_evade = v0 * (t_evade_start_s - tl.t_exp_s)
        if dist_post <= dist_before_evade:
            t_y = tl.t_exp_s + dist_post / v0
        else:
            t_y = t_evade_start_s + (dist_post - dist_before_evade) / ve

    return (t_y, x_y)


def evaluate_archetype_feasibility(
    archetype_id: str,
    v_sub_knots: float,
    acoustic_multiplier: float,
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
        acoustic_multiplier,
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


def evaluate_tracking(
    barrier: BarrierResult,
    tracking_input: TrackingInput,
) -> TrackingResult:
    """Evaluate behind-picket feasibility, max-spacing sizing, post-exit AOU, handoff & comms."""
    arch_id = tracking_input.archetype_id
    if arch_id not in TRACKER_ARCHETYPES:
        raise ValueError(f"Unknown tracker archetype: {arch_id}")
    if tracking_input.r0_aou_km < 0.0:
        raise ValueError("r0_aou_km must be non-negative.")
    if tracking_input.t_cue_min < 0.0:
        raise ValueError("t_cue_min must be non-negative.")
    if tracking_input.t_recover_min <= 0.0:
        raise ValueError("t_recover_min must be strictly positive.")

    spec = TRACKER_ARCHETYPES[arch_id]
    params = _resolve_archetype_params(arch_id, tracking_input)

    v_sprint_kt = params["v_sprint_knots"]
    v_track_kt = params["v_track_knots"]
    r_track_nom_km = params["r_track_km"]
    r_comms_val = params["r_comms_km"] if "r_comms_km" in spec["params"] else None
    standby_offset_km = params["standby_offset_km"]

    v_sprint_km_s = (v_sprint_kt * KNOTS_TO_KMH) / 3600.0
    v_sub_knots = barrier.v_sub_knots
    v_sub_km_s = barrier.timeline.v_km_s
    w_corridor_km = barrier.inputs.corridor_width_km
    y_picket_km = barrier.timeline.y_picket_km
    y_horizon_end_km = barrier.timeline.y_end_km
    x_track_km = barrier.timeline.x_track_km
    t_start_s = barrier.timeline.t_start_s
    t_exp_s = barrier.timeline.t_exp_s
    t_end_s = barrier.timeline.t_end_s
    t_cue_s = tracking_input.t_cue_min * 60.0
    t_recover_s = tracking_input.t_recover_min * 60.0  # [ASM-021]
    heading_unc_deg = barrier.inputs.heading_uncertainty_deg

    # 1. Dynamic feasibility across ALL 6 archetypes [ASM-010, ASM-029]
    all_feasibility: dict[str, ArchetypeFeasibility] = {}
    for aid in TRACKER_ARCHETYPES:
        all_feasibility[aid] = evaluate_archetype_feasibility(
            archetype_id=aid,
            v_sub_knots=v_sub_knots,
            acoustic_multiplier=barrier.acoustic_multiplier,
            overrides=tracking_input if aid == arch_id else None,
        )

    active_feas = all_feasibility[arch_id]
    r_track_eff_km = active_feas.r_track_eff_km
    mode = spec["mode"]

    # [ASM-011, ASM-012, ASM-028] Max effective handoff window including post-exit re-acquisition
    post_exit_reacq_window_s = max(0.0, (r_track_eff_km - tracking_input.r0_aou_km) / max(v_sub_km_s, 1e-9))
    t_max_handoff_s = t_exp_s + post_exit_reacq_window_s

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
    comms_links: list[CommsLink] = []
    uuv_tier_counts: list[int] = []
    uuv_initial_spacing_km: float | None = None
    uuv_respaced_spacing_km: float | None = None
    uuv_leg_dwell_min: float | None = None
    uuv_comm_surface_min: float | None = None
    uuv_comms_linked: bool | None = None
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
    handoff_y_km = barrier.timeline.y_entry_km

    if mode == "uuv_relay_field":
        # [ASM-014, ASM-018, ASM-021, ASM-030] Tapered UUV relay field with acoustic comms R_comms
        y_field_top = y_picket_km + standby_offset_km
        field_depth_km = max(1.0, y_horizon_end_km - y_field_top)
        dy_step = max(2.0, OVERLAP_SPACING_FACTOR * r_track_eff_km)
        n_rows = max(1, int(math.ceil(field_depth_km / dy_step)))
        dy_cell = field_depth_km / n_rows

        v_uuv_km_s = v_sprint_km_s
        r_comms_km = r_comms_val if r_comms_val is not None else 15.0
        uuv_comms_linked = dy_cell <= r_comms_km
        uuv_comm_surface_min = 0.0 if uuv_comms_linked else (t_recover_s / 60.0)
        uuv_leg_dwell_min = ((2.0 * r_track_eff_km) / max(v_sub_km_s, 1e-9)) / 60.0

        # [ASM-030] Underwater comms enables full trajectory-aware taper; unlinked bounds taper by tan(Δψ)
        raw_taper_slope = v_uuv_km_s / max(v_sub_km_s, 1e-9)
        if uuv_comms_linked:
            taper_slope = raw_taper_slope
        else:
            taper_slope = max(0.0, raw_taper_slope - math.tan(math.radians(heading_unc_deg)))
            warnings.append(
                ModelWarning(
                    code="UUV_COMMS_UNLINKED",
                    severity="info",
                    assumption_id="ASM-030",
                    message=(
                        f"Tier spacing ({dy_cell:.1f} km) exceeds acoustic comms R_comms ({r_comms_km:.1f} km). "
                        f"UUVs must surface for comms and tapering is capped by ±{heading_unc_deg:.0f}° heading uncertainty."
                    ),
                )
            )

        # First tier handoff timing (determines when sub enters active tracking & starts evasive sprint)
        first_y = y_field_top + 0.5 * dy_cell
        t_first_enter, _ = sub_time_and_x_at_depth(barrier, max(y_picket_km, first_y - r_track_eff_km), t_evade_start_s=None)
        t_first_acq = max(0.0, t_first_enter)
        t_arrive_s = t_first_acq
        t_handoff_s = t_first_acq
        handoff_x_km, handoff_y_km = sub_position_at_time(barrier, t_handoff_s, t_evade_start_s=None)
        launch_x_km = handoff_x_km
        launch_y_km = first_y

        handoff_will_pass = (
            (not barrier.has_coverage_gap)
            and barrier.delta_x_min_km > 0.0
            and active_feas.feasible
            and t_handoff_s <= t_max_handoff_s
        )
        t_evade_s = t_handoff_s if handoff_will_pass else None

        vis_half_w = max(barrier.d_km * 1.25, barrier.r_eff_km * 2.1, 32.0)
        tier_intercept_meta: list[tuple[str, float, float, float, float]] = []

        for r in range(n_rows):
            y_r = y_field_top + (r + 0.5) * dy_cell
            delta_y_r = max(0.0, y_r - y_picket_km)

            # [ASM-018, ASM-028, ASM-030] Effective capture half-width maximizes tier spacing
            r_capture_r = r_track_eff_km + delta_y_r * taper_slope
            s_lat_r = max(1.0, OVERLAP_SPACING_FACTOR * r_capture_r)
            n_cols_r = max(1, int(math.ceil(w_corridor_km / s_lat_r)))
            uuv_tier_counts.append(n_cols_r)

            s_init_r = w_corridor_km / n_cols_r
            s_respaced_r = compute_even_respace_spacing_km(w_corridor_km, n_cols_r)  # [ASM-021]
            if r == 0:
                uuv_initial_spacing_km = s_init_r
                uuv_respaced_spacing_km = s_respaced_r

            # Intercept target along actual turned/evading submarine trajectory
            t_center_r, x_target_r = sub_time_and_x_at_depth(barrier, y_r, t_evade_start_s=t_evade_s)
            t_acq, _ = sub_time_and_x_at_depth(barrier, max(barrier.timeline.y_entry_km, y_r - r_track_eff_km), t_evade_start_s=t_evade_s)
            t_rel, _ = sub_time_and_x_at_depth(barrier, y_r + r_track_eff_km, t_evade_start_s=t_evade_s)
            t_acq = max(0.0, t_acq)
            t_rel = max(t_acq + 15.0, t_rel)
            t_surf_end = t_rel + t_recover_s

            max_shift_km = max(0.0, delta_y_r * taper_slope * 0.72)
            start_offset_km = 0.0 if r == 0 else min(0.45 * s_lat_r, max_shift_km)
            x_start_r = x_target_r + (((-1.0) ** r) * start_offset_km)

            glide_s = abs(x_target_r - x_start_r) / max(v_uuv_km_s, 1e-6)
            t_move_start = max(t_cue_s, min(t_acq - glide_s, t_acq)) if r > 0 else t_cue_s
            t_move_end = min(t_acq, t_move_start + glide_s) if r > 0 else t_acq

            uuv_wps = [
                Waypoint(t_s=t_start_s, x_km=x_start_r, y_km=y_r, state="READY", bubble_active=False),
            ]
            if abs(x_target_r - x_start_r) > 0.2 and t_move_end > t_move_start:
                uuv_wps.append(
                    Waypoint(t_s=t_move_start, x_km=x_start_r, y_km=y_r, state="READY", bubble_active=False)
                )
                uuv_wps.append(
                    Waypoint(t_s=t_move_end, x_km=x_target_r, y_km=y_r, state="TRANSITING", bubble_active=False)
                )
            uuv_wps.append(
                Waypoint(t_s=t_acq, x_km=x_target_r, y_km=y_r, state="ENGAGED", bubble_active=True)
            )
            if uuv_comms_linked and r + 1 < n_rows:
                # Relays heading acoustically underwater to next tier without needing immediate comm-surface
                uuv_wps.append(
                    Waypoint(t_s=t_rel, x_km=x_target_r, y_km=y_r, state="DISENGAGED", bubble_active=False)
                )
                uuv_wps.append(
                    Waypoint(t_s=max(t_end_s, t_rel + 1.0), x_km=x_target_r, y_km=y_r, state="DISENGAGED", bubble_active=False)
                )
            else:
                # Unlinked (or terminal tier): surfaces to relay contact [ASM-014, ASM-030]
                uuv_wps.append(
                    Waypoint(t_s=t_rel, x_km=x_target_r, y_km=y_r, state="COMM_SURFACE", bubble_active=False)
                )
                uuv_wps.append(
                    Waypoint(t_s=t_surf_end, x_km=x_target_r, y_km=y_r, state="DISENGAGED", bubble_active=False)
                )
                uuv_wps.append(
                    Waypoint(t_s=max(t_end_s, t_surf_end + 1.0), x_km=x_target_r, y_km=y_r, state="DISENGAGED", bubble_active=False)
                )

            uuv_id = f"UUV-T{r + 1}"
            vehicles.append(
                AnimatedVehicle(
                    id=uuv_id,
                    label=uuv_id,
                    kind="uuv",
                    color_slot=r % 2,
                    r_bubble_km=r_track_eff_km,
                    waypoints=uuv_wps,
                )
            )
            tier_intercept_meta.append((uuv_id, x_target_r, y_r, t_acq, t_rel))

            # [ASM-021] Even gap re-spacing across remaining active peer UUVs in tier r
            t_depart = t_move_start if abs(x_target_r - x_start_r) > 0.2 else t_rel
            k_side = 1
            while k_side <= 3:
                x0_pos = x_start_r + k_side * s_lat_r
                x0_neg = x_start_r - k_side * s_lat_r
                s_local_respaced = s_lat_r * (s_respaced_r / max(s_init_r, 1e-6))
                x1_pos = x_start_r + (k_side - 0.5) * s_local_respaced
                x1_neg = x_start_r - (k_side - 0.5) * s_local_respaced

                added_any = False
                for side_tag, x0_p, x1_p in (("R", x0_pos, x1_pos), ("L", x0_neg, x1_neg)):
                    if abs(x0_p) <= vis_half_w:
                        shift_s = abs(x1_p - x0_p) / max(v_uuv_km_s, 1e-6)
                        t_respace_end = t_depart + max(t_recover_s, shift_s)
                        peer_wps = [
                            Waypoint(t_s=t_start_s, x_km=x0_p, y_km=y_r, state="READY", bubble_active=False),
                            Waypoint(t_s=t_depart, x_km=x0_p, y_km=y_r, state="RECOVERING", bubble_active=False),
                            Waypoint(t_s=t_respace_end, x_km=x1_p, y_km=y_r, state="READY", bubble_active=False),
                            Waypoint(t_s=max(t_end_s, t_respace_end + 1.0), x_km=x1_p, y_km=y_r, state="READY", bubble_active=False),
                        ]
                        vehicles.append(
                            AnimatedVehicle(
                                id=f"UUV-T{r + 1}{side_tag}{k_side}",
                                label=f"T{r + 1}{side_tag}{k_side}",
                                kind="uuv_peer",
                                color_slot=r % 2,
                                r_bubble_km=r_track_eff_km,
                                waypoints=peer_wps,
                            )
                        )
                        added_any = True
                if not added_any:
                    break
                k_side += 1

        # Build underwater acoustic comms links between linked adjacent tiers [ASM-030]
        if uuv_comms_linked and handoff_will_pass:
            for r in range(len(tier_intercept_meta) - 1):
                id_a, xa, ya, t_acq_a, t_rel_a = tier_intercept_meta[r]
                id_b, xb, yb, t_acq_b, _ = tier_intercept_meta[r + 1]
                dist_ab = math.hypot(xb - xa, yb - ya)
                if dist_ab <= r_comms_km:
                    comms_links.append(
                        CommsLink(
                            from_id=id_a,
                            to_id=id_b,
                            from_x_km=xa,
                            from_y_km=ya,
                            to_x_km=xb,
                            to_y_km=yb,
                            distance_km=dist_ab,
                            t_start_s=t_acq_a,
                            t_end_s=max(t_rel_a, t_acq_b),
                        )
                    )

        optimal_lateral_spacing_km = OVERLAP_SPACING_FACTOR * r_track_eff_km
        calculated_behind_stations = uuv_tier_counts[0] if uuv_tier_counts else 0
        calculated_total_assets = sum(uuv_tier_counts)
        taper_str = " → ".join(str(c) for c in uuv_tier_counts[:5])
        if len(uuv_tier_counts) > 5:
            taper_str += " → …"
        comms_tag = "acoustic relay" if uuv_comms_linked else "comm-surface"
        calculated_sizing_summary = f"{calculated_total_assets} UUVs ({taper_str} / tier · {comms_tag})"

    else:
        # [ASM-012, ASM-017, ASM-028] Maximize behind-picket deployment spacing up to t_max_handoff_s
        y_stn = y_picket_km + standby_offset_km
        t_margin_s = min(HANDOFF_TARGET_MARGIN_S, 0.12 * max(t_max_handoff_s, 1.0))
        t_target_s = max(t_cue_s, t_max_handoff_s - t_margin_s)
        x_target_km, y_target_km = sub_position_at_time(barrier, t_target_s, t_evade_start_s=None)
        tau_avail_s = t_target_s - t_cue_s
        reach_km = max(0.0, v_sprint_km_s * tau_avail_s)
        dy_km = y_stn - y_target_km

        if not barrier.has_coverage_gap and tau_avail_s > 0.0 and reach_km > abs(dy_km):
            dx_max_km = math.sqrt((reach_km * reach_km) - (dy_km * dy_km))
            optimal_lateral_spacing_km = max(1.0, 2.0 * dx_max_km)
            calculated_behind_stations = max(1, int(math.ceil(w_corridor_km / optimal_lateral_spacing_km)))
            dx_worst_km = min(dx_max_km, w_corridor_km / (2.0 * calculated_behind_stations))
        else:
            dx_max_km = 0.0
            optimal_lateral_spacing_km = 0.0
            calculated_behind_stations = 0
            dx_worst_km = 0.0

        launch_x_km = x_target_km + dx_worst_km
        launch_y_km = y_stn

        t_arrive_s = solve_piecewise_intercept_time_s(
            launch_x_km=launch_x_km,
            launch_y_km=launch_y_km,
            barrier=barrier,
            v_interceptor_km_s=v_sprint_km_s,
            t_launch_s=t_cue_s,
            t_evade_start_s=None,
        )
        t_handoff_s = t_arrive_s
        handoff_x_km, handoff_y_km = sub_position_at_time(barrier, t_handoff_s, t_evade_start_s=None)

        if dx_worst_km > 1.0 and mode not in ("air_sonobuoy", "rocket_sensor"):
            field_nodes.append(
                FieldNode(
                    id="STN-NEIGHBOR",
                    x_km=x_target_km - dx_worst_km,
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
            and t_handoff_s <= t_max_handoff_s
        )
        t_evade_s = t_handoff_s if handoff_will_pass else None

        if mode == "helo_dipping":
            # [ASM-013] True 2-helo alternating dipping leapfrog (HELO-A & HELO-B) along turned track
            calculated_total_assets = calculated_behind_stations * HELO_PAIR_SIZE
            calculated_sizing_summary = (
                f"{calculated_behind_stations} pair(s) · {calculated_total_assets} helos "
                f"(S_lat {optimal_lateral_spacing_km:.0f} km)"
                if calculated_behind_stations > 0
                else "Cannot reach within re-acq window"
            )

            hop_km = max(2.0, 1.45 * r_track_eff_km)
            dip_pts: list[tuple[float, float]] = []
            cur_y = handoff_y_km
            while cur_y <= y_horizon_end_km + 0.5 and len(dip_pts) < 16:
                _, dx_dip = sub_time_and_x_at_depth(barrier, cur_y, t_evade_start_s=t_evade_s)
                dip_pts.append((dx_dip, cur_y))
                cur_y += hop_km
            if not dip_pts:
                dip_pts = [(handoff_x_km, handoff_y_km)]

            dip_starts: list[float] = []
            dip_ends: list[float] = []
            for k, (_, dy_dip) in enumerate(dip_pts):
                t_enter, _ = sub_time_and_x_at_depth(
                    barrier,
                    max(barrier.timeline.y_entry_km, dy_dip - r_track_eff_km),
                    t_evade_start_s=t_evade_s,
                )
                t_start_k = t_arrive_s if k == 0 else max(t_arrive_s, t_enter - 40.0)
                dip_starts.append(t_start_k)

            for k, (_, dy_dip) in enumerate(dip_pts):
                if k + 1 < len(dip_pts):
                    t_end_k = max(dip_starts[k] + 60.0, dip_starts[k + 1] + 60.0)
                else:
                    t_exit_h, _ = sub_time_and_x_at_depth(barrier, y_horizon_end_km, t_evade_start_s=t_evade_s)
                    t_end_k = max(dip_starts[k] + 60.0, t_exit_h)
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
                    wps.append(
                        Waypoint(t_s=t_arrive_s, x_km=handoff_x_km + side_sign * 2.0, y_km=handoff_y_km, state="DISENGAGED", bubble_active=False)
                    )
                    wps.append(
                        Waypoint(t_s=max(t_end_s, t_arrive_s + 1.0), x_km=handoff_x_km + side_sign * 2.0, y_km=handoff_y_km, state="DISENGAGED", bubble_active=False)
                    )
                else:
                    my_dips = [k for k in range(len(dip_pts)) if k % 2 == helo_idx]
                    prev_x, prev_y, prev_t = hx0, hy0, t_cue_s
                    for idx_in_list, k in enumerate(my_dips):
                        dx_dip, dy_dip = dip_pts[k]
                        t_ds = dip_starts[k]
                        t_de = dip_ends[k]

                        if idx_in_list == 0:
                            flight_s = math.hypot(dx_dip - prev_x, dy_dip - prev_y) / max(v_sprint_km_s, 1e-6)
                            t_launch_helo = max(t_cue_s, t_ds - flight_s)
                            if t_launch_helo > t_cue_s + 1.0:
                                wps.append(Waypoint(t_s=t_launch_helo, x_km=prev_x, y_km=prev_y, state="STANDBY", bubble_active=False))
                            wps.append(Waypoint(t_s=t_ds, x_km=dx_dip, y_km=dy_dip, state="DIPPING", bubble_active=True))
                        else:
                            t_mid = 0.5 * (prev_t + t_ds)
                            arc_x = 0.5 * (prev_x + dx_dip) + side_sign * max(6.5, r_track_eff_km * 1.15)
                            arc_y = 0.5 * (prev_y + dy_dip)
                            wps.append(Waypoint(t_s=t_mid, x_km=arc_x, y_km=arc_y, state="TRANSITING", bubble_active=False))
                            wps.append(Waypoint(t_s=t_ds, x_km=dx_dip, y_km=dy_dip, state="DIPPING", bubble_active=True))

                        next_state = "TRANSITING" if idx_in_list + 1 < len(my_dips) else "DISENGAGED"
                        wps.append(Waypoint(t_s=t_de, x_km=dx_dip, y_km=dy_dip, state=next_state, bubble_active=False))
                        prev_x, prev_y, prev_t = dx_dip, dy_dip, t_de

                    egress_x = prev_x + side_sign * 8.0
                    egress_y = min(y_horizon_end_km, prev_y + 4.0)
                    t_egress = min(t_end_s, prev_t + 240.0)
                    if t_egress > prev_t + 1.0:
                        wps.append(Waypoint(t_s=t_egress, x_km=egress_x, y_km=egress_y, state="DISENGAGED", bubble_active=False))
                    wps.append(Waypoint(t_s=max(t_end_s, t_egress + 1.0), x_km=egress_x, y_km=egress_y, state="DISENGAGED", bubble_active=False))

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
            unit_word = "USV" if arch_id == "usv" else "hull"
            calculated_total_assets = calculated_behind_stations
            calculated_sizing_summary = (
                f"{calculated_total_assets} {unit_word}(s) across W (S_lat {optimal_lateral_spacing_km:.0f} km)"
                if calculated_total_assets > 0
                else "Cannot reach within re-acq window"
            )

            veh_label = "USV-01" if arch_id == "usv" else "ESCORT-01"
            veh_kind = "usv" if arch_id == "usv" else "crewed_ssk"
            wps = [
                Waypoint(t_s=t_start_s, x_km=launch_x_km, y_km=launch_y_km, state="STANDBY", bubble_active=False),
                Waypoint(t_s=t_cue_s, x_km=launch_x_km, y_km=launch_y_km, state="TRANSITING", bubble_active=False),
            ]
            if handoff_will_pass:
                wps.append(Waypoint(t_s=t_arrive_s, x_km=handoff_x_km, y_km=handoff_y_km, state="ENGAGED", bubble_active=True))
                # If handoff occurs before t_exp, add exit-turn waypoint so tracker bends along ψ cleanly!
                if t_arrive_s < t_exp_s:
                    x_ex, y_ex = sub_position_at_time(barrier, t_exp_s, t_evade_start_s=t_evade_s)
                    wps.append(Waypoint(t_s=t_exp_s, x_km=x_ex, y_km=y_ex, state="ENGAGED", bubble_active=True))
                t_horizon, x_horizon = sub_time_and_x_at_depth(barrier, y_horizon_end_km, t_evade_start_s=t_evade_s)
                wps.append(
                    Waypoint(
                        t_s=max(t_arrive_s + 1.0, t_horizon),
                        x_km=x_horizon,
                        y_km=y_horizon_end_km,
                        state="DISENGAGED",
                        bubble_active=False,
                    )
                )
            else:
                wps.append(Waypoint(t_s=t_arrive_s, x_km=handoff_x_km, y_km=min(y_horizon_end_km, handoff_y_km), state="DISENGAGED", bubble_active=False))
                wps.append(Waypoint(t_s=max(t_end_s, t_arrive_s + 1.0), x_km=handoff_x_km, y_km=min(y_horizon_end_km, handoff_y_km), state="DISENGAGED", bubble_active=False))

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
            step_km = max(2.0, OVERLAP_SPACING_FACTOR * r_track_eff_km)
            remaining_km = max(0.0, y_horizon_end_km - handoff_y_km)
            track_tiers = max(1, int(math.ceil(remaining_km / step_km)) + 1)
            r_aou_arr = compute_aou_radius_km(tracking_input.r0_aou_km, v_sub_km_s, t_arrive_s, t_exp_s)
            aou_buoys = max(1, int(math.ceil(1.25 * ((r_aou_arr / max(r_track_eff_km, 0.5)) ** 2))))
            expendable_count = aou_buoys + max(0, track_tiers - 1)
            calculated_total_assets = calculated_behind_stations
            calculated_sizing_summary = (
                f"{calculated_total_assets} MPA · {expendable_count} buoys"
                if calculated_total_assets > 0
                else "Cannot reach within re-acq window"
            )

            vis_launch_y = min(launch_y_km, y_horizon_end_km + 14.0)
            vis_launch_x = max(-w_corridor_km * 0.4, min(w_corridor_km * 0.4, launch_x_km))
            wps = [
                Waypoint(t_s=t_start_s, x_km=vis_launch_x, y_km=vis_launch_y, state="STANDBY", bubble_active=False),
                Waypoint(t_s=t_cue_s, x_km=vis_launch_x, y_km=vis_launch_y, state="TRANSITING", bubble_active=False),
            ]
            for k in range(track_tiers):
                by = min(y_horizon_end_km, handoff_y_km + k * step_km)
                t_sub_at_by, bx = sub_time_and_x_at_depth(barrier, by, t_evade_start_s=t_evade_s)
                t_dep = t_arrive_s if k == 0 else max(t_arrive_s, t_sub_at_by - 45.0)
                t_rel, _ = sub_time_and_x_at_depth(barrier, by + r_track_eff_km, t_evade_start_s=t_evade_s)
                if handoff_will_pass or k == 0:
                    sensor_drops.append(
                        SensorDropEvent(
                            asset_id=f"BUOY-{k + 1:02d}",
                            kind="sonobuoy",
                            tier_index=k,
                            x_km=bx,
                            y_km=by,
                            r_bubble_km=r_track_eff_km,
                            t_launch_s=t_cue_s,
                            t_deploy_s=t_dep,
                            t_release_s=max(t_dep + 30.0, t_rel),
                        )
                    )
                    wps.append(
                        Waypoint(
                            t_s=t_dep,
                            x_km=bx + (2.5 if k % 2 == 0 else -2.5),
                            y_km=by,
                            state="ENGAGED" if handoff_will_pass else "DISENGAGED",
                            bubble_active=False,
                        )
                    )

            last_t = wps[-1].t_s
            wps.append(Waypoint(t_s=max(t_end_s, last_t + 60.0), x_km=vis_launch_x * 0.6, y_km=y_horizon_end_km + 6.0, state="DISENGAGED", bubble_active=False))
            vehicles.append(
                AnimatedVehicle(id="MPA-01", label="MPA-01", kind="mpa", color_slot=0, r_bubble_km=0.0, waypoints=wps)
            )

        elif mode == "rocket_sensor":
            step_km = max(2.0, OVERLAP_SPACING_FACTOR * r_track_eff_km)
            remaining_km = max(0.0, y_horizon_end_km - handoff_y_km)
            track_tiers = max(1, int(math.ceil(remaining_km / step_km)) + 1)
            r_aou_arr = compute_aou_radius_km(tracking_input.r0_aou_km, v_sub_km_s, t_arrive_s, t_exp_s)
            aou_salvo = max(1, int(math.ceil((r_aou_arr / max(r_track_eff_km, 0.5)) ** 2)))
            expendable_count = aou_salvo + max(0, track_tiers - 1)
            calculated_total_assets = calculated_behind_stations
            calculated_sizing_summary = (
                f"{calculated_total_assets} launcher · {expendable_count} rounds"
                if calculated_total_assets > 0
                else "Cannot reach within re-acq window"
            )

            vis_launch_y = min(launch_y_km, y_horizon_end_km + 14.0)
            vis_launch_x = max(-w_corridor_km * 0.4, min(w_corridor_km * 0.4, launch_x_km))
            for k in range(track_tiers):
                sy = min(y_horizon_end_km, handoff_y_km + k * step_km)
                t_sub_at_sy, sx = sub_time_and_x_at_depth(barrier, sy, t_evade_start_s=t_evade_s)
                t_splash = t_arrive_s if k == 0 else max(t_arrive_s, t_sub_at_sy - 25.0)
                flight_s = math.hypot(sx - launch_x_km, sy - launch_y_km) / max(v_sprint_km_s, 1e-6)
                t_launch = max(t_cue_s, t_splash - flight_s)
                t_rel, _ = sub_time_and_x_at_depth(barrier, sy + r_track_eff_km, t_evade_start_s=t_evade_s)
                if handoff_will_pass or k == 0:
                    sensor_drops.append(
                        SensorDropEvent(
                            asset_id=f"RKT-{k + 1:02d}",
                            kind="rocket_splash",
                            tier_index=k,
                            x_km=sx,
                            y_km=sy,
                            r_bubble_km=r_track_eff_km,
                            t_launch_s=t_launch,
                            t_deploy_s=t_splash,
                            t_release_s=max(t_splash + 30.0, t_rel),
                        )
                    )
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
                                Waypoint(t_s=t_splash, x_km=sx, y_km=sy, state="DISENGAGED", bubble_active=False),
                                Waypoint(t_s=max(t_end_s, t_splash + 1.0), x_km=sx, y_km=sy, state="DISENGAGED", bubble_active=False),
                            ],
                        )
                    )

    # 3. Handoff Pass/Fail Gate & Post-Exit AOU Metrics [ASM-011, ASM-012, ASM-028]
    r_aou_at_handoff_km = compute_aou_radius_km(tracking_input.r0_aou_km, v_sub_km_s, t_handoff_s, t_exp_s)
    r_aou_at_exit_km = compute_aou_radius_km(tracking_input.r0_aou_km, v_sub_km_s, t_exp_s, t_exp_s)
    handoff_margin_s = t_max_handoff_s - t_handoff_s
    post_exit_reacq = False

    if barrier.has_coverage_gap or barrier.delta_x_min_km <= 0.0:
        handoff_pass = False
        handoff_status = "FAIL_NO_BARRIER_CUE"
        handoff_summary = "Handoff FAILED: Passive barrier coverage gap produced no t=0 cue."
    elif not active_feas.feasible:
        handoff_pass = False
        handoff_status = "FAIL_INFEASIBLE_SPEED"
        handoff_summary = f"Handoff FAILED: {active_feas.reason}."
    elif t_handoff_s > t_max_handoff_s:
        handoff_pass = False
        handoff_status = "FAIL_LATE_ARRIVAL"
        late_min = abs(handoff_margin_s) / 60.0
        handoff_summary = (
            f"Handoff FAILED: Arrives {late_min:.1f}m past max re-acq window "
            f"(r_AOU {r_aou_at_handoff_km:.1f} km > R_track {r_track_eff_km:.1f} km)."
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
        post_exit_reacq = t_handoff_s > t_exp_s
        if post_exit_reacq:
            post_min = (t_handoff_s - t_exp_s) / 60.0
            handoff_summary = (
                f"Handoff PASS (post-exit re-acq): Captured +{post_min:.1f}m after barrier exit "
                f"(r_AOU {r_aou_at_handoff_km:.1f} ≤ R_track {r_track_eff_km:.1f} km)."
            )
        else:
            margin_exit_min = (t_exp_s - t_handoff_s) / 60.0
            handoff_summary = (
                f"Handoff PASS (in-barrier): Acquired {margin_exit_min:.1f}m before exit "
                f"(r_AOU = {r_aou_at_handoff_km:.1f} km)."
            )

    return TrackingResult(
        archetype_id=arch_id,
        archetype_name=spec["name"],
        mode=mode,
        sensor_type=spec["sensor_type"],
        speculative=spec["speculative"],
        platform_group_id=spec["platform_group_id"],
        assumption_id=spec["assumption_id"],
        stage2_note=spec.get("stage2_note"),
        y_horizon_start_km=y_picket_km,
        y_horizon_end_km=y_horizon_end_km,
        r0_aou_km=tracking_input.r0_aou_km,
        t_cue_s=t_cue_s,
        t_recover_s=t_recover_s,
        v_sprint_knots=v_sprint_kt,
        v_track_knots=v_track_kt,
        r_track_nom_km=r_track_nom_km,
        r_track_eff_km=r_track_eff_km,
        r_comms_km=r_comms_val,
        standby_offset_km=standby_offset_km,
        feasible=active_feas.feasible,
        feasibility_reason=active_feas.reason,
        archetype_feasibility=all_feasibility,
        handoff_pass=handoff_pass,
        post_exit_reacq=post_exit_reacq,
        handoff_status=handoff_status,
        handoff_summary=handoff_summary,
        t_arrive_s=t_arrive_s,
        t_handoff_s=t_handoff_s,
        t_max_handoff_s=t_max_handoff_s,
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
        uuv_initial_spacing_km=uuv_initial_spacing_km,
        uuv_respaced_spacing_km=uuv_respaced_spacing_km,
        uuv_leg_dwell_min=uuv_leg_dwell_min,
        uuv_comm_surface_min=uuv_comm_surface_min,
        uuv_comms_linked=uuv_comms_linked,
        expendable_rounds_or_buoys=expendable_count,
        launch_x_km=launch_x_km,
        launch_y_km=launch_y_km,
        vehicles=vehicles,
        field_nodes=field_nodes,
        sensor_drops=sensor_drops,
        comms_links=comms_links,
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
