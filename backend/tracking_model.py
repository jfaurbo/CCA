"""Behind-picket tracking: pre-acquisition search bubbles, 2D overlap + t_acquire,
strict leading/head-on intercepts (no tail-chase), optimal loiter AOOs covering pickets,
two-unit Left/Right pincer response, and underwater acoustic comms.

Pure Python calculation module cleanly separated from HTTP/web transport.
- Pre-acquisition sonar search bubbles & angle-agnostic 2D overlap + t_acquire [ASM-031].
- Strict leading intercept geometry (never chasing) & optimal loiter AOO placement [ASM-032].
- Two-sided pincer dispatch when ±Δψ exit cone exceeds single-unit coverage [ASM-032].
- Post-exit AOU growth: bounded at r_0 inside P-01/P-02, linear only after t_exp [ASM-011, ASM-012].
- Platform-agnostic capability taxonomy (Fixed Wing, Rotary Wing, Surface, Crewed Surface,
  Sub-Surface Slow/Fast, Rocket) [ASM-034].
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any

from backend.assumptions import (
    DEFAULT_R0_AOU_KM,
    DEFAULT_T_ACQUIRE_MIN,
    DEFAULT_T_CUE_MIN,
    DEFAULT_T_INTERROGATE_MIN,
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
    resolve_tracker_archetype_id,
)
from backend.barrier_model import BarrierResult, ModelWarning, sub_position_at_time


@dataclass(frozen=True)
class TrackingInput:
    """Behind-picket tracking inputs (shared cue/acquire/interrogate/recovery + active archetype)."""

    archetype_id: str = DEFAULT_TRACKER_ARCHETYPE_ID
    r0_aou_km: float = DEFAULT_R0_AOU_KM.value  # [ASM-011]
    t_cue_min: float = DEFAULT_T_CUE_MIN.value  # [ASM-012]
    t_acquire_min: float = DEFAULT_T_ACQUIRE_MIN.value  # [ASM-031]
    t_interrogate_min: float = DEFAULT_T_INTERROGATE_MIN.value  # [ASM-033]
    t_recover_min: float = DEFAULT_T_RECOVER_MIN.value  # [ASM-021]
    # Optional per-archetype overrides (None => preset default)
    v_sprint_knots: float | None = None
    v_track_knots: float | None = None
    r_track_km: float | None = None
    r_comms_km: float | None = None  # [ASM-030] Sub-Surface (Slow) underwater acoustic comms range
    standby_offset_km: float | None = None


@dataclass(frozen=True)
class ArchetypeFeasibility:
    """Dynamic kinematic & acquisition-dwell feasibility for a single tracking archetype [ASM-010, ASM-031]."""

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
    """Timestamped kinematic waypoint for smooth travel-path rendering and state transitions."""

    t_s: float
    x_km: float
    y_km: float
    # States: "READY" | "STANDBY" | "SEARCHING" | "TRANSITING" | "ACQUIRING" | "ENGAGED" | "DIPPING" | "COMM_SURFACE" | "RECOVERING" | "EXPENDED" | "DISENGAGED"
    state: str
    bubble_active: bool = False


@dataclass(frozen=True)
class AnimatedVehicle:
    """Self-contained kinematic track for an individual behind-picket vehicle or field peer."""

    id: str
    label: str
    kind: str  # "surface" | "crewed_surface" | "sub_surface_fast" | "helo" | "mpa" | "rocket" | "uuv" | "uuv_peer"
    color_slot: int
    r_bubble_km: float
    waypoints: list[Waypoint]


@dataclass(frozen=True)
class FieldNode:
    """Loiter Area of Operation (AOO) or static background standby marker."""

    id: str
    x_km: float
    y_km: float
    tier: int
    r_bubble_km: float
    is_responder: bool = False
    label: str = ""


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
    t_contact_s: float
    t_acquire_end_s: float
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
    """Complete behind-picket feasibility, leading loiter sizing, 2D overlap + t_acquire, pincer & comms."""

    archetype_id: str
    archetype_name: str
    mode: str
    sensor_type: str
    speculative: bool
    platform_group_id: str
    assumption_id: str
    stage2_note: str | None
    # Active resolved parameters
    y_horizon_start_km: float
    y_horizon_end_km: float
    r0_aou_km: float
    t_cue_s: float
    t_acquire_s: float
    t_interrogate_s: float
    t_recover_s: float
    v_sprint_knots: float
    v_track_knots: float
    r_track_nom_km: float
    r_track_eff_km: float
    r_comms_km: float | None
    standby_offset_km: float
    optimal_loiter_offset_km: float
    # Feasibility across all archetypes [ASM-010]
    feasible: bool
    feasibility_reason: str
    archetype_feasibility: dict[str, ArchetypeFeasibility]
    # Contact overlap, acquisition, handoff & post-exit AOU evaluation [ASM-011, ASM-012, ASM-031, ASM-033]
    handoff_pass: bool
    post_exit_reacq: bool
    handoff_status: str  # "PASS" | "FAIL_LATE_ARRIVAL" | "FAIL_NO_BARRIER_CUE" | "FAIL_INFEASIBLE_SPEED" | "FAIL_CANNOT_LEAD" | "FAIL_ACQUIRE_DWELL"
    handoff_summary: str
    t_arrive_s: float
    t_contact_s: float
    t_handoff_s: float
    t_engage_auth_s: float
    t_max_handoff_s: float
    handoff_margin_s: float
    contact_x_km: float
    contact_y_km: float
    handoff_x_km: float
    handoff_y_km: float
    r_aou_at_contact_km: float
    r_aou_at_handoff_km: float
    r_aou_at_exit_km: float
    # Calculated behind-picket loiter sizing & two-unit pincer [ASM-017, ASM-018, ASM-028, ASM-032]
    optimal_lateral_spacing_km: float
    station_spacing_km: float
    pickets_per_station: float
    responders_dispatched: int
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
    ov_arch = resolve_tracker_archetype_id(overrides.archetype_id) if overrides is not None else None
    use_overrides = overrides is not None and ov_arch == archetype_id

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
    """Compute active-capable / best-mode tracking bubble R_track_eff [ASM-009, ASM-029]."""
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


def sub_heading_unit_vector(barrier: BarrierResult, t_s: float) -> tuple[float, float]:
    """Submarine forward unit direction vector (ux, uy) at time t_s."""
    if t_s <= barrier.timeline.t_exp_s:
        return (0.0, 1.0)
    psi_rad = math.radians(barrier.timeline.sub_exit_heading_deg)
    return (math.sin(psi_rad), math.cos(psi_rad))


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
    lead_ahead_km: float = 0.0,
) -> float:
    """Closed-form O(1) intercept against a point `lead_ahead_km` IN FRONT OF the submarine [ASM-032]."""
    tl = barrier.timeline
    v_seg = tl.v_evade_km_s if (t_evade_start_s is not None and t_launch_s >= t_evade_start_s) else tl.v_km_s
    psi_rad = math.radians(tl.sub_exit_heading_deg)
    sin_p = math.sin(psi_rad)
    cos_p = math.cos(psi_rad)

    # Segment 1: inside/before barrier exit (t <= t_exp, straight South)
    if t_launch_s <= tl.t_exp_s:
        sx1, sy1 = sub_position_at_time(barrier, t_launch_s, t_evade_start_s=t_evade_start_s)
        t_hit_1 = _solve_linear_segment_intercept_s(
            launch_x_km=launch_x_km,
            launch_y_km=launch_y_km,
            t_launch_s=t_launch_s,
            v_int_km_s=v_interceptor_km_s,
            ref_x_km=sx1,
            ref_y_km=sy1 + lead_ahead_km,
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
        ref_x_km=sx2 + lead_ahead_km * sin_p,
        ref_y_km=sy2 + lead_ahead_km * cos_p,
        vx_km_s=v_seg * sin_p,
        vy_km_s=v_seg * cos_p,
        t_seg_start_s=t_seg2,
        t_seg_end_s=None,
    )
    if t_hit_2 is not None:
        return t_hit_2

    return t_launch_s + math.hypot(
        (sx2 + lead_ahead_km * sin_p) - launch_x_km,
        (sy2 + lead_ahead_km * cos_p) - launch_y_km,
    ) / max(v_interceptor_km_s, 1e-6)


def solve_circle_entry_exit_s(
    center_x_km: float,
    center_y_km: float,
    radius_km: float,
    barrier: BarrierResult,
    t_min_s: float = 0.0,
    t_evade_start_s: float | None = None,
) -> tuple[float | None, float | None]:
    """Exact O(1) 2D Euclidean overlap interval [t_enter, t_exit] of submarine with a stationary circle,
    regardless of approach or post-exit angle [ASM-031].
    """
    if radius_km <= 0.0:
        return (None, None)

    tl = barrier.timeline
    psi_rad = math.radians(tl.sub_exit_heading_deg)
    sin_p = math.sin(psi_rad)
    cos_p = math.cos(psi_rad)

    def _segment_interval(
        t_a: float,
        t_b: float | None,
        rx: float,
        ry: float,
        vx: float,
        vy: float,
    ) -> tuple[float, float] | None:
        # |(rx + vx*(t - t_a) - cx, ry + vy*(t - t_a) - cy)|^2 <= R^2
        dx = rx - center_x_km
        dy = ry - center_y_km
        a = vx * vx + vy * vy
        b = 2.0 * (dx * vx + dy * vy)
        c = dx * dx + dy * dy - radius_km * radius_km
        if a <= 1e-15:
            if c <= 0.0:
                return (t_a, t_b if t_b is not None else t_a + 1e6)
            return None
        disc = b * b - 4.0 * a * c
        if disc < 0.0:
            return None
        sq = math.sqrt(disc)
        tau1 = (-b - sq) / (2.0 * a)
        tau2 = (-b + sq) / (2.0 * a)
        seg_lo = max(t_a, t_min_s)
        seg_hi = t_b
        lo = max(seg_lo, t_a + tau1)
        hi = t_a + tau2 if seg_hi is None else min(seg_hi, t_a + tau2)
        if hi >= lo - 1e-6:
            return (lo, max(lo, hi))
        return None

    intervals: list[tuple[float, float]] = []
    # Segment 1: [t_start, t_exp] straight South along x = x_track_km
    v0 = tl.v_km_s
    if t_min_s <= tl.t_exp_s:
        sx0, sy0 = sub_position_at_time(barrier, 0.0, t_evade_start_s=None)
        iv1 = _segment_interval(0.0, tl.t_exp_s, sx0, sy0, 0.0, v0)
        if iv1 is not None:
            intervals.append(iv1)

    # Segment 2: [t_exp, inf) along heading ψ (splitting at t_evade_start_s if needed)
    sx_exp, sy_exp = sub_position_at_time(barrier, tl.t_exp_s, t_evade_start_s=t_evade_start_s)
    if t_evade_start_s is None or t_evade_start_s <= tl.t_exp_s:
        v_post = tl.v_evade_km_s if t_evade_start_s is not None else v0
        iv2 = _segment_interval(tl.t_exp_s, None, sx_exp, sy_exp, v_post * sin_p, v_post * cos_p)
        if iv2 is not None:
            intervals.append(iv2)
    else:
        iv2a = _segment_interval(tl.t_exp_s, t_evade_start_s, sx_exp, sy_exp, v0 * sin_p, v0 * cos_p)
        if iv2a is not None:
            intervals.append(iv2a)
        sx_ev, sy_ev = sub_position_at_time(barrier, t_evade_start_s, t_evade_start_s=t_evade_start_s)
        ve = tl.v_evade_km_s
        iv2b = _segment_interval(t_evade_start_s, None, sx_ev, sy_ev, ve * sin_p, ve * cos_p)
        if iv2b is not None:
            intervals.append(iv2b)

    if not intervals:
        return (None, None)
    return (min(iv[0] for iv in intervals), max(iv[1] for iv in intervals))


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

    x_exit, y_exit = sub_position_at_time(barrier, tl.t_exp_s, t_evade_start_s=t_evade_start_s)

    if y_km <= y_exit:
        if t_evade_start_s is None:
            t_y = (y_km - tl.y_entry_km) / v0
        else:
            _, y_ev = sub_position_at_time(barrier, t_evade_start_s, t_evade_start_s=None)
            if y_km <= y_ev:
                t_y = (y_km - tl.y_entry_km) / v0
            else:
                t_y = t_evade_start_s + (y_km - y_ev) / ve
        return (t_y, tl.x_track_km)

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
    t_acquire_s: float = 120.0,
    overrides: TrackingInput | None = None,
) -> ArchetypeFeasibility:
    """Evaluate dynamic kinematic & acquisition-dwell feasibility for an archetype at active v_sub [ASM-010, ASM-031]."""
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
            reason = f"Infeasible at {v_sub_knots:.1f} kt: transit {v_sprint_kt:.1f} kt ≤ v_sub"
        elif v_track_kt < v_sub_knots:
            feasible = False
            reason = f"Infeasible at {v_sub_knots:.1f} kt: v_track {v_track_kt:.1f} kt < v_sub"

    elif mode == "helo_dipping":
        hop_km = OVERLAP_SPACING_FACTOR * r_track_eff_km
        t_cycle_s = HELO_DIP_CYCLE_S + (hop_km / max(v_sprint_km_s, 1e-6))
        v_sustain_km_s = HELO_PAIR_SIZE * (hop_km / t_cycle_s)
        v_sustain_kt = (v_sustain_km_s * 3600.0) / KNOTS_TO_KMH
        min_dwell_s = max(STATIC_SENSOR_MIN_DWELL_S, t_acquire_s)
        max_by_acq = ((2.0 * r_track_eff_km) / (min_dwell_s / 3600.0)) / KNOTS_TO_KMH
        max_v_kt = min(v_sprint_kt, v_sustain_kt, max_by_acq)
        if v_sprint_kt <= v_sub_knots:
            feasible = False
            reason = f"Infeasible at {v_sub_knots:.1f} kt: dash {v_sprint_kt:.1f} kt ≤ v_sub"
        elif v_sustain_kt < v_sub_knots:
            feasible = False
            reason = (
                f"Infeasible at {v_sub_knots:.1f} kt: 2-unit leapfrog sustains "
                f"{v_sustain_kt:.1f} kt < v_sub"
            )
        elif (2.0 * r_track_eff_km) / max(v_sub_km_s, 1e-9) < t_acquire_s:
            feasible = False
            reason = f"Infeasible: sub exits dip bubble faster than t_acquire ({t_acquire_s / 60.0:.1f}m)"

    elif mode == "uuv_relay_field":
        leg_chord_km = OVERLAP_SPACING_FACTOR * r_track_eff_km
        t_dwell_s = leg_chord_km / max(v_sub_km_s, 1e-9)
        req_dwell_s = max(UUV_MIN_LEG_DWELL_S, t_acquire_s)
        max_v_kt = (leg_chord_km / (req_dwell_s / 3600.0)) / KNOTS_TO_KMH
        if t_dwell_s < req_dwell_s:
            feasible = False
            reason = (
                f"Infeasible at {v_sub_knots:.1f} kt: tier dwell "
                f"{t_dwell_s / 60.0:.1f}m < {req_dwell_s / 60.0:.1f}m required"
            )

    elif mode in ("air_sonobuoy", "rocket_sensor"):
        leg_chord_km = OVERLAP_SPACING_FACTOR * r_track_eff_km
        t_dwell_s = leg_chord_km / max(v_sub_km_s, 1e-9)
        req_dwell_s = max(STATIC_SENSOR_MIN_DWELL_S, t_acquire_s)
        max_by_speed = v_sprint_kt / 3.0
        max_by_dwell = (leg_chord_km / (req_dwell_s / 3600.0)) / KNOTS_TO_KMH
        max_v_kt = min(max_by_speed, max_by_dwell)
        if v_sprint_kt <= 3.0 * v_sub_knots:
            feasible = False
            reason = f"Infeasible at {v_sub_knots:.1f} kt: insertion {v_sprint_kt:.0f} kt ≤ 3× v_sub"
        elif t_dwell_s < req_dwell_s:
            feasible = False
            reason = (
                f"Infeasible at {v_sub_knots:.1f} kt: sensor dwell "
                f"{t_dwell_s / 60.0:.1f}m < {req_dwell_s / 60.0:.1f}m required"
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
    """Evaluate behind-picket feasibility, leading loiter sizing, 2D overlap + t_acquire, pincer & comms."""
    arch_id = resolve_tracker_archetype_id(tracking_input.archetype_id)
    if arch_id not in TRACKER_ARCHETYPES:
        raise ValueError(f"Unknown tracker archetype: {tracking_input.archetype_id}")
    if tracking_input.r0_aou_km < 0.0:
        raise ValueError("r0_aou_km must be non-negative.")
    if tracking_input.t_cue_min < 0.0:
        raise ValueError("t_cue_min must be non-negative.")
    if tracking_input.t_acquire_min <= 0.0:
        raise ValueError("t_acquire_min must be strictly positive.")
    if tracking_input.t_interrogate_min < 0.0:
        raise ValueError("t_interrogate_min must be non-negative.")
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
    t_acquire_s = tracking_input.t_acquire_min * 60.0  # [ASM-031]
    t_interrogate_s = tracking_input.t_interrogate_min * 60.0  # [ASM-033]
    t_recover_s = tracking_input.t_recover_min * 60.0  # [ASM-021]
    heading_unc_deg = barrier.inputs.heading_uncertainty_deg
    psi_deg = barrier.inputs.sub_exit_heading_deg

    # 1. Dynamic feasibility across ALL 7 agnostic archetypes [ASM-010, ASM-031]
    all_feasibility: dict[str, ArchetypeFeasibility] = {}
    for aid in TRACKER_ARCHETYPES:
        all_feasibility[aid] = evaluate_archetype_feasibility(
            archetype_id=aid,
            v_sub_knots=v_sub_knots,
            acoustic_multiplier=barrier.acoustic_multiplier,
            t_acquire_s=t_acquire_s,
            overrides=tracking_input if aid == arch_id else None,
        )

    active_feas = all_feasibility[arch_id]
    r_track_eff_km = active_feas.r_track_eff_km
    mode = spec["mode"]

    # [ASM-011, ASM-012, ASM-028, ASM-031]
    # Contact overlap must begin while r_AOU(t_contact) <= R_track_eff; lock finishes +t_acquire_s later
    post_exit_reacq_window_s = max(0.0, (r_track_eff_km - tracking_input.r0_aou_km) / max(v_sub_km_s, 1e-9))
    t_max_contact_s = t_exp_s + post_exit_reacq_window_s
    t_max_handoff_s = t_max_contact_s + t_acquire_s

    # Ideal loiter depth behind picket (places unit directly across from max-spacing lead point)
    t_margin_ideal = min(HANDOFF_TARGET_MARGIN_S, 0.12 * max(t_max_contact_s, 1.0))
    t_ideal_c = max(t_cue_s + 30.0, t_max_contact_s - t_margin_ideal)
    _, y_sub_ideal = sub_position_at_time(barrier, t_ideal_c, t_evade_start_s=None)
    _, uy_ideal = sub_heading_unit_vector(barrier, t_ideal_c)
    optimal_loiter_offset_km = max(8.0, (y_sub_ideal + 0.90 * r_track_eff_km * uy_ideal + 4.0) - y_picket_km)

    warnings: list[ModelWarning] = []
    if spec["speculative"]:
        warnings.append(
            ModelWarning(
                code="SPECULATIVE_ARCHETYPE",
                severity="info",
                assumption_id="ASM-015",
                message=(
                    "Rocket sensor delivery is tagged experimental/speculative [ASM-015]. "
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
                    f"{spec['name']}: {active_feas.reason}. Select a feasible capability or "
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
    station_spacing_km = 0.0
    pickets_per_station = 0.0
    responders_dispatched = 1
    calculated_behind_stations = 0
    calculated_total_assets = 0
    calculated_sizing_summary = "—"

    t_arrive_s = 0.0
    t_contact_s = 0.0
    t_handoff_s = 0.0
    launch_x_km = 0.0
    launch_y_km = y_picket_km + standby_offset_km
    contact_x_km = x_track_km
    contact_y_km = barrier.timeline.y_entry_km
    handoff_x_km = x_track_km
    handoff_y_km = barrier.timeline.y_entry_km
    cannot_lead_error = False
    acquire_dwell_failed = False

    if mode == "uuv_relay_field":
        # [ASM-014, ASM-018, ASM-021, ASM-030, ASM-031, ASM-034]
        # Pre-positioned Sub-Surface (Slow) field: honest corridor stations, pre-contact search bubbles,
        # leading lateral glide (never chasing), and exact 2D Euclidean overlap + t_acquire!
        y_field_top = y_picket_km + standby_offset_km
        field_depth_km = max(12.0, y_horizon_end_km - y_field_top)
        dy_step = max(2.5, OVERLAP_SPACING_FACTOR * r_track_eff_km)
        n_rows = max(1, int(math.ceil(field_depth_km / dy_step)))
        dy_cell = field_depth_km / n_rows

        v_uuv_km_s = v_sprint_km_s
        r_comms_km = r_comms_val if r_comms_val is not None else 15.0
        uuv_comms_linked = dy_cell <= r_comms_km
        uuv_comm_surface_min = 0.0 if uuv_comms_linked else (t_recover_s / 60.0)
        uuv_leg_dwell_min = ((2.0 * r_track_eff_km) / max(v_sub_km_s, 1e-9)) / 60.0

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
                        f"Sub-surface units must surface to report and tapering is capped by ±{heading_unc_deg:.0f}° uncertainty."
                    ),
                )
            )

        vis_half_w = max(barrier.d_km * 1.35, barrier.r_eff_km * 2.2, 34.0)
        tier_intercept_meta: list[tuple[str, float, float, float, float]] = []
        first_valid_tier_found = False

        for r in range(n_rows):
            y_r = y_field_top + (r + 0.5) * dy_cell
            delta_y_r = max(0.0, y_r - y_picket_km)

            r_capture_r = r_track_eff_km + delta_y_r * taper_slope
            s_lat_r = max(1.0, OVERLAP_SPACING_FACTOR * r_capture_r)
            n_cols_r = max(1, int(math.ceil(w_corridor_km / s_lat_r)))
            uuv_tier_counts.append(n_cols_r)

            s_init_r = w_corridor_km / n_cols_r
            s_respaced_r = compute_even_respace_spacing_km(w_corridor_km, n_cols_r)
            if r == 0:
                uuv_initial_spacing_km = s_init_r
                uuv_respaced_spacing_km = s_respaced_r

            # Honest symmetric corridor station positions (staggered by row without knowing ψ!)
            row_phase = 0.5 if (r % 2 == 0) else 0.0
            t_sub_yr, x_sub_yr = sub_time_and_x_at_depth(barrier, y_r, t_evade_start_s=None)

            # Nearest station in tier r to x_sub_yr
            k_nearest = round((x_sub_yr / s_lat_r) - row_phase)
            x_start_r = (k_nearest + row_phase) * s_lat_r

            # Check if this tier is ahead of the submarine at t_cue (strict leading / no tail-chase)
            _, y_sub_at_cue = sub_position_at_time(barrier, t_cue_s, t_evade_start_s=None)
            can_lead_tier = y_r >= y_sub_at_cue

            # Lateral glide to intercept point (x_target_r, y_r) BEFORE submarine touches bubble edge
            # Only Tier 0 knows x=0 at t_cue unless linked or after prior tier contact
            can_cue_lateral = (r == 0) or uuv_comms_linked
            if can_lead_tier and can_cue_lateral:
                # Available time before sub enters top of circle (y_r - r_track_eff_km)
                t_pre_edge, _ = sub_time_and_x_at_depth(
                    barrier, max(barrier.timeline.y_entry_km, y_r - 0.9 * r_track_eff_km), t_evade_start_s=None
                )
                dt_avail = max(0.0, t_pre_edge - t_cue_s)
                max_glide_km = v_uuv_km_s * dt_avail
                req_glide_km = abs(x_sub_yr - x_start_r)
                if req_glide_km <= max_glide_km:
                    x_target_r = x_sub_yr
                else:
                    step_sign = 1.0 if x_sub_yr >= x_start_r else -1.0
                    x_target_r = x_start_r + step_sign * max_glide_km
            else:
                x_target_r = x_start_r

            glide_s = abs(x_target_r - x_start_r) / max(v_uuv_km_s, 1e-6)
            t_move_start = t_cue_s
            t_move_end = t_cue_s + glide_s

            # Exact 2D angle-agnostic circle overlap against positioned UUV at (x_target_r, y_r) [ASM-031]
            t_ov_in, t_ov_out = solve_circle_entry_exit_s(
                center_x_km=x_target_r,
                center_y_km=y_r,
                radius_km=r_track_eff_km,
                barrier=barrier,
                t_min_s=max(0.0, t_move_end),
                t_evade_start_s=None,
            )

            uuv_id = f"SUB-T{r + 1}"
            uuv_wps: list[Waypoint] = [
                Waypoint(t_s=t_start_s, x_km=x_start_r, y_km=y_r, state="SEARCHING", bubble_active=True),
            ]
            if abs(x_target_r - x_start_r) > 0.08 and glide_s > 1.0:
                uuv_wps.append(
                    Waypoint(t_s=t_move_start, x_km=x_start_r, y_km=y_r, state="TRANSITING", bubble_active=True)
                )
                uuv_wps.append(
                    Waypoint(t_s=t_move_end, x_km=x_target_r, y_km=y_r, state="SEARCHING", bubble_active=True)
                )

            if t_ov_in is not None and t_ov_out is not None and (t_ov_out - t_ov_in) >= 5.0:
                t_acq_done = min(t_ov_out, t_ov_in + t_acquire_s)
                dwell_ok = (t_ov_out - t_ov_in) >= (t_acquire_s - 1e-3)
                uuv_wps.append(
                    Waypoint(t_s=t_ov_in, x_km=x_target_r, y_km=y_r, state="ACQUIRING", bubble_active=True)
                )
                if dwell_ok:
                    uuv_wps.append(
                        Waypoint(t_s=t_acq_done, x_km=x_target_r, y_km=y_r, state="ENGAGED", bubble_active=True)
                    )
                    if not first_valid_tier_found and can_lead_tier:
                        first_valid_tier_found = True
                        t_arrive_s = t_move_end
                        t_contact_s = t_ov_in
                        t_handoff_s = t_acq_done
                        launch_x_km = x_start_r
                        launch_y_km = y_r
                        contact_x_km, contact_y_km = sub_position_at_time(barrier, t_contact_s)
                        handoff_x_km, handoff_y_km = sub_position_at_time(barrier, t_handoff_s)
                    tier_intercept_meta.append((uuv_id, x_target_r, y_r, t_ov_in, t_ov_out))

                t_surf_end = t_ov_out + t_recover_s
                if uuv_comms_linked and r + 1 < n_rows:
                    uuv_wps.append(
                        Waypoint(t_s=t_ov_out, x_km=x_target_r, y_km=y_r, state="DISENGAGED", bubble_active=False)
                    )
                    uuv_wps.append(
                        Waypoint(t_s=max(t_end_s, t_ov_out + 1.0), x_km=x_target_r, y_km=y_r, state="DISENGAGED", bubble_active=False)
                    )
                else:
                    uuv_wps.append(
                        Waypoint(t_s=t_ov_out, x_km=x_target_r, y_km=y_r, state="COMM_SURFACE", bubble_active=False)
                    )
                    uuv_wps.append(
                        Waypoint(t_s=t_surf_end, x_km=x_target_r, y_km=y_r, state="DISENGAGED", bubble_active=False)
                    )
                    uuv_wps.append(
                        Waypoint(t_s=max(t_end_s, t_surf_end + 1.0), x_km=x_target_r, y_km=y_r, state="DISENGAGED", bubble_active=False)
                    )
            else:
                uuv_wps.append(
                    Waypoint(t_s=t_end_s, x_km=x_target_r, y_km=y_r, state="SEARCHING", bubble_active=True)
                )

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

            # Peer units in tier r showing pre-acquisition search bubbles & executing even re-spacing [ASM-021, ASM-031]
            t_depart = t_move_start if abs(x_target_r - x_start_r) > 0.2 else (t_ov_out if t_ov_out is not None else t_end_s)
            s_local_respaced = s_lat_r * (s_respaced_r / max(s_init_r, 1e-6))
            for k_side in range(1, 4):
                x0_pos = x_start_r + k_side * s_lat_r
                x0_neg = x_start_r - k_side * s_lat_r
                x1_pos = x_start_r + (k_side - 0.5) * s_local_respaced
                x1_neg = x_start_r - (k_side - 0.5) * s_local_respaced
                added_any = False
                for side_tag, x0_p, x1_p in (("R", x0_pos, x1_pos), ("L", x0_neg, x1_neg)):
                    if abs(x0_p) <= vis_half_w:
                        shift_s = abs(x1_p - x0_p) / max(v_uuv_km_s, 1e-6)
                        if t_depart < t_end_s - 5.0 and n_cols_r > 1:
                            t_respace_end = t_depart + max(t_recover_s, shift_s)
                            peer_wps = [
                                Waypoint(t_s=t_start_s, x_km=x0_p, y_km=y_r, state="SEARCHING", bubble_active=True),
                                Waypoint(t_s=t_depart, x_km=x0_p, y_km=y_r, state="RECOVERING", bubble_active=True),
                                Waypoint(t_s=t_respace_end, x_km=x1_p, y_km=y_r, state="SEARCHING", bubble_active=True),
                                Waypoint(t_s=max(t_end_s, t_respace_end + 1.0), x_km=x1_p, y_km=y_r, state="SEARCHING", bubble_active=True),
                            ]
                        else:
                            peer_wps = [
                                Waypoint(t_s=t_start_s, x_km=x0_p, y_km=y_r, state="SEARCHING", bubble_active=True),
                                Waypoint(t_s=t_end_s, x_km=x0_p, y_km=y_r, state="SEARCHING", bubble_active=True),
                            ]
                        vehicles.append(
                            AnimatedVehicle(
                                id=f"SUB-T{r + 1}{side_tag}{k_side}",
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

        if not first_valid_tier_found:
            acquire_dwell_failed = True
            t_contact_s = t_max_contact_s + 600.0
            t_handoff_s = t_contact_s + t_acquire_s

        if uuv_comms_linked and first_valid_tier_found:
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

        optimal_lateral_spacing_km = uuv_initial_spacing_km or (OVERLAP_SPACING_FACTOR * r_track_eff_km)
        station_spacing_km = optimal_lateral_spacing_km
        pickets_per_station = station_spacing_km / max(barrier.d_km, 1e-6)
        responders_dispatched = 1
        calculated_behind_stations = uuv_tier_counts[0] if uuv_tier_counts else 0
        calculated_total_assets = sum(uuv_tier_counts)
        taper_str = " → ".join(str(c) for c in uuv_tier_counts[:5])
        if len(uuv_tier_counts) > 5:
            taper_str += " → …"
        comms_tag = "acoustic relay" if uuv_comms_linked else "comm-surface"
        calculated_sizing_summary = (
            f"{calculated_total_assets} sub-surface units ({taper_str} / tier · {comms_tag})"
        )

    else:
        # [ASM-012, ASM-017, ASM-028, ASM-031, ASM-032]
        # 1. Maximize lateral loiter spacing S_lat across candidate contact times t_c in [t_cue, t_max_contact]
        #    while STRICTLY LEADING the threat (y_lead(t_c) <= y_loiter => closing forward/laterally, never chasing!).
        y_stn = y_picket_km + standby_offset_km
        lead_ahead_km = 0.88 * r_track_eff_km
        t_margin_s = min(HANDOFF_TARGET_MARGIN_S, 0.10 * max(t_max_contact_s, 1.0))
        t_upper_c = max(t_cue_s + 20.0, t_max_contact_s - t_margin_s)

        _, y_sub_at_cue = sub_position_at_time(barrier, t_cue_s, t_evade_start_s=None)
        if y_stn < y_sub_at_cue + 0.25 * r_track_eff_km:
            cannot_lead_error = True

        best_dx_reach = 0.0
        best_t_c = t_upper_c
        best_x_cone = 0.0
        best_dual = False

        if not barrier.has_coverage_gap and not cannot_lead_error:
            # Closed-form scan across 24 candidate points in [t_cue + 20s, t_upper_c] (still O(1) constant work!)
            n_samples = 24
            for i in range(n_samples + 1):
                frac = i / n_samples
                tc = (t_cue_s + 20.0) + frac * max(0.0, t_upper_c - (t_cue_s + 20.0))
                _, sy_c = sub_position_at_time(barrier, tc, t_evade_start_s=None)
                _, uy_c = sub_heading_unit_vector(barrier, tc)
                y_lead_c = sy_c + lead_ahead_km * uy_c

                # Enforce no tail-chase: station must be at or South (down-track) of lead intercept depth!
                if y_lead_c > y_stn + 0.5:
                    continue

                tau_c = max(0.0, tc - t_cue_s)
                reach_c = v_sprint_km_s * tau_c
                dy_c = y_stn - y_lead_c  # >= -0.5 (moving Northward/forward or pure lateral)
                if reach_c <= abs(dy_c):
                    continue

                dx_c = math.sqrt(max(0.0, reach_c * reach_c - dy_c * dy_c))
                x_cone_c = (
                    max(0.0, sy_c - barrier.timeline.y_exit_km) * math.tan(math.radians(heading_unc_deg))
                    if tc > t_exp_s
                    else 0.0
                )
                # Post-exit angled departures require 2 units (one from each side) unless cone is tiny vs bubble [ASM-032]
                dual_c = (tc >= t_exp_s - t_acquire_s) and (heading_unc_deg >= 5.0) and (
                    (x_cone_c + tracking_input.r0_aou_km) > 0.45 * r_track_eff_km
                )

                # Effective station half-spacing achievable with 1 unit vs 2-unit pincer
                eff_half_s = dx_c if dual_c else max(0.0, dx_c - x_cone_c)
                if eff_half_s >= best_dx_reach:
                    best_dx_reach = eff_half_s
                    best_t_c = tc
                    best_x_cone = x_cone_c
                    best_dual = dual_c

        if best_dx_reach > 0.5 and not barrier.has_coverage_gap and not cannot_lead_error:
            responders_dispatched = 2 if best_dual else 1
            optimal_lateral_spacing_km = max(2.0, 2.0 * best_dx_reach)
            min_stations = 2 if responders_dispatched == 2 else 1
            calculated_behind_stations = max(
                min_stations, int(math.ceil(w_corridor_km / optimal_lateral_spacing_km))
            )
            station_spacing_km = w_corridor_km / calculated_behind_stations
            pickets_per_station = station_spacing_km / max(barrier.d_km, 1e-6)
            half_station_km = min(best_dx_reach, 0.5 * station_spacing_km)
        else:
            responders_dispatched = 2 if heading_unc_deg >= 5.0 else 1
            optimal_lateral_spacing_km = 0.0
            calculated_behind_stations = 0
            station_spacing_km = barrier.d_km
            pickets_per_station = 0.0
            half_station_km = max(8.0, 0.5 * barrier.d_km)

        # Symmetric Left and Right Loiter Areas of Operation (AOOs) straddling the breached picket saddle!
        x_loiter_left = -half_station_km
        x_loiter_right = +half_station_km

        # Honest dispatch: if 2 units respond (Left + Right pincer), the side matching ψ catches the sub;
        # if only 1 unit responds, it ALWAYS launches from the canonical Right station (+half_station_km) without knowing ψ!
        if responders_dispatched == 2:
            primary_is_right = psi_deg >= 0.0
        else:
            primary_is_right = True
        primary_x0 = x_loiter_right if primary_is_right else x_loiter_left
        secondary_x0 = x_loiter_left if primary_is_right else x_loiter_right
        launch_x_km = primary_x0
        launch_y_km = y_stn

        # Record symmetric Left & Right Loiter AOOs for canvas rendering [ASM-032]
        picket_cov_txt = f"covers {pickets_per_station:.1f} pickets" if pickets_per_station > 0 else "out of reach"
        field_nodes.append(
            FieldNode(
                id="LOITER-AOO-L",
                x_km=x_loiter_left,
                y_km=y_stn,
                tier=0,
                r_bubble_km=r_track_eff_km * 0.45,
                is_responder=(not primary_is_right) or (responders_dispatched == 2),
                label=f"LOITER AOO-L ({picket_cov_txt})",
            )
        )
        field_nodes.append(
            FieldNode(
                id="LOITER-AOO-R",
                x_km=x_loiter_right,
                y_km=y_stn,
                tier=0,
                r_bubble_km=r_track_eff_km * 0.45,
                is_responder=primary_is_right or (responders_dispatched == 2),
                label=f"LOITER AOO-R ({picket_cov_txt})",
            )
        )

        # Solve leading intercept for primary responder: aims `lead_ahead_km` IN FRONT OF submarine!
        t_lead_intercept = solve_piecewise_intercept_time_s(
            launch_x_km=primary_x0,
            launch_y_km=y_stn,
            barrier=barrier,
            v_interceptor_km_s=v_sprint_km_s,
            t_launch_s=t_cue_s,
            t_evade_start_s=None,
            lead_ahead_km=lead_ahead_km,
        )

        # Check no-chase invariant on actual intercept point
        sx_int, sy_int = sub_position_at_time(barrier, t_lead_intercept, t_evade_start_s=None)
        ux_int, uy_int = sub_heading_unit_vector(barrier, t_lead_intercept)
        lead_x = sx_int + lead_ahead_km * ux_int
        lead_y = sy_int + lead_ahead_km * uy_int

        if lead_y > y_stn + 1.5 and best_dx_reach <= 0.5:
            # Station was behind threat and could not reach ahead before sub passed y_stn
            cannot_lead_error = True

        t_arrive_s = t_lead_intercept
        # At t_arrive_s, distance(tracker, sub) == lead_ahead_km == 0.88 * R_track_eff <= R_track_eff!
        # In fact, overlap begins slightly earlier while closing head-on; t_contact_s is when dist <= R_track_eff.
        closing_v = max(v_sub_km_s + 0.5 * v_sprint_km_s, 1e-6)
        early_overlap_s = (r_track_eff_km - lead_ahead_km) / closing_v
        t_contact_s = max(t_cue_s, t_arrive_s - early_overlap_s)
        t_handoff_s = t_contact_s + t_acquire_s

        contact_x_km, contact_y_km = sub_position_at_time(barrier, t_contact_s, t_evade_start_s=None)
        handoff_x_km, handoff_y_km = sub_position_at_time(barrier, t_handoff_s, t_evade_start_s=None)

        handoff_will_pass = (
            (not barrier.has_coverage_gap)
            and barrier.delta_x_min_km > 0.0
            and active_feas.feasible
            and (not cannot_lead_error)
            and (t_handoff_s <= t_max_handoff_s)
        )

        # Helper to build opposite-side bracket responder (when 2 units respond) or standby peer (when 1 responds)
        def _build_bracket_or_standby_peer(veh_id: str, veh_kind: str, slot: int, has_cont_sonar: bool) -> AnimatedVehicle:
            vis_y0 = min(y_stn, y_horizon_end_km + 14.0)
            vis_x0 = max(-w_corridor_km * 0.45, min(w_corridor_km * 0.45, secondary_x0))
            if responders_dispatched == 2 and not barrier.has_coverage_gap:
                # Angles forward-inward to guard the opposite side of the ±Δψ cone ahead of the threat!
                opp_sign = -1.0 if primary_is_right else 1.0
                guard_x = opp_sign * max(3.5, 0.65 * best_x_cone)
                guard_y = min(vis_y0, max(barrier.timeline.y_exit_km + 4.0, lead_y))
                dt_guard = math.hypot(guard_x - vis_x0, guard_y - vis_y0) / max(v_sprint_km_s, 1e-6)
                t_guard_arr = t_cue_s + dt_guard
                t_hold_until = max(t_guard_arr + 30.0, t_handoff_s)
                t_return = t_hold_until + dt_guard
                peer_wps = [
                    Waypoint(t_s=t_start_s, x_km=vis_x0, y_km=vis_y0, state="SEARCHING" if has_cont_sonar else "STANDBY", bubble_active=has_cont_sonar),
                    Waypoint(t_s=t_cue_s, x_km=vis_x0, y_km=vis_y0, state="TRANSITING", bubble_active=has_cont_sonar),
                    Waypoint(t_s=t_guard_arr, x_km=guard_x, y_km=guard_y, state="SEARCHING", bubble_active=True),
                    Waypoint(t_s=t_hold_until, x_km=guard_x, y_km=guard_y, state="DISENGAGED", bubble_active=False),
                    Waypoint(t_s=t_return, x_km=vis_x0, y_km=vis_y0, state="SEARCHING" if has_cont_sonar else "STANDBY", bubble_active=has_cont_sonar),
                    Waypoint(t_s=max(t_end_s, t_return + 1.0), x_km=vis_x0, y_km=vis_y0, state="SEARCHING" if has_cont_sonar else "STANDBY", bubble_active=has_cont_sonar),
                ]
            else:
                peer_wps = [
                    Waypoint(t_s=t_start_s, x_km=vis_x0, y_km=vis_y0, state="SEARCHING" if has_cont_sonar else "STANDBY", bubble_active=has_cont_sonar),
                    Waypoint(t_s=t_end_s, x_km=vis_x0, y_km=vis_y0, state="SEARCHING" if has_cont_sonar else "STANDBY", bubble_active=has_cont_sonar),
                ]
            return AnimatedVehicle(
                id=veh_id,
                label=veh_id,
                kind=veh_kind,
                color_slot=slot,
                r_bubble_km=r_track_eff_km if (has_cont_sonar or responders_dispatched == 2) else 0.0,
                waypoints=peer_wps,
            )

        if mode == "helo_dipping":
            # [ASM-013, ASM-031, ASM-032] Rotary Wing 2-unit dipping leapfrog:
            # Flies forward ahead of threat, dips search bubble BEFORE threat arrives, runs ACQUIRING -> DIPPING!
            calculated_total_assets = calculated_behind_stations * HELO_PAIR_SIZE
            resp_note = f"{responders_dispatched * HELO_PAIR_SIZE} responding" if responders_dispatched == 2 else "1 pair responding"
            calculated_sizing_summary = (
                f"{calculated_behind_stations} station(s) · {calculated_total_assets} rotary-wing "
                f"({pickets_per_station:.1f} pickets/stn · {resp_note})"
                if calculated_behind_stations > 0
                else "Cannot lead within re-acq window"
            )

            hop_km = max(2.5, 1.45 * r_track_eff_km)
            dip_pts: list[tuple[float, float]] = []
            # First dip point is `lead_y` IN FRONT OF the submarine!
            cur_y = lead_y
            while cur_y <= y_horizon_end_km + 0.5 and len(dip_pts) < 16:
                _, dx_dip = sub_time_and_x_at_depth(barrier, cur_y, t_evade_start_s=None)
                dip_pts.append((dx_dip, cur_y))
                cur_y += hop_km
            if not dip_pts:
                dip_pts = [(lead_x, lead_y)]

            dip_deploy_times: list[float] = []
            dip_contact_times: list[float] = []
            dip_lock_times: list[float] = []
            dip_end_times: list[float] = []

            for k, (dx_dip, dy_dip) in enumerate(dip_pts):
                t_ov_in, t_ov_out = solve_circle_entry_exit_s(
                    center_x_km=dx_dip,
                    center_y_km=dy_dip,
                    radius_km=r_track_eff_km,
                    barrier=barrier,
                    t_min_s=0.0,
                    t_evade_start_s=None,
                )
                t_in = t_ov_in if t_ov_in is not None else t_arrive_s
                t_out = t_ov_out if t_ov_out is not None else (t_in + 180.0)
                if k == 0:
                    # Arrives ahead of threat to show active dipping search bubble prior to contact!
                    flight_0 = math.hypot(dx_dip - primary_x0, dy_dip - y_stn) / max(v_sprint_km_s, 1e-6)
                    t_dep = t_cue_s + flight_0
                    t_c_k = max(t_dep, t_in)
                    t_l_k = t_c_k + t_acquire_s
                    t_contact_s = t_c_k
                    t_handoff_s = t_l_k
                    contact_x_km, contact_y_km = sub_position_at_time(barrier, t_contact_s)
                    handoff_x_km, handoff_y_km = sub_position_at_time(barrier, t_handoff_s)
                else:
                    # Partner deploys dipping sonar 60s BEFORE submarine reaches its search bubble!
                    t_dep = max(t_cue_s + 30.0, t_in - 60.0)
                    t_c_k = max(t_dep, t_in)
                    t_l_k = t_c_k  # Already handed off from partner
                dip_deploy_times.append(t_dep)
                dip_contact_times.append(t_c_k)
                dip_lock_times.append(t_l_k)
                dip_end_times.append(max(t_l_k + 45.0, t_out))

            # Trim overlap between consecutive dips so max 1-2 rings are ever active
            for k in range(len(dip_pts) - 1):
                dip_end_times[k] = min(dip_end_times[k], max(dip_lock_times[k] + 30.0, dip_contact_times[k + 1] + 30.0))

            for helo_idx, helo_id in enumerate(("ROT-A", "ROT-B")):
                side_sign = -1.0 if helo_idx == 0 else 1.0
                hx0 = primary_x0 + (side_sign * 2.2)
                hy0 = y_stn
                wps: list[Waypoint] = [
                    Waypoint(t_s=t_start_s, x_km=hx0, y_km=hy0, state="STANDBY", bubble_active=False),
                    Waypoint(t_s=t_cue_s, x_km=hx0, y_km=hy0, state="TRANSITING", bubble_active=False),
                ]

                if not handoff_will_pass:
                    wps.append(
                        Waypoint(t_s=t_arrive_s, x_km=lead_x + side_sign * 2.0, y_km=lead_y, state="DISENGAGED", bubble_active=False)
                    )
                    wps.append(
                        Waypoint(t_s=max(t_end_s, t_arrive_s + 1.0), x_km=lead_x + side_sign * 2.0, y_km=lead_y, state="DISENGAGED", bubble_active=False)
                    )
                else:
                    my_dips = [k for k in range(len(dip_pts)) if k % 2 == helo_idx]
                    prev_x, prev_y, prev_t = hx0, hy0, t_cue_s
                    for idx_in_list, k in enumerate(my_dips):
                        dx_dip, dy_dip = dip_pts[k]
                        t_dep = dip_deploy_times[k]
                        t_ck = dip_contact_times[k]
                        t_lk = dip_lock_times[k]
                        t_de = dip_end_times[k]

                        if idx_in_list == 0:
                            flight_s = math.hypot(dx_dip - prev_x, dy_dip - prev_y) / max(v_sprint_km_s, 1e-6)
                            t_launch_h = max(t_cue_s, t_dep - flight_s)
                            if t_launch_h > t_cue_s + 1.0:
                                wps.append(Waypoint(t_s=t_launch_h, x_km=prev_x, y_km=prev_y, state="TRANSITING", bubble_active=False))
                        else:
                            t_mid = 0.5 * (prev_t + t_dep)
                            arc_x = 0.5 * (prev_x + dx_dip) + side_sign * max(6.5, r_track_eff_km * 1.15)
                            arc_y = 0.5 * (prev_y + dy_dip)
                            wps.append(Waypoint(t_s=t_mid, x_km=arc_x, y_km=arc_y, state="TRANSITING", bubble_active=False))

                        # Pre-contact active search dip in front of submarine! [ASM-031]
                        if t_ck > t_dep + 1.0:
                            wps.append(Waypoint(t_s=t_dep, x_km=dx_dip, y_km=dy_dip, state="SEARCHING", bubble_active=True))
                        if k == 0 and t_lk > t_ck + 1.0:
                            wps.append(Waypoint(t_s=t_ck, x_km=dx_dip, y_km=dy_dip, state="ACQUIRING", bubble_active=True))
                        wps.append(Waypoint(t_s=t_lk, x_km=dx_dip, y_km=dy_dip, state="DIPPING", bubble_active=True))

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

            if responders_dispatched == 2:
                vehicles.append(_build_bracket_or_standby_peer("ROT-GUARD", "helo", 1, False))

        elif mode == "mobile_pacer":
            # [ASM-031, ASM-032, ASM-034] Surface, Crewed Surface & Sub-Surface (Fast):
            # Continuous sonar search bubble prior to acquiring; intercepts IN FRONT OF threat;
            # transitions SEARCHING -> TRANSITING -> ACQUIRING (t_acquire) -> ENGAGED (pacing ahead of threat!).
            prefix_map = {
                "surface": ("SURF", "surface", "surface unit"),
                "crewed_surface": ("CSURF", "crewed_surface", "crewed hull"),
                "sub_surface_fast": ("SUBF", "sub_surface_fast", "fast sub-surface"),
            }
            prefix, veh_kind, unit_word = prefix_map.get(arch_id, ("SURF", "surface", "unit"))
            calculated_total_assets = calculated_behind_stations
            resp_tag = "2-unit pincer" if responders_dispatched == 2 else "1 responder"
            calculated_sizing_summary = (
                f"{calculated_total_assets} {unit_word}(s) across W "
                f"({pickets_per_station:.1f} pickets/stn · {resp_tag})"
                if calculated_total_assets > 0
                else "Cannot lead within re-acq window"
            )

            prim_tag = f"{prefix}-R" if primary_is_right else f"{prefix}-L"
            peer_tag = f"{prefix}-L" if primary_is_right else f"{prefix}-R"

            # Position at t_contact (in front of threat) and t_handoff (pacing 0.55*R_track ahead of threat!)
            pace_ahead_km = 0.55 * r_track_eff_km
            ux_h, uy_h = sub_heading_unit_vector(barrier, t_handoff_s)
            hx_pace = handoff_x_km + pace_ahead_km * ux_h
            hy_pace = handoff_y_km + pace_ahead_km * uy_h

            wps = [
                Waypoint(t_s=t_start_s, x_km=primary_x0, y_km=y_stn, state="SEARCHING", bubble_active=True),
                Waypoint(t_s=t_cue_s, x_km=primary_x0, y_km=y_stn, state="TRANSITING", bubble_active=True),
            ]
            if handoff_will_pass:
                if t_arrive_s > t_contact_s + 1.0:
                    # Interpolate tracker position at exact moment search bubble touches sub
                    span = max(1e-6, t_arrive_s - t_cue_s)
                    f_c = max(0.0, min(1.0, (t_contact_s - t_cue_s) / span))
                    cx_tr = primary_x0 + f_c * (lead_x - primary_x0)
                    cy_tr = y_stn + f_c * (lead_y - y_stn)
                    wps.append(Waypoint(t_s=t_contact_s, x_km=cx_tr, y_km=cy_tr, state="ACQUIRING", bubble_active=True))
                else:
                    wps.append(Waypoint(t_s=t_contact_s, x_km=lead_x, y_km=lead_y, state="ACQUIRING", bubble_active=True))

                wps.append(Waypoint(t_s=t_handoff_s, x_km=hx_pace, y_km=hy_pace, state="ENGAGED", bubble_active=True))
                if t_handoff_s < t_exp_s:
                    x_ex, y_ex = sub_position_at_time(barrier, t_exp_s, t_evade_start_s=None)
                    wps.append(
                        Waypoint(
                            t_s=t_exp_s,
                            x_km=x_ex,
                            y_km=y_ex + pace_ahead_km,
                            state="ENGAGED",
                            bubble_active=True,
                        )
                    )
                t_horizon, x_horizon = sub_time_and_x_at_depth(
                    barrier, max(hy_pace + 1.0, y_horizon_end_km - pace_ahead_km), t_evade_start_s=None
                )
                ux_end, uy_end = sub_heading_unit_vector(barrier, max(t_handoff_s + 1.0, t_horizon))
                wps.append(
                    Waypoint(
                        t_s=max(t_handoff_s + 1.0, t_horizon),
                        x_km=x_horizon + pace_ahead_km * ux_end,
                        y_km=min(y_horizon_end_km, y_horizon_end_km - pace_ahead_km + pace_ahead_km * uy_end),
                        state="DISENGAGED",
                        bubble_active=False,
                    )
                )
            else:
                wps.append(Waypoint(t_s=t_arrive_s, x_km=lead_x, y_km=min(y_horizon_end_km, lead_y), state="DISENGAGED", bubble_active=False))
                wps.append(Waypoint(t_s=max(t_end_s, t_arrive_s + 1.0), x_km=lead_x, y_km=min(y_horizon_end_km, lead_y), state="DISENGAGED", bubble_active=False))

            vehicles.append(
                AnimatedVehicle(
                    id=prim_tag,
                    label=prim_tag,
                    kind=veh_kind,
                    color_slot=0,
                    r_bubble_km=r_track_eff_km,
                    waypoints=wps,
                )
            )
            vehicles.append(_build_bracket_or_standby_peer(peer_tag, veh_kind, 1, True))

        elif mode == "air_sonobuoy":
            # [ASM-013, ASM-031, ASM-032, ASM-034] Fixed Wing:
            # Flies forward from down-track orbit to drop buoys IN FRONT OF threat;
            # buoys show search bubble before contact, then ACQUIRING -> ENGAGED!
            step_km = max(2.5, OVERLAP_SPACING_FACTOR * r_track_eff_km)
            remaining_km = max(0.0, y_horizon_end_km - lead_y)
            track_tiers = max(1, int(math.ceil(remaining_km / step_km)) + 1)
            r_aou_arr = compute_aou_radius_km(tracking_input.r0_aou_km, v_sub_km_s, t_contact_s, t_exp_s)
            aou_buoys = max(1, int(math.ceil(1.25 * ((r_aou_arr / max(r_track_eff_km, 0.5)) ** 2))))
            expendable_count = (aou_buoys * responders_dispatched) + max(0, track_tiers - 1)
            calculated_total_assets = calculated_behind_stations
            resp_tag = "2 fixed-wing pincer" if responders_dispatched == 2 else "1 fixed-wing"
            calculated_sizing_summary = (
                f"{calculated_total_assets} fixed-wing · {expendable_count} buoys "
                f"({pickets_per_station:.1f} pickets/stn · {resp_tag})"
                if calculated_total_assets > 0
                else "Cannot lead within re-acq window"
            )

            vis_launch_y = min(y_stn, y_horizon_end_km + 14.0)
            vis_launch_x = max(-w_corridor_km * 0.4, min(w_corridor_km * 0.4, primary_x0))
            wps = [
                Waypoint(t_s=t_start_s, x_km=vis_launch_x, y_km=vis_launch_y, state="STANDBY", bubble_active=False),
                Waypoint(t_s=t_cue_s, x_km=vis_launch_x, y_km=vis_launch_y, state="TRANSITING", bubble_active=False),
            ]
            for k in range(track_tiers):
                by = min(y_horizon_end_km, lead_y + k * step_km)
                _, bx = sub_time_and_x_at_depth(barrier, by, t_evade_start_s=None)
                t_ov_in, t_ov_out = solve_circle_entry_exit_s(
                    center_x_km=bx,
                    center_y_km=by,
                    radius_km=r_track_eff_km,
                    barrier=barrier,
                    t_min_s=0.0,
                    t_evade_start_s=None,
                )
                t_in = t_ov_in if t_ov_in is not None else t_arrive_s
                t_out = t_ov_out if t_ov_out is not None else (t_in + 180.0)
                if k == 0:
                    flight_0 = math.hypot(bx - vis_launch_x, by - vis_launch_y) / max(v_sprint_km_s, 1e-6)
                    t_dep = t_cue_s + flight_0
                    t_c0 = max(t_dep, t_in)
                    t_acq_end = t_c0 + t_acquire_s
                    t_contact_s = t_c0
                    t_handoff_s = t_acq_end
                    contact_x_km, contact_y_km = sub_position_at_time(barrier, t_contact_s)
                    handoff_x_km, handoff_y_km = sub_position_at_time(barrier, t_handoff_s)
                else:
                    # Dropped ahead of the submarine so search bubble is visible before contact!
                    t_dep = max(t_arrive_s + k * 25.0, t_in - 75.0)
                    t_c0 = max(t_dep, t_in)
                    t_acq_end = t_c0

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
                            t_contact_s=t_c0,
                            t_acquire_end_s=t_acq_end,
                            t_release_s=max(t_acq_end + 30.0, t_out),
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
                AnimatedVehicle(id="FW-01", label="FW-01", kind="mpa", color_slot=0, r_bubble_km=0.0, waypoints=wps)
            )
            if responders_dispatched == 2:
                vehicles.append(_build_bracket_or_standby_peer("FW-02", "mpa", 1, False))

        elif mode == "rocket_sensor":
            # [ASM-015, ASM-031, ASM-032] Rocket: splashes sensors IN FRONT OF submarine
            step_km = max(2.5, OVERLAP_SPACING_FACTOR * r_track_eff_km)
            remaining_km = max(0.0, y_horizon_end_km - lead_y)
            track_tiers = max(1, int(math.ceil(remaining_km / step_km)) + 1)
            r_aou_arr = compute_aou_radius_km(tracking_input.r0_aou_km, v_sub_km_s, t_contact_s, t_exp_s)
            aou_salvo = max(1, int(math.ceil((r_aou_arr / max(r_track_eff_km, 0.5)) ** 2)))
            expendable_count = (aou_salvo * responders_dispatched) + max(0, track_tiers - 1)
            calculated_total_assets = calculated_behind_stations
            calculated_sizing_summary = (
                f"{calculated_total_assets} launcher(s) · {expendable_count} rounds "
                f"({pickets_per_station:.1f} pickets/stn)"
                if calculated_total_assets > 0
                else "Cannot lead within re-acq window"
            )

            vis_launch_y = min(y_stn, y_horizon_end_km + 14.0)
            vis_launch_x = max(-w_corridor_km * 0.4, min(w_corridor_km * 0.4, primary_x0))
            for k in range(track_tiers):
                sy = min(y_horizon_end_km, lead_y + k * step_km)
                _, sx = sub_time_and_x_at_depth(barrier, sy, t_evade_start_s=None)
                t_ov_in, t_ov_out = solve_circle_entry_exit_s(
                    center_x_km=sx,
                    center_y_km=sy,
                    radius_km=r_track_eff_km,
                    barrier=barrier,
                    t_min_s=0.0,
                    t_evade_start_s=None,
                )
                t_in = t_ov_in if t_ov_in is not None else t_arrive_s
                t_out = t_ov_out if t_ov_out is not None else (t_in + 180.0)
                flight_s = math.hypot(sx - primary_x0, sy - y_stn) / max(v_sprint_km_s, 1e-6)

                if k == 0:
                    t_launch = t_cue_s
                    t_splash = t_launch + flight_s
                    t_c0 = max(t_splash, t_in)
                    t_acq_end = t_c0 + t_acquire_s
                    t_contact_s = t_c0
                    t_handoff_s = t_acq_end
                    contact_x_km, contact_y_km = sub_position_at_time(barrier, t_contact_s)
                    handoff_x_km, handoff_y_km = sub_position_at_time(barrier, t_handoff_s)
                else:
                    t_splash = max(t_cue_s + flight_s, t_in - 60.0)
                    t_launch = max(t_cue_s, t_splash - flight_s)
                    t_c0 = max(t_splash, t_in)
                    t_acq_end = t_c0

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
                            t_contact_s=t_c0,
                            t_acquire_end_s=t_acq_end,
                            t_release_s=max(t_acq_end + 30.0, t_out),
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

    # 3. Handoff Pass/Fail Gate, Acquisition Dwell, Interrogation Authorization & AOU Metrics
    t_engage_auth_s = t_handoff_s + t_interrogate_s  # [ASM-033]
    r_aou_at_contact_km = compute_aou_radius_km(tracking_input.r0_aou_km, v_sub_km_s, t_contact_s, t_exp_s)
    r_aou_at_handoff_km = compute_aou_radius_km(tracking_input.r0_aou_km, v_sub_km_s, t_contact_s, t_exp_s)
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
    elif cannot_lead_error:
        handoff_pass = False
        handoff_status = "FAIL_CANNOT_LEAD"
        handoff_summary = (
            "Handoff FAILED: Loiter station is behind the submarine at cue time (tail-chase prohibited [ASM-032]). "
            f"Increase Loiter Area Depth toward ~{optimal_loiter_offset_km:.0f} km."
        )
        warnings.append(
            ModelWarning(
                code="TRACKER_CANNOT_LEAD",
                severity="critical",
                assumption_id="ASM-032",
                message=handoff_summary,
            )
        )
    elif acquire_dwell_failed:
        handoff_pass = False
        handoff_status = "FAIL_ACQUIRE_DWELL"
        handoff_summary = (
            f"Handoff FAILED: Submarine exited sonar search bubble before completing "
            f"{tracking_input.t_acquire_min:.1f}m acquisition dwell [ASM-031]."
        )
        warnings.append(
            ModelWarning(
                code="HANDOFF_ACQUIRE_SHORT",
                severity="critical",
                assumption_id="ASM-031",
                message=handoff_summary,
            )
        )
    elif t_handoff_s > t_max_handoff_s:
        handoff_pass = False
        handoff_status = "FAIL_LATE_ARRIVAL"
        late_min = abs(handoff_margin_s) / 60.0
        handoff_summary = (
            f"Handoff FAILED: Lock finishes {late_min:.1f}m past max re-acq window "
            f"(r_AOU {r_aou_at_contact_km:.1f} km > R_track {r_track_eff_km:.1f} km)."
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
        post_exit_reacq = t_contact_s > t_exp_s
        pincer_txt = " · 2-unit pincer" if responders_dispatched == 2 else ""
        if post_exit_reacq:
            post_min = (t_contact_s - t_exp_s) / 60.0
            handoff_summary = (
                f"Handoff PASS (post-exit +{post_min:.1f}m{pincer_txt}): Overlap → "
                f"{tracking_input.t_acquire_min:.1f}m acquire → {tracking_input.t_interrogate_min:.0f}m interrogate."
            )
        else:
            margin_exit_min = (t_exp_s - t_handoff_s) / 60.0
            handoff_summary = (
                f"Handoff PASS (in-barrier, {margin_exit_min:.1f}m pre-exit{pincer_txt}): "
                f"{tracking_input.t_acquire_min:.1f}m acquire → {tracking_input.t_interrogate_min:.0f}m interrogate."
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
        t_acquire_s=t_acquire_s,
        t_interrogate_s=t_interrogate_s,
        t_recover_s=t_recover_s,
        v_sprint_knots=v_sprint_kt,
        v_track_knots=v_track_kt,
        r_track_nom_km=r_track_nom_km,
        r_track_eff_km=r_track_eff_km,
        r_comms_km=r_comms_val,
        standby_offset_km=standby_offset_km,
        optimal_loiter_offset_km=optimal_loiter_offset_km,
        feasible=active_feas.feasible,
        feasibility_reason=active_feas.reason,
        archetype_feasibility=all_feasibility,
        handoff_pass=handoff_pass,
        post_exit_reacq=post_exit_reacq,
        handoff_status=handoff_status,
        handoff_summary=handoff_summary,
        t_arrive_s=t_arrive_s,
        t_contact_s=t_contact_s,
        t_handoff_s=t_handoff_s,
        t_engage_auth_s=t_engage_auth_s,
        t_max_handoff_s=t_max_handoff_s,
        handoff_margin_s=handoff_margin_s,
        contact_x_km=contact_x_km,
        contact_y_km=contact_y_km,
        handoff_x_km=handoff_x_km,
        handoff_y_km=handoff_y_km,
        r_aou_at_contact_km=r_aou_at_contact_km,
        r_aou_at_handoff_km=r_aou_at_handoff_km,
        r_aou_at_exit_km=r_aou_at_exit_km,
        optimal_lateral_spacing_km=optimal_lateral_spacing_km,
        station_spacing_km=station_spacing_km,
        pickets_per_station=pickets_per_station,
        responders_dispatched=responders_dispatched,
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
        if w0.t_s <= t_s < w1.t_s:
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
