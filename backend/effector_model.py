"""Deterministic two-stage effectors (Torpedo, Depth Charge) & fixed Loitering Munition field.

Pure Python calculation module with zero HTTP/web dependencies.
- 10-minute configurable C2 interrogation buffer between track lock and engagement [ASM-033].
- Submarine remains at v_sub during tracking & interrogation; shifts to straight-line evasive
  sprint v_evade only when weapon enters the water or loitering seeker overlaps [ASM-009].
- Strict leading / head-on delivery & torpedo intercept (no tail-chase), capturing head-on
  closing distance advantage D_sep_max = R_torp * (1 + v_evade / v_weapon) [ASM-032].
- Two-stage delivery presets (Sub-Surface Slow/Fast, Surface 30 kt default, Rotary Wing,
  Fixed Wing, Rocket) + fine-tune speed slider; localization equivalence logged [ASM-034].
- Fixed Loitering Munition field: visible convergence at v_loiter after interrogation,
  triggers ENGAGED strictly when R_loiter ring overlaps submarine, then sprints to kill [ASM-026].
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any

from backend.assumptions import (
    DEFAULT_DELIVERY_MODE,
    DEFAULT_EFFECTOR_ARCHETYPE_ID,
    DEFAULT_T_INTERROGATE_MIN,
    DEFAULT_T_RECOVER_MIN,
    DELIVERY_PRESETS,
    EFFECTOR_ARCHETYPES,
    KNOTS_TO_KMH,
    OVERLAP_SPACING_FACTOR,
    resolve_effector_archetype_id,
)
from backend.barrier_model import BarrierResult, ModelWarning, sub_position_at_time
from backend.tracking_model import (
    AnimatedVehicle,
    CommsLink,
    TrackingResult,
    Waypoint,
    compute_even_respace_spacing_km,
    solve_circle_entry_exit_s,
    solve_piecewise_intercept_time_s,
    sub_heading_unit_vector,
    sub_time_and_x_at_depth,
)


@dataclass(frozen=True)
class EffectorInput:
    """Effector selection, C2 interrogation buffer, delivery preset, and parameter overrides."""

    effector_id: str = DEFAULT_EFFECTOR_ARCHETYPE_ID
    delivery_mode: str | None = None  # Key in DELIVERY_PRESETS (defaults per effector to "surface")
    t_interrogate_min: float = DEFAULT_T_INTERROGATE_MIN.value  # [ASM-033]
    t_recover_min: float = DEFAULT_T_RECOVER_MIN.value  # [ASM-021, ASM-026]
    # Optional per-effector overrides (None => preset default)
    v_delivery_knots: float | None = None
    delivery_offset_km: float | None = None
    r_delivery_km: float | None = None
    r_launch_km: float | None = None  # Torpedo in-water run range
    r_engage_km: float | None = None  # [ASM-025] Terminal engagement/kill circle
    v_weapon_knots: float | None = None
    t_kill_min: float | None = None
    p_eff: float | None = None
    r_loiter_km: float | None = None
    v_loiter_knots: float | None = None
    r_comms_km: float | None = None  # [ASM-030] Loitering field underwater acoustic comms


@dataclass(frozen=True)
class EffectorFeasibility:
    """Kinematic, leading-envelope, and R_engage dwell-time feasibility for an effector [ASM-010, ASM-025, ASM-032]."""

    effector_id: str
    name: str
    short_name: str
    mode: str
    homing: bool
    platform_group_id: str
    assumption_id: str
    feasible: bool
    reason: str
    t_in_zone_s: float
    t_kill_s: float
    dwell_pass: bool


@dataclass(frozen=True)
class EngagementBand:
    """Derived engagement depth band anchored at C2 engagement authorization [ASM-024, ASM-033]."""

    active: bool
    x_start_km: float
    y_start_km: float
    x_end_km: float
    y_end_km: float
    band_depth_km: float
    t_start_s: float
    t_weapon_entry_s: float
    t_neutralized_s: float
    total_engage_duration_s: float


@dataclass(frozen=True)
class EffectorOutcome:
    """Deterministic engagement outcome with stochastic-ready P_eff hooks [ASM-022, ASM-023]."""

    engaged: bool
    # "NEUTRALIZED" | "NO_TRACKING_HANDOFF" | "OUT_OF_ENVELOPE" | "INFEASIBLE_SPEED" | "INSUFFICIENT_DWELL" | "INFEASIBLE_TAIL_CHASE"
    status: str
    summary: str
    stochastic_mode: str
    p_eff_nominal: float
    p_eff_effective: float
    aou_basket_factor: float
    expected_shots: float | None
    shots_for_90pct: int | None
    t_in_zone_s: float
    dwell_pass: bool


@dataclass(frozen=True)
class EffectorResult:
    """Complete effector feasibility, two-stage delivery, head-on torpedo, derived band & loitering field."""

    effector_id: str
    effector_name: str
    mode: str
    homing: bool
    delivery_mode: str
    delivery_label: str
    platform_group_id: str
    assumption_id: str
    # Active resolved parameters
    v_delivery_knots: float
    delivery_offset_km: float
    r_delivery_km: float
    r_launch_km: float
    r_engage_km: float
    v_weapon_knots: float
    t_interrogate_s: float
    t_engage_auth_s: float
    t_evade_start_s: float | None
    t_kill_s: float
    t_recover_s: float
    r_loiter_km: float
    v_loiter_knots: float
    r_comms_km: float | None
    # Feasibility across all 3 effector archetypes
    feasible: bool
    feasibility_reason: str
    effector_feasibility: dict[str, EffectorFeasibility]
    # Derived engagement band & outcome
    engagement_band: EngagementBand
    outcome: EffectorOutcome
    # Delivery origin, splash & head-on geometry
    origin_x_km: float
    origin_y_km: float
    splash_x_km: float
    splash_y_km: float
    launch_distance_km: float
    max_envelope_km: float
    head_on_launch_advantage_km: float
    # Loitering munition field sizing, comms & re-spacing [ASM-021, ASM-026, ASM-030]
    loiter_tier_counts: list[int]
    loiter_total_assets: int
    loiter_sizing_summary: str
    loiter_initial_spacing_km: float | None
    loiter_respaced_spacing_km: float | None
    loiter_comms_linked: bool | None
    # Animated Phase 1c vehicles & comms links
    vehicles: list[AnimatedVehicle]
    comms_links: list[CommsLink]
    # Diagnostics
    warnings: list[ModelWarning]

    def to_dict(self) -> dict[str, Any]:
        """Serialize effector result for JSON API transport."""
        return asdict(self)


def _resolve_effector_params(
    effector_id: str,
    overrides: EffectorInput | None = None,
) -> dict[str, Any]:
    """Resolve parameter values and delivery preset for an effector."""
    spec = EFFECTOR_ARCHETYPES[effector_id]
    p = spec["params"]
    raw_ov_id = overrides.effector_id if overrides is not None else None
    norm_ov_id = resolve_effector_archetype_id(raw_ov_id) if raw_ov_id is not None else None
    use_ov = overrides is not None and norm_ov_id == effector_id

    # Legacy alias: "standoff_weapon" maps to Torpedo delivered via Rocket preset!
    default_deliv = spec.get("default_delivery_mode", DEFAULT_DELIVERY_MODE)
    if raw_ov_id == "standoff_weapon" and effector_id == "torpedo":
        default_deliv = "rocket"

    deliv_mode = (
        overrides.delivery_mode
        if (use_ov and overrides.delivery_mode in DELIVERY_PRESETS)
        else default_deliv
    )
    preset = DELIVERY_PRESETS.get(deliv_mode, DELIVERY_PRESETS[DEFAULT_DELIVERY_MODE])

    def get_val(key: str, fallback: float = 0.0) -> float:
        if key not in p:
            return fallback
        ov = getattr(overrides, key, None) if use_ov else None
        return float(ov) if ov is not None else float(p[key].value)

    # Delivery speed uses explicit v_delivery_knots override if provided; otherwise preset speed!
    if use_ov and overrides is not None and overrides.v_delivery_knots is not None:
        v_deliv = float(overrides.v_delivery_knots)
    elif raw_ov_id == "standoff_weapon" and use_ov and overrides is not None and overrides.v_weapon_knots is not None:
        v_deliv = float(overrides.v_weapon_knots)
    else:
        v_deliv = float(preset["speed_knots"])

    return {
        "delivery_mode": deliv_mode,
        "delivery_label": preset["short_label"],
        "v_delivery_knots": v_deliv,
        "delivery_offset_km": get_val("delivery_offset_km"),
        "r_delivery_km": get_val("r_delivery_km", 35.0),
        "r_launch_km": get_val("r_launch_km", 0.0),
        "r_engage_km": get_val("r_engage_km", 0.0),
        "v_weapon_knots": (
            45.0
            if (raw_ov_id == "standoff_weapon" and effector_id == "torpedo")
            else get_val("v_weapon_knots", 0.0)
        ),
        "t_kill_min": get_val("t_kill_min", 2.5),
        "p_eff": get_val("p_eff", 0.5),
        "r_loiter_km": get_val("r_loiter_km", 0.0),
        "v_loiter_knots": get_val("v_loiter_knots", 0.0),
        "r_comms_km": get_val("r_comms_km", 0.0),
    }


def _compute_delivered_geometry(
    barrier: BarrierResult,
    tracking: TrackingResult,
    params: dict[str, Any],
    homing: bool,
    t_engage_auth_s: float,
) -> dict[str, Any]:
    """Compute closed-form two-stage head-on delivery + splash + in-water intercept [ASM-032, ASM-034]."""
    y_picket_km = barrier.timeline.y_picket_km
    psi_deg = barrier.inputs.sub_exit_heading_deg
    delivery_offset_km = params["delivery_offset_km"]
    v_deliv_kt = params["v_delivery_knots"]
    v_deliv_km_s = (v_deliv_kt * KNOTS_TO_KMH) / 3600.0
    r_delivery_km = params["r_delivery_km"]
    r_torp_km = params["r_launch_km"]
    r_engage_km = params["r_engage_km"]
    v_wpn_kt = params["v_weapon_knots"]
    v_wpn_km_s = (v_wpn_kt * KNOTS_TO_KMH) / 3600.0
    v_evade_km_s = barrier.timeline.v_evade_km_s

    # Station positioned down-track (South) ahead of oncoming submarine, offset laterally to show angled lead
    side_sign = 1.0 if psi_deg >= 0.0 else -1.0
    x_auth, y_auth = sub_position_at_time(barrier, t_engage_auth_s, t_evade_start_s=None)
    ux_auth, uy_auth = sub_heading_unit_vector(barrier, t_engage_auth_s)

    origin_y_km = y_picket_km + delivery_offset_km
    origin_x_km = x_auth + side_sign * min(12.0, max(5.0, 0.25 * delivery_offset_km))

    # Forward projection of station ahead of submarine at engagement authorization
    ahead_proj_km = (origin_x_km - x_auth) * ux_auth + (origin_y_km - y_auth) * uy_auth

    if homing:
        # Head-on closing distance advantage: D_sep_max = R_torp * (1 + v_evade / v_weapon) [ASM-032]
        head_on_max_sep_km = (
            r_torp_km * (1.0 + (v_evade_km_s / max(v_wpn_km_s, 1e-6))) if v_wpn_km_s > 0.0 else 0.0
        )
        tail_chase_max_sep_km = (
            r_torp_km * max(0.0, 1.0 - (v_evade_km_s / max(v_wpn_km_s, 1e-6))) if v_wpn_km_s > 0.0 else 0.0
        )
        advantage_km = max(0.0, head_on_max_sep_km - tail_chase_max_sep_km)
        # Choose splash point IN FRONT OF submarine within head-on torpedo water range
        target_sep_km = min(
            0.85 * head_on_max_sep_km,
            max(r_engage_km + 2.0, 0.65 * max(0.0, ahead_proj_km)),
        )
    else:
        # Depth charge has zero horizontal speed after drop: must splash right at leading edge of R_engage!
        head_on_max_sep_km = r_engage_km
        advantage_km = 0.0
        target_sep_km = r_engage_km

    # Check strict no-tail-chase rule: delivery station or intercept must be in front of threat!
    tail_chase = ahead_proj_km < -0.5

    t_splash_s = solve_piecewise_intercept_time_s(
        launch_x_km=origin_x_km,
        launch_y_km=origin_y_km,
        barrier=barrier,
        v_interceptor_km_s=v_deliv_km_s,
        t_launch_s=t_engage_auth_s,
        t_evade_start_s=None,
        lead_ahead_km=target_sep_km,
    )
    sx_sp, sy_sp = sub_position_at_time(barrier, t_splash_s, t_evade_start_s=None)
    ux_sp, uy_sp = sub_heading_unit_vector(barrier, t_splash_s)
    splash_x_km = sx_sp + target_sep_km * ux_sp
    splash_y_km = sy_sp + target_sep_km * uy_sp

    # If delivery carrier moved further South than origin by >2 km, it was chasing behind the sub!
    if splash_y_km > origin_y_km + 2.5 and v_deliv_kt < 100.0:
        tail_chase = True

    carrier_dist_km = math.hypot(splash_x_km - origin_x_km, splash_y_km - origin_y_km)

    if homing:
        closing_speed_km_s = max(v_wpn_km_s + v_evade_km_s, 1e-6)
        tau_to_overlap_s = max(0.0, target_sep_km - r_engage_km) / closing_speed_km_s
        tau_to_center_s = target_sep_km / closing_speed_km_s
        torp_water_run_km = v_wpn_km_s * tau_to_center_s
        t_weapon_overlap_s = t_splash_s + tau_to_overlap_s
        max_env_km = r_delivery_km + head_on_max_sep_km
        total_dist_check_ok = (carrier_dist_km <= r_delivery_km) and (torp_water_run_km <= r_torp_km + 1e-3)
    else:
        torp_water_run_km = 0.0
        t_weapon_overlap_s = t_splash_s
        max_env_km = r_delivery_km + r_engage_km
        total_dist_check_ok = carrier_dist_km <= r_delivery_km

    return {
        "origin_x_km": origin_x_km,
        "origin_y_km": origin_y_km,
        "splash_x_km": splash_x_km,
        "splash_y_km": splash_y_km,
        "t_splash_s": t_splash_s,
        "t_weapon_overlap_s": t_weapon_overlap_s,
        "carrier_dist_km": carrier_dist_km,
        "torp_water_run_km": torp_water_run_km,
        "max_env_km": max_env_km,
        "head_on_max_sep_km": head_on_max_sep_km,
        "advantage_km": advantage_km,
        "tail_chase": tail_chase,
        "envelope_ok": total_dist_check_ok,
    }


def evaluate_effector_feasibility(
    effector_id: str,
    barrier: BarrierResult,
    tracking: TrackingResult,
    t_interrogate_s: float,
    overrides: EffectorInput | None = None,
) -> EffectorFeasibility:
    """Evaluate kinematic, leading-envelope, and R_engage dwell-time feasibility [ASM-010, ASM-025, ASM-032]."""
    spec = EFFECTOR_ARCHETYPES[effector_id]
    params = _resolve_effector_params(effector_id, overrides)
    v_evade_kt = barrier.v_evade_knots
    v_evade_km_s = barrier.timeline.v_evade_km_s
    mode = spec["mode"]
    homing = bool(spec.get("homing", False))
    t_kill_s = params["t_kill_min"] * 60.0
    t_engage_auth_s = tracking.t_handoff_s + t_interrogate_s

    feasible = True
    reason = "Feasible"
    t_in_zone_s = t_kill_s
    dwell_pass = True

    if mode == "delivered_effector":
        v_deliv = params["v_delivery_knots"]
        v_w = params["v_weapon_knots"]
        r_engage_km = params["r_engage_km"]
        geom = _compute_delivered_geometry(barrier, tracking, params, homing, t_engage_auth_s)

        if homing:
            t_in_zone_s = t_kill_s if v_w > v_evade_kt else 0.0
        else:
            # Non-homing Depth Charge: sub sprints straight across 2 * R_engage at v_evade
            t_in_zone_s = (2.0 * r_engage_km) / max(v_evade_km_s, 1e-9)
        dwell_pass = t_in_zone_s >= t_kill_s

        if homing and v_w <= v_evade_kt:
            feasible = False
            reason = f"Infeasible vs {v_evade_kt:.0f} kt evade: torpedo {v_w:.0f} kt ≤ v_evade"
        elif (not homing) and v_deliv <= barrier.v_sub_knots * 0.5:
            feasible = False
            reason = f"Infeasible delivery speed: {v_deliv:.0f} kt too slow to intercept"
        elif geom["tail_chase"]:
            feasible = False
            reason = "Behind threat after interrogation (tail-chase prohibited; increase Station Depth)"
        elif not geom["envelope_ok"]:
            feasible = False
            reason = (
                f"Out of reach: carrier {geom['carrier_dist_km']:.1f}/{params['r_delivery_km']:.0f} km"
                + (f" · torp {geom['torp_water_run_km']:.1f}/{params['r_launch_km']:.0f} km" if homing else "")
            )
        elif not dwell_pass:
            feasible = False
            reason = (
                f"Insufficient dwell: sub exits R_engage in {t_in_zone_s / 60.0:.1f}m "
                f"< t_kill {t_kill_s / 60.0:.1f}m at {v_evade_kt:.0f} kt evade"
            )

    elif mode == "loitering_field":
        v_w = params["v_weapon_knots"]
        if v_w > v_evade_kt:
            t_in_zone_s = t_kill_s
        else:
            t_in_zone_s = (2.0 * params["r_loiter_km"]) / max(v_evade_km_s, 1e-9)
        dwell_pass = t_in_zone_s >= t_kill_s
        if v_w <= v_evade_kt and not dwell_pass:
            feasible = False
            reason = (
                f"Insufficient dwell: attack speed {v_w:.0f} kt ≤ {v_evade_kt:.0f} kt evade "
                f"and passive transit {t_in_zone_s / 60.0:.1f}m < t_kill {t_kill_s / 60.0:.1f}m"
            )

    return EffectorFeasibility(
        effector_id=effector_id,
        name=spec["name"],
        short_name=spec["short_name"],
        mode=mode,
        homing=homing,
        platform_group_id=spec["platform_group_id"],
        assumption_id=spec["assumption_id"],
        feasible=feasible,
        reason=reason,
        t_in_zone_s=t_in_zone_s,
        t_kill_s=t_kill_s,
        dwell_pass=dwell_pass,
    )


def evaluate_effector(
    barrier: BarrierResult,
    tracking: TrackingResult,
    effector_input: EffectorInput,
) -> EffectorResult:
    """Evaluate deterministic two-stage effectors, C2 interrogation buffer, & fixed loitering field."""
    eff_id = resolve_effector_archetype_id(effector_input.effector_id)
    if eff_id not in EFFECTOR_ARCHETYPES:
        raise ValueError(f"Unknown effector archetype: {effector_input.effector_id}")
    if effector_input.t_interrogate_min < 0.0:
        raise ValueError("t_interrogate_min must be non-negative.")
    if effector_input.t_recover_min <= 0.0:
        raise ValueError("t_recover_min must be strictly positive.")

    spec = EFFECTOR_ARCHETYPES[eff_id]
    params = _resolve_effector_params(eff_id, effector_input)
    mode = spec["mode"]
    homing = bool(spec.get("homing", False))

    delivery_mode = params["delivery_mode"]
    delivery_label = params["delivery_label"]
    v_delivery_kt = params["v_delivery_knots"]
    delivery_offset_km = params["delivery_offset_km"]
    r_delivery_km = params["r_delivery_km"]
    r_launch_km = params["r_launch_km"]
    r_engage_km = params["r_engage_km"]
    v_weapon_kt = params["v_weapon_knots"]
    t_interrogate_s = effector_input.t_interrogate_min * 60.0  # [ASM-033]
    t_engage_auth_s = tracking.t_handoff_s + t_interrogate_s
    t_kill_s = params["t_kill_min"] * 60.0
    p_eff_nom = max(0.05, min(0.99, params["p_eff"]))
    r_loiter_km = params["r_loiter_km"]
    v_loiter_kt = params["v_loiter_knots"]
    r_comms_val = params["r_comms_km"] if "r_comms_km" in spec["params"] else None
    t_recover_s = effector_input.t_recover_min * 60.0

    # Evaluate feasibility across all 3 effectors
    all_feas: dict[str, EffectorFeasibility] = {
        eid: evaluate_effector_feasibility(
            effector_id=eid,
            barrier=barrier,
            tracking=tracking,
            t_interrogate_s=t_interrogate_s,
            overrides=effector_input if eid == eff_id else None,
        )
        for eid in EFFECTOR_ARCHETYPES
    }
    active_feas = all_feas[eff_id]

    tl = barrier.timeline
    v_sub_km_s = tl.v_km_s
    w_corridor_km = barrier.inputs.corridor_width_km
    y_picket_km = tl.y_picket_km
    y_horizon_end_km = tl.y_end_km
    t_start_s = tl.t_start_s
    t_end_s = tl.t_end_s
    heading_unc_deg = barrier.inputs.heading_uncertainty_deg

    warnings: list[ModelWarning] = []
    vehicles: list[AnimatedVehicle] = []
    comms_links: list[CommsLink] = []
    loiter_tier_counts: list[int] = []
    loiter_total_assets = 0
    loiter_sizing_summary = f"Delivered via {delivery_label} ({v_delivery_kt:.0f} kt)"
    loiter_initial_spacing_km: float | None = None
    loiter_respaced_spacing_km: float | None = None
    loiter_comms_linked: bool | None = None

    x_auth_km, y_auth_km = sub_position_at_time(barrier, t_engage_auth_s, t_evade_start_s=None)
    origin_x_km = x_auth_km + 8.0
    origin_y_km = y_picket_km + delivery_offset_km
    splash_x_km = x_auth_km
    splash_y_km = origin_y_km
    launch_dist_km = 0.0
    max_envelope_km = r_loiter_km
    head_on_adv_km = 0.0
    t_evade_start_s: float | None = None

    if mode == "delivered_effector":
        geom = _compute_delivered_geometry(barrier, tracking, params, homing, t_engage_auth_s)
        origin_x_km = geom["origin_x_km"]
        origin_y_km = geom["origin_y_km"]
        splash_x_km = geom["splash_x_km"]
        splash_y_km = geom["splash_y_km"]
        launch_dist_km = geom["carrier_dist_km"]
        max_envelope_km = geom["max_env_km"]
        head_on_adv_km = geom["advantage_km"]

        # Geometric basket derating if AOU at contact exceeds R_engage
        aou_basket_factor = 1.0
        if tracking.handoff_pass and tracking.r_aou_at_handoff_km > r_engage_km and r_engage_km > 0.0:
            aou_basket_factor = max(0.05, (r_engage_km / tracking.r_aou_at_handoff_km) ** 2)
            warnings.append(
                ModelWarning(
                    code="AOU_EXCEEDS_WEAPON_BASKET",
                    severity="warning",
                    assumption_id="ASM-025",
                    message=(
                        f"AOU ({tracking.r_aou_at_handoff_km:.1f} km) exceeds "
                        f"terminal circle R_engage ({r_engage_km:.1f} km). Effective P_eff "
                        f"derated by {aou_basket_factor:.2f}×."
                    ),
                )
            )

        p_eff_eff = max(0.02, min(0.99, p_eff_nom * aou_basket_factor))

        if not tracking.handoff_pass:
            engaged = False
            outcome_status = "NO_TRACKING_HANDOFF"
            outcome_summary = "No engagement: Behind-picket tracking handoff failed prior to interrogation."
            band = EngagementBand(
                active=False,
                x_start_km=x_auth_km,
                y_start_km=y_auth_km,
                x_end_km=x_auth_km,
                y_end_km=y_auth_km,
                band_depth_km=0.0,
                t_start_s=t_engage_auth_s,
                t_weapon_entry_s=t_engage_auth_s,
                t_neutralized_s=t_engage_auth_s,
                total_engage_duration_s=0.0,
            )
            vehicles.append(
                AnimatedVehicle(
                    id="DELIVERY-ORIGIN",
                    label=f"{delivery_label.upper()} ORIGIN",
                    kind="delivery_origin",
                    color_slot=0,
                    r_bubble_km=r_delivery_km,
                    waypoints=[
                        Waypoint(t_s=t_start_s, x_km=origin_x_km, y_km=origin_y_km, state="READY", bubble_active=False),
                        Waypoint(t_s=t_end_s, x_km=origin_x_km, y_km=origin_y_km, state="READY", bubble_active=False),
                    ],
                )
            )
        elif not active_feas.feasible:
            engaged = False
            lower_reason = active_feas.reason.lower()
            if "dwell" in lower_reason:
                outcome_status = "INSUFFICIENT_DWELL"
            elif "tail-chase" in lower_reason or "behind threat" in lower_reason:
                outcome_status = "INFEASIBLE_TAIL_CHASE"
            elif "reach" in lower_reason or "envelope" in lower_reason:
                outcome_status = "OUT_OF_ENVELOPE"
            else:
                outcome_status = "INFEASIBLE_SPEED"
            outcome_summary = f"Engagement FAILED: {active_feas.reason}."
            warnings.append(
                ModelWarning(
                    code="EFFECTOR_INFEASIBLE",
                    severity="critical",
                    assumption_id="ASM-025",
                    message=outcome_summary,
                )
            )
            band = EngagementBand(
                active=False,
                x_start_km=x_auth_km,
                y_start_km=y_auth_km,
                x_end_km=x_auth_km,
                y_end_km=y_auth_km,
                band_depth_km=0.0,
                t_start_s=t_engage_auth_s,
                t_weapon_entry_s=t_engage_auth_s,
                t_neutralized_s=t_engage_auth_s,
                total_engage_duration_s=0.0,
            )
            vehicles.append(
                AnimatedVehicle(
                    id="DELIVERY-ORIGIN",
                    label=f"{delivery_label.upper()} ORIGIN",
                    kind="delivery_origin",
                    color_slot=0,
                    r_bubble_km=r_delivery_km,
                    waypoints=[
                        Waypoint(t_s=t_start_s, x_km=origin_x_km, y_km=origin_y_km, state="READY", bubble_active=False),
                        Waypoint(t_s=t_end_s, x_km=origin_x_km, y_km=origin_y_km, state="READY", bubble_active=False),
                    ],
                )
            )
        else:
            # Valid Two-Stage Leading Engagement!
            # Stage A: Carrier moves from (origin_x, origin_y) at t_engage_auth_s -> (splash_x, splash_y) at t_splash_s
            # Stage B: Weapon enters water at t_splash_s => Submarine triggers v_evade!
            t_splash_s = geom["t_splash_s"]
            t_weapon_overlap_s = geom["t_weapon_overlap_s"]
            t_evade_start_s = t_splash_s
            t_neutralized_s = t_weapon_overlap_s + t_kill_s

            x_overlap_km, y_overlap_km = sub_position_at_time(
                barrier, t_weapon_overlap_s, t_evade_start_s=t_evade_start_s
            )
            x_neutralized_km, y_neutralized_km = sub_position_at_time(
                barrier, t_neutralized_s, t_evade_start_s=t_evade_start_s
            )
            band_depth_km = max(0.0, y_neutralized_km - y_auth_km)

            engaged = True
            outcome_status = "NEUTRALIZED"
            outcome_summary = (
                f"NEUTRALIZED at +{(t_neutralized_s / 60.0):.1f}m via {delivery_label} ({v_delivery_kt:.0f} kt) "
                f"→ head-on {spec['short_name']} (band {band_depth_km:.1f} km · {effector_input.t_interrogate_min:.0f}m interrogate)."
            )
            band = EngagementBand(
                active=True,
                x_start_km=x_auth_km,
                y_start_km=y_auth_km,
                x_end_km=x_neutralized_km,
                y_end_km=y_neutralized_km,
                band_depth_km=band_depth_km,
                t_start_s=t_engage_auth_s,
                t_weapon_entry_s=t_splash_s,
                t_neutralized_s=t_neutralized_s,
                total_engage_duration_s=t_neutralized_s - t_engage_auth_s,
            )

            # 1. Delivery Station Origin marker
            t_origin_ready = t_splash_s + t_recover_s
            vehicles.append(
                AnimatedVehicle(
                    id="DELIVERY-ORIGIN",
                    label=f"{delivery_label.upper()} STN",
                    kind="delivery_origin",
                    color_slot=0,
                    r_bubble_km=r_delivery_km,
                    waypoints=[
                        Waypoint(t_s=t_start_s, x_km=origin_x_km, y_km=origin_y_km, state="READY", bubble_active=False),
                        Waypoint(t_s=t_engage_auth_s, x_km=origin_x_km, y_km=origin_y_km, state="RECOVERING", bubble_active=True),
                        Waypoint(t_s=t_origin_ready, x_km=origin_x_km, y_km=origin_y_km, state="READY", bubble_active=False),
                        Waypoint(t_s=max(t_end_s, t_origin_ready + 1.0), x_km=origin_x_km, y_km=origin_y_km, state="READY", bubble_active=False),
                    ],
                )
            )

            # 2. Animated Delivery Mechanism carrying munition to splashdown point ahead of threat
            deliv_return_s = t_splash_s + max(60.0, 0.5 * (t_splash_s - t_engage_auth_s))
            vehicles.append(
                AnimatedVehicle(
                    id="DELIVERY-CARRIER",
                    label=f"{delivery_label.upper()} ({v_delivery_kt:.0f} kt)",
                    kind="delivery_carrier",
                    color_slot=0,
                    r_bubble_km=0.0,
                    waypoints=[
                        Waypoint(t_s=t_start_s, x_km=origin_x_km, y_km=origin_y_km, state="READY", bubble_active=False),
                        Waypoint(t_s=t_engage_auth_s, x_km=origin_x_km, y_km=origin_y_km, state="TRANSITING", bubble_active=False),
                        Waypoint(t_s=t_splash_s, x_km=splash_x_km, y_km=splash_y_km, state="RECOVERING", bubble_active=False),
                        Waypoint(t_s=deliv_return_s, x_km=origin_x_km, y_km=origin_y_km, state="EXPENDED", bubble_active=False),
                        Waypoint(t_s=max(t_end_s, deliv_return_s + 1.0), x_km=origin_x_km, y_km=origin_y_km, state="EXPENDED", bubble_active=False),
                    ],
                )
            )

            # 3. In-Water Munition (Torpedo swims head-on at v_weapon; Depth Charge holds at drop point)
            weapon_label = "TORPEDO" if homing else "DEPTH CHARGE"
            wpn_wps: list[Waypoint] = [
                Waypoint(t_s=t_start_s, x_km=splash_x_km, y_km=splash_y_km, state="READY", bubble_active=False),
            ]
            if homing:
                if t_weapon_overlap_s > t_splash_s + 0.5:
                    wpn_wps.append(
                        Waypoint(t_s=t_splash_s, x_km=splash_x_km, y_km=splash_y_km, state="TRANSITING", bubble_active=True)
                    )
                wpn_wps.append(
                    Waypoint(t_s=t_weapon_overlap_s, x_km=x_overlap_km, y_km=y_overlap_km, state="ENGAGED", bubble_active=True)
                )
                wpn_wps.append(
                    Waypoint(t_s=t_neutralized_s, x_km=x_neutralized_km, y_km=y_neutralized_km, state="EXPENDED", bubble_active=False)
                )
                wpn_wps.append(
                    Waypoint(t_s=max(t_end_s, t_neutralized_s + 1.0), x_km=x_neutralized_km, y_km=y_neutralized_km, state="EXPENDED", bubble_active=False)
                )
            else:
                wpn_wps.append(
                    Waypoint(t_s=t_splash_s, x_km=splash_x_km, y_km=splash_y_km, state="ENGAGED", bubble_active=True)
                )
                wpn_wps.append(
                    Waypoint(t_s=t_neutralized_s, x_km=splash_x_km, y_km=splash_y_km, state="EXPENDED", bubble_active=False)
                )
                wpn_wps.append(
                    Waypoint(t_s=max(t_end_s, t_neutralized_s + 1.0), x_km=splash_x_km, y_km=splash_y_km, state="EXPENDED", bubble_active=False)
                )

            vehicles.append(
                AnimatedVehicle(
                    id=f"WPN-{weapon_label[:4]}",
                    label=weapon_label,
                    kind="weapon_effector",
                    color_slot=0,
                    r_bubble_km=r_engage_km,
                    waypoints=wpn_wps,
                )
            )

        expected_shots = (1.0 / p_eff_eff) if p_eff_eff > 0.0 else None
        shots_90 = int(math.ceil(math.log(0.10) / math.log(1.0 - p_eff_eff))) if 0.0 < p_eff_eff < 1.0 else 1
        outcome = EffectorOutcome(
            engaged=engaged,
            status=outcome_status,
            summary=outcome_summary,
            stochastic_mode="deterministic",
            p_eff_nominal=p_eff_nom,
            p_eff_effective=p_eff_eff,
            aou_basket_factor=aou_basket_factor,
            expected_shots=expected_shots,
            shots_for_90pct=shots_90,
            t_in_zone_s=active_feas.t_in_zone_s,
            dwell_pass=active_feas.dwell_pass,
        )

    else:
        # [ASM-021, ASM-026, ASM-030, ASM-033, ASM-034]
        # Fixed Tapered Loitering Munition Field:
        # 1. Honest stationary corridor stations prior to C2 engagement authorization (t_engage_auth_s).
        # 2. Selects the first down-track tier (y_r > y_auth) where a munition can physically converge
        #    at v_loiter IN FRONT OF the submarine before arrival (ZERO teleportation!).
        # 3. Triggers ENGAGED strictly when R_loiter circle overlaps submarine (t_overlap_s),
        #    at which instant submarine kicks into v_evade and munition sprints/homes over t_kill_s!
        y_field_top = y_picket_km + delivery_offset_km
        field_depth_km = max(14.0, y_horizon_end_km - y_field_top)
        dy_step = max(3.0, OVERLAP_SPACING_FACTOR * r_loiter_km)
        n_rows = max(1, min(8, int(math.ceil(field_depth_km / dy_step))))
        dy_cell = field_depth_km / n_rows

        v_loiter_km_s = (v_loiter_kt * KNOTS_TO_KMH) / 3600.0
        r_comms_km = r_comms_val if r_comms_val is not None else 15.0
        loiter_comms_linked = dy_cell <= r_comms_km

        raw_taper_slope = v_loiter_km_s / max(v_sub_km_s, 1e-9)
        if loiter_comms_linked:
            taper_slope = raw_taper_slope
        else:
            taper_slope = max(0.0, raw_taper_slope - math.tan(math.radians(heading_unc_deg)))
            warnings.append(
                ModelWarning(
                    code="LOITER_COMMS_UNLINKED",
                    severity="info",
                    assumption_id="ASM-030",
                    message=(
                        f"Loitering tier spacing ({dy_cell:.1f} km) exceeds acoustic comms R_comms ({r_comms_km:.1f} km). "
                        f"Tapering is bounded by ±{heading_unc_deg:.0f}° heading uncertainty."
                    ),
                )
            )

        vis_half_w = max(barrier.d_km * 1.35, barrier.r_eff_km * 2.2, 34.0)
        tier_ys = [y_field_top + (r + 0.5) * dy_cell for r in range(n_rows)]

        can_attempt = tracking.handoff_pass and active_feas.feasible
        engage_tier: int | None = None
        engage_plan: dict[str, float] = {}
        tier_specs: list[dict[str, Any]] = []

        for r in range(n_rows):
            y_r = tier_ys[r]
            delta_y_r = max(0.0, y_r - y_field_top)
            r_capture_r = r_loiter_km + delta_y_r * taper_slope
            s_lat_r = max(1.0, OVERLAP_SPACING_FACTOR * r_capture_r)
            n_cols_r = max(1, int(math.ceil(w_corridor_km / s_lat_r)))
            loiter_tier_counts.append(n_cols_r)

            s_init_r = w_corridor_km / n_cols_r
            s_respaced_r = compute_even_respace_spacing_km(w_corridor_km, n_cols_r)
            row_phase = 0.5 if (r % 2 == 0) else 0.0

            t_sub_yr, x_sub_yr = sub_time_and_x_at_depth(barrier, y_r, t_evade_start_s=None)
            k_nearest = round((x_sub_yr / s_lat_r) - row_phase)
            x_mun0 = (k_nearest + row_phase) * s_lat_r

            tier_specs.append(
                {
                    "r": r,
                    "y_r": y_r,
                    "s_lat_r": s_lat_r,
                    "n_cols_r": n_cols_r,
                    "s_init_r": s_init_r,
                    "s_respaced_r": s_respaced_r,
                    "x_mun0": x_mun0,
                    "x_sub_yr": x_sub_yr,
                }
            )

            # Check if this tier is in front of the submarine at t_engage_auth_s and can converge in time!
            if can_attempt and engage_tier is None and y_r >= y_auth_km + 0.5:
                if loiter_comms_linked or r == 0:
                    # Cued convergence from (x_mun0, y_r) -> (x_target, y_r) starting strictly at t_engage_auth_s!
                    t_pre_edge, _ = sub_time_and_x_at_depth(
                        barrier, max(tl.y_entry_km, y_r - 0.95 * r_loiter_km), t_evade_start_s=None
                    )
                    dt_avail = max(0.0, t_pre_edge - t_engage_auth_s)
                    max_glide = v_loiter_km_s * dt_avail
                    req_glide = abs(x_sub_yr - x_mun0)
                    if req_glide <= max_glide:
                        x_target = x_sub_yr
                    else:
                        step_sign = 1.0 if x_sub_yr >= x_mun0 else -1.0
                        x_target = x_mun0 + step_sign * max_glide
                else:
                    # Uncued tier holds station until local seeker ring overlaps submarine
                    x_target = x_mun0

                glide_s = abs(x_target - x_mun0) / max(v_loiter_km_s, 1e-6)
                t_glide_done = t_engage_auth_s + glide_s

                t_ov_in, t_ov_out = solve_circle_entry_exit_s(
                    center_x_km=x_target,
                    center_y_km=y_r,
                    radius_km=r_loiter_km,
                    barrier=barrier,
                    t_min_s=t_engage_auth_s,
                    t_evade_start_s=None,
                )
                if t_ov_in is not None and t_glide_done <= t_ov_in + 10.0:
                    engage_tier = r
                    t_overlap_s = max(t_glide_done, t_ov_in)
                    engage_plan = {
                        "x_mun0": x_mun0,
                        "x_target": x_target,
                        "y_r": y_r,
                        "t_glide_done": min(t_overlap_s, t_glide_done),
                        "t_overlap_s": t_overlap_s,
                    }

        tier_centers: list[tuple[str, float, float]] = []
        t_overlap_final_s = t_engage_auth_s
        t_neutralized_s = t_engage_auth_s
        x_neutralized_km = x_auth_km
        y_neutralized_km = y_auth_km

        for ts in tier_specs:
            r = ts["r"]
            y_r = ts["y_r"]
            s_lat_r = ts["s_lat_r"]
            s_init_r = ts["s_init_r"]
            s_respaced_r = ts["s_respaced_r"]
            x_mun0 = ts["x_mun0"]

            if r == engage_tier and can_attempt:
                loiter_initial_spacing_km = s_init_r
                loiter_respaced_spacing_km = s_respaced_r
                x_target = engage_plan["x_target"]
                t_glide_done = engage_plan["t_glide_done"]
                t_overlap_final_s = engage_plan["t_overlap_s"]
                t_evade_start_s = t_overlap_final_s
                t_neutralized_s = t_overlap_final_s + t_kill_s
                x_neutralized_km, y_neutralized_km = sub_position_at_time(
                    barrier, t_neutralized_s, t_evade_start_s=t_evade_start_s
                )
                splash_x_km = x_target
                splash_y_km = y_r
                tier_centers.append((f"LOIT-T{r + 1}", x_target, y_r))

                loit_wps: list[Waypoint] = [
                    Waypoint(t_s=t_start_s, x_km=x_mun0, y_km=y_r, state="READY", bubble_active=True),
                ]
                if abs(x_target - x_mun0) > 0.05 and t_glide_done > t_engage_auth_s + 0.5:
                    loit_wps.append(
                        Waypoint(t_s=t_engage_auth_s, x_km=x_mun0, y_km=y_r, state="TRANSITING", bubble_active=True)
                    )
                    if t_overlap_final_s > t_glide_done + 1.0:
                        loit_wps.append(
                            Waypoint(t_s=t_glide_done, x_km=x_target, y_km=y_r, state="READY", bubble_active=True)
                        )
                else:
                    loit_wps.append(
                        Waypoint(t_s=t_engage_auth_s, x_km=x_mun0, y_km=y_r, state="READY", bubble_active=True)
                    )

                # Engagement ONLY triggers at t_overlap_final_s when R_loiter ring overlaps submarine!
                # Then munition visibly sprints/homes onto the evading submarine over t_kill_s!
                loit_wps.append(
                    Waypoint(t_s=t_overlap_final_s, x_km=x_target, y_km=y_r, state="ENGAGED", bubble_active=True)
                )
                loit_wps.append(
                    Waypoint(t_s=t_neutralized_s, x_km=x_neutralized_km, y_km=y_neutralized_km, state="EXPENDED", bubble_active=False)
                )
                loit_wps.append(
                    Waypoint(t_s=max(t_end_s, t_neutralized_s + 1.0), x_km=x_neutralized_km, y_km=y_neutralized_km, state="EXPENDED", bubble_active=False)
                )
                vehicles.append(
                    AnimatedVehicle(
                        id=f"LOIT-T{r + 1}",
                        label=f"LOIT-T{r + 1}",
                        kind="loitering_munition",
                        color_slot=0,
                        r_bubble_km=r_loiter_km,
                        waypoints=loit_wps,
                    )
                )

                # Remaining active peer munitions in engaged tier evenly re-space over t_recover [ASM-021]
                s_local_respaced = s_lat_r * (s_respaced_r / max(s_init_r, 1e-6))
                for k_side in range(1, 4):
                    x0_pos = x_mun0 + k_side * s_lat_r
                    x0_neg = x_mun0 - k_side * s_lat_r
                    x1_pos = x_mun0 + (k_side - 0.5) * s_local_respaced
                    x1_neg = x_mun0 - (k_side - 0.5) * s_local_respaced
                    added_any = False
                    for side_tag, x0_p, x1_p in (("R", x0_pos, x1_pos), ("L", x0_neg, x1_neg)):
                        if abs(x0_p) <= vis_half_w:
                            shift_s = abs(x1_p - x0_p) / max(v_loiter_km_s, 1e-6)
                            t_respace_end = t_neutralized_s + max(t_recover_s, shift_s)
                            vehicles.append(
                                AnimatedVehicle(
                                    id=f"LOIT-T{r + 1}{side_tag}{k_side}",
                                    label=f"L-T{r + 1}{side_tag}{k_side}",
                                    kind="loitering_peer",
                                    color_slot=0,
                                    r_bubble_km=r_loiter_km,
                                    waypoints=[
                                        Waypoint(t_s=t_start_s, x_km=x0_p, y_km=y_r, state="READY", bubble_active=True),
                                        Waypoint(t_s=t_neutralized_s, x_km=x0_p, y_km=y_r, state="RECOVERING", bubble_active=True),
                                        Waypoint(t_s=t_respace_end, x_km=x1_p, y_km=y_r, state="READY", bubble_active=True),
                                        Waypoint(t_s=max(t_end_s, t_respace_end + 1.0), x_km=x1_p, y_km=y_r, state="READY", bubble_active=True),
                                    ],
                                )
                            )
                            added_any = True
                    if not added_any:
                        break
            else:
                tier_centers.append((f"LOIT-T{r + 1}", x_mun0, y_r))
                for k_off in range(-3, 4):
                    xp = x_mun0 + k_off * s_lat_r
                    if abs(xp) <= vis_half_w:
                        vehicles.append(
                            AnimatedVehicle(
                                id=f"LOIT-T{r + 1}P{k_off + 3}",
                                label=f"L-T{r + 1}",
                                kind="loitering_peer",
                                color_slot=1,
                                r_bubble_km=r_loiter_km,
                                waypoints=[
                                    Waypoint(t_s=t_start_s, x_km=xp, y_km=y_r, state="READY", bubble_active=True),
                                    Waypoint(t_s=t_end_s, x_km=xp, y_km=y_r, state="READY", bubble_active=True),
                                ],
                            )
                        )

        if loiter_comms_linked and can_attempt and engage_tier is not None:
            for r in range(len(tier_centers) - 1):
                id_a, xa, ya = tier_centers[r]
                id_b, xb, yb = tier_centers[r + 1]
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
                            t_start_s=t_engage_auth_s,
                            t_end_s=t_neutralized_s + t_recover_s,
                        )
                    )

        loiter_total_assets = sum(loiter_tier_counts)
        taper_str = " → ".join(str(c) for c in loiter_tier_counts[:5])
        if len(loiter_tier_counts) > 5:
            taper_str += " → …"
        comms_tag = "acoustic relay" if loiter_comms_linked else "uncoupled"
        loiter_sizing_summary = f"{loiter_total_assets} loitering units ({taper_str} / tier · {comms_tag})"

        if not tracking.handoff_pass:
            engaged = False
            outcome_status = "NO_TRACKING_HANDOFF"
            outcome_summary = "No engagement: Behind-picket tracking handoff failed prior to interrogation."
            band = EngagementBand(
                active=False,
                x_start_km=x_auth_km,
                y_start_km=y_auth_km,
                x_end_km=x_auth_km,
                y_end_km=y_auth_km,
                band_depth_km=0.0,
                t_start_s=t_engage_auth_s,
                t_weapon_entry_s=t_engage_auth_s,
                t_neutralized_s=t_engage_auth_s,
                total_engage_duration_s=0.0,
            )
        elif not active_feas.feasible:
            engaged = False
            outcome_status = "INSUFFICIENT_DWELL"
            outcome_summary = f"Engagement FAILED: {active_feas.reason}."
            warnings.append(
                ModelWarning(
                    code="EFFECTOR_INFEASIBLE",
                    severity="critical",
                    assumption_id="ASM-026",
                    message=outcome_summary,
                )
            )
            band = EngagementBand(
                active=False,
                x_start_km=x_auth_km,
                y_start_km=y_auth_km,
                x_end_km=x_auth_km,
                y_end_km=y_auth_km,
                band_depth_km=0.0,
                t_start_s=t_engage_auth_s,
                t_weapon_entry_s=t_engage_auth_s,
                t_neutralized_s=t_engage_auth_s,
                total_engage_duration_s=0.0,
            )
        elif engage_tier is None:
            engaged = False
            outcome_status = "OUT_OF_ENVELOPE"
            outcome_summary = (
                "Engagement FAILED: Submarine passed all loitering tiers during interrogation buffer "
                "or missed uncued seeker rings. Increase Horizon Depth D orAcoustic Comms Range."
            )
            warnings.append(
                ModelWarning(
                    code="LOITER_MISSED_FIELD",
                    severity="critical",
                    assumption_id="ASM-026",
                    message=outcome_summary,
                )
            )
            band = EngagementBand(
                active=False,
                x_start_km=x_auth_km,
                y_start_km=y_auth_km,
                x_end_km=x_auth_km,
                y_end_km=y_auth_km,
                band_depth_km=0.0,
                t_start_s=t_engage_auth_s,
                t_weapon_entry_s=t_engage_auth_s,
                t_neutralized_s=t_engage_auth_s,
                total_engage_duration_s=0.0,
            )
        else:
            engaged = True
            outcome_status = "NEUTRALIZED"
            band_depth_km = max(0.0, y_neutralized_km - y_auth_km)
            outcome_summary = (
                f"NEUTRALIZED by LOIT-T{engage_tier + 1} at +{(t_neutralized_s / 60.0):.1f}m "
                f"(converged → ring overlap at +{(t_overlap_final_s / 60.0):.1f}m · band {band_depth_km:.1f} km)."
            )
            band = EngagementBand(
                active=True,
                x_start_km=x_auth_km,
                y_start_km=y_auth_km,
                x_end_km=x_neutralized_km,
                y_end_km=y_neutralized_km,
                band_depth_km=band_depth_km,
                t_start_s=t_engage_auth_s,
                t_weapon_entry_s=t_overlap_final_s,
                t_neutralized_s=t_neutralized_s,
                total_engage_duration_s=t_neutralized_s - t_engage_auth_s,
            )

        expected_shots = 1.0 / p_eff_nom
        shots_90 = int(math.ceil(math.log(0.10) / math.log(1.0 - p_eff_nom))) if p_eff_nom < 1.0 else 1
        outcome = EffectorOutcome(
            engaged=engaged,
            status=outcome_status,
            summary=outcome_summary,
            stochastic_mode="deterministic",
            p_eff_nominal=p_eff_nom,
            p_eff_effective=p_eff_nom,
            aou_basket_factor=1.0,
            expected_shots=expected_shots,
            shots_for_90pct=shots_90,
            t_in_zone_s=active_feas.t_in_zone_s,
            dwell_pass=active_feas.dwell_pass,
        )

    return EffectorResult(
        effector_id=eff_id,
        effector_name=spec["name"],
        mode=mode,
        homing=homing,
        delivery_mode=delivery_mode,
        delivery_label=delivery_label,
        platform_group_id=spec["platform_group_id"],
        assumption_id=spec["assumption_id"],
        v_delivery_knots=v_delivery_kt,
        delivery_offset_km=delivery_offset_km,
        r_delivery_km=r_delivery_km,
        r_launch_km=r_launch_km,
        r_engage_km=r_engage_km,
        v_weapon_knots=v_weapon_kt,
        t_interrogate_s=t_interrogate_s,
        t_engage_auth_s=t_engage_auth_s,
        t_evade_start_s=t_evade_start_s,
        t_kill_s=t_kill_s,
        t_recover_s=t_recover_s,
        r_loiter_km=r_loiter_km,
        v_loiter_knots=v_loiter_kt,
        r_comms_km=r_comms_val,
        feasible=active_feas.feasible,
        feasibility_reason=active_feas.reason,
        effector_feasibility=all_feas,
        engagement_band=band,
        outcome=outcome,
        origin_x_km=origin_x_km,
        origin_y_km=origin_y_km,
        splash_x_km=splash_x_km,
        splash_y_km=splash_y_km,
        launch_distance_km=launch_dist_km,
        max_envelope_km=max_envelope_km,
        head_on_launch_advantage_km=head_on_adv_km,
        loiter_tier_counts=loiter_tier_counts,
        loiter_total_assets=loiter_total_assets,
        loiter_sizing_summary=loiter_sizing_summary,
        loiter_initial_spacing_km=loiter_initial_spacing_km,
        loiter_respaced_spacing_km=loiter_respaced_spacing_km,
        loiter_comms_linked=loiter_comms_linked,
        vehicles=vehicles,
        comms_links=comms_links,
        warnings=warnings,
    )
