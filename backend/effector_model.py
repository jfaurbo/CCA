"""Phase 1c.1 deterministic effectors, R_launch + R_engage dwell-time rule, and loitering field.

Pure Python calculation module with zero HTTP/web dependencies.
- Straight-line evasive sprint (v_evade) on active lock / weapon entry (no zig-zag tactics) [ASM-009].
- Simplified R_launch + R_engage dwell-time hit validity rule (t_in_zone >= t_kill) [ASM-025].
- Deterministic timeline playback with stochastic-ready P_eff outcome hooks [ASM-022].
- Unified NEUTRALIZED outcome [ASM-023] & derived engagement depth band anchored at y_handoff [ASM-024].
- Loitering munition field mirrors UUV field with acoustic comms (R_comms) & even peer re-spacing [ASM-021, ASM-026, ASM-030].
- Cost, Wave-2 subs, static mines, and endurance cutoffs deferred to Stage 2+ [ASM-007, ASM-008, ASM-027].
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any

from backend.assumptions import (
    DEFAULT_EFFECTOR_ARCHETYPE_ID,
    DEFAULT_T_RECOVER_MIN,
    EFFECTOR_ARCHETYPES,
    FIRE_CONTROL_LOCK_S,
    KNOTS_TO_KMH,
    OVERLAP_SPACING_FACTOR,
)
from backend.barrier_model import BarrierResult, ModelWarning, sub_position_at_time
from backend.tracking_model import (
    AnimatedVehicle,
    CommsLink,
    TrackingResult,
    Waypoint,
    compute_even_respace_spacing_km,
    solve_piecewise_intercept_time_s,
    sub_time_and_x_at_depth,
)


@dataclass(frozen=True)
class EffectorInput:
    """Phase 1c.1 effector selection and per-archetype overrides."""

    effector_id: str = DEFAULT_EFFECTOR_ARCHETYPE_ID
    t_recover_min: float = DEFAULT_T_RECOVER_MIN.value  # [ASM-021, ASM-026]
    # Optional per-effector overrides (None => preset default)
    delivery_offset_km: float | None = None
    r_launch_km: float | None = None
    r_engage_km: float | None = None  # [ASM-025] Terminal engagement/kill circle
    v_weapon_knots: float | None = None
    t_kill_min: float | None = None
    p_eff: float | None = None
    r_loiter_km: float | None = None
    v_loiter_knots: float | None = None
    r_comms_km: float | None = None  # [ASM-030] Loitering field underwater acoustic comms


@dataclass(frozen=True)
class EffectorFeasibility:
    """Kinematic, envelope, and R_engage dwell-time feasibility for an effector [ASM-010, ASM-025]."""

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
    """Derived engagement depth band anchored at tracking handoff along evasive track [ASM-024]."""

    active: bool
    x_start_km: float
    y_start_km: float
    x_end_km: float
    y_end_km: float
    band_depth_km: float
    t_start_s: float
    t_neutralized_s: float
    total_engage_duration_s: float


@dataclass(frozen=True)
class EffectorOutcome:
    """Deterministic engagement outcome with stochastic-ready P_eff hooks [ASM-022, ASM-023]."""

    engaged: bool
    # "NEUTRALIZED" | "NO_TRACKING_HANDOFF" | "OUT_OF_ENVELOPE" | "INFEASIBLE_SPEED" | "INSUFFICIENT_DWELL"
    status: str
    summary: str
    stochastic_mode: str  # "deterministic" (hook for future Monte Carlo Bernoulli draws)
    p_eff_nominal: float
    p_eff_effective: float
    aou_basket_factor: float
    expected_shots: float | None
    shots_for_90pct: int | None
    t_in_zone_s: float
    dwell_pass: bool


@dataclass(frozen=True)
class EffectorResult:
    """Complete Phase 1c.1 effector feasibility, derived band, loitering field, comms, and animation."""

    effector_id: str
    effector_name: str
    mode: str
    homing: bool
    platform_group_id: str  # [ASM-026] Co-location hook for future platform bundling
    assumption_id: str
    # Active resolved parameters
    delivery_offset_km: float
    r_launch_km: float
    r_engage_km: float
    v_weapon_knots: float
    t_kill_s: float
    t_recover_s: float
    r_loiter_km: float
    v_loiter_knots: float
    r_comms_km: float | None
    # Feasibility across all 4 effector archetypes
    feasible: bool
    feasibility_reason: str
    effector_feasibility: dict[str, EffectorFeasibility]
    # Derived engagement band & outcome
    engagement_band: EngagementBand
    outcome: EffectorOutcome
    # Delivery origin & geometry
    origin_x_km: float
    origin_y_km: float
    launch_distance_km: float
    max_envelope_km: float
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
) -> dict[str, float]:
    """Resolve parameter values for an effector using defaults plus optional overrides."""
    spec = EFFECTOR_ARCHETYPES[effector_id]
    p = spec["params"]
    use_ov = overrides is not None and overrides.effector_id == effector_id

    def get_val(key: str, fallback: float = 0.0) -> float:
        if key not in p:
            return fallback
        ov = getattr(overrides, key, None) if use_ov else None
        return float(ov) if ov is not None else float(p[key].value)

    return {
        "delivery_offset_km": get_val("delivery_offset_km"),
        "r_launch_km": get_val("r_launch_km", 0.0),
        "r_engage_km": get_val("r_engage_km", 0.0),
        "v_weapon_knots": get_val("v_weapon_knots", 0.0),
        "t_kill_min": get_val("t_kill_min", 2.5),
        "p_eff": get_val("p_eff", 0.5),
        "r_loiter_km": get_val("r_loiter_km", 0.0),
        "v_loiter_knots": get_val("v_loiter_knots", 0.0),
        "r_comms_km": get_val("r_comms_km", 0.0),
    }


def evaluate_effector_feasibility(
    effector_id: str,
    barrier: BarrierResult,
    tracking: TrackingResult,
    overrides: EffectorInput | None = None,
) -> EffectorFeasibility:
    """Evaluate kinematic, launch-envelope, and R_engage dwell-time feasibility [ASM-009, ASM-025]."""
    spec = EFFECTOR_ARCHETYPES[effector_id]
    params = _resolve_effector_params(effector_id, overrides)
    v_evade_kt = barrier.v_evade_knots
    v_evade_km_s = barrier.timeline.v_evade_km_s
    mode = spec["mode"]
    homing = bool(spec.get("homing", False))
    t_kill_s = params["t_kill_min"] * 60.0

    feasible = True
    reason = "Feasible"
    t_in_zone_s = t_kill_s
    dwell_pass = True

    if mode == "delivered_effector":
        v_w = params["v_weapon_knots"]
        r_engage_km = params["r_engage_km"]
        r_launch_km = params["r_launch_km"]
        origin_y = barrier.timeline.y_picket_km + params["delivery_offset_km"]
        origin_x = (
            -min(10.0, max(3.5, 0.35 * params["delivery_offset_km"]))
            if params["delivery_offset_km"] > 0.0
            else -3.5
        )
        t_launch_s = tracking.t_handoff_s + FIRE_CONTROL_LOCK_S
        t_ev = tracking.t_handoff_s if tracking.handoff_pass else None
        tx, ty = sub_position_at_time(barrier, t_launch_s, t_evade_start_s=t_ev)
        dist_km = math.hypot(tx - origin_x, ty - origin_y)
        max_env = r_launch_km + r_engage_km

        if homing:
            t_in_zone_s = t_kill_s if v_w > v_evade_kt else 0.0
        else:
            # Non-homing pattern (Depth Charge): sub sprints straight across 2 * R_engage at v_evade
            t_in_zone_s = (2.0 * r_engage_km) / max(v_evade_km_s, 1e-9)
        dwell_pass = t_in_zone_s >= t_kill_s

        if homing and v_w <= v_evade_kt:
            feasible = False
            reason = f"Infeasible vs {v_evade_kt:.0f} kt evade: v_weapon {v_w:.0f} kt ≤ v_evade"
        elif (not homing) and v_w <= barrier.v_sub_knots:
            feasible = False
            reason = f"Infeasible delivery speed: v_weapon {v_w:.0f} kt ≤ v_sub"
        elif dist_km > max_env:
            feasible = False
            reason = f"Out of envelope: target {dist_km:.1f} km > R_launch+R_engage ({max_env:.1f} km)"
        elif not dwell_pass:
            feasible = False
            reason = (
                f"Insufficient dwell: sub exits R_engage in {t_in_zone_s / 60.0:.1f}m "
                f"< t_kill {t_kill_s / 60.0:.1f}m at {v_evade_kt:.0f} kt evade"
            )

    elif mode == "loitering_field":
        # Loitering unit dwell inside R_loiter against evading sub [ASM-025, ASM-026]
        t_in_zone_s = (2.0 * params["r_loiter_km"]) / max(v_evade_km_s, 1e-9)
        dwell_pass = t_in_zone_s >= t_kill_s
        if not dwell_pass:
            feasible = False
            reason = (
                f"Insufficient dwell: sub exits R_loiter in {t_in_zone_s / 60.0:.1f}m "
                f"< t_kill {t_kill_s / 60.0:.1f}m at {v_evade_kt:.0f} kt evade"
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
    """Evaluate Phase 1c.1 deterministic effector engagement, dwell rule, derived band & loitering field."""
    eff_id = effector_input.effector_id
    if eff_id not in EFFECTOR_ARCHETYPES:
        raise ValueError(f"Unknown effector archetype: {eff_id}")
    if effector_input.t_recover_min <= 0.0:
        raise ValueError("t_recover_min must be strictly positive.")

    spec = EFFECTOR_ARCHETYPES[eff_id]
    params = _resolve_effector_params(eff_id, effector_input)
    mode = spec["mode"]
    homing = bool(spec.get("homing", False))

    delivery_offset_km = params["delivery_offset_km"]
    r_launch_km = params["r_launch_km"]
    r_engage_km = params["r_engage_km"]
    v_weapon_kt = params["v_weapon_knots"]
    t_kill_s = params["t_kill_min"] * 60.0
    p_eff_nom = max(0.05, min(0.99, params["p_eff"]))
    r_loiter_km = params["r_loiter_km"]
    v_loiter_kt = params["v_loiter_knots"]
    r_comms_val = params["r_comms_km"] if "r_comms_km" in spec["params"] else None
    t_recover_s = effector_input.t_recover_min * 60.0

    # Evaluate feasibility across all 4 effectors
    all_feas: dict[str, EffectorFeasibility] = {
        eid: evaluate_effector_feasibility(
            effector_id=eid,
            barrier=barrier,
            tracking=tracking,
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
    t_evade_s = tracking.t_handoff_s if tracking.handoff_pass else None

    warnings: list[ModelWarning] = []
    vehicles: list[AnimatedVehicle] = []
    comms_links: list[CommsLink] = []
    loiter_tier_counts: list[int] = []
    loiter_total_assets = 0
    loiter_sizing_summary = "Delivered single-salvo effector"
    loiter_initial_spacing_km: float | None = None
    loiter_respaced_spacing_km: float | None = None
    loiter_comms_linked: bool | None = None

    origin_x_km = (
        -min(10.0, max(3.5, 0.35 * delivery_offset_km)) if delivery_offset_km > 0.0 else -3.5
    )
    origin_y_km = y_picket_km + delivery_offset_km
    t_launch_nom_s = tracking.t_handoff_s + FIRE_CONTROL_LOCK_S
    tx_nom, ty_nom = sub_position_at_time(barrier, t_launch_nom_s, t_evade_start_s=t_evade_s)
    launch_dist_km = math.hypot(tx_nom - origin_x_km, ty_nom - origin_y_km)
    max_envelope_km = r_launch_km + r_engage_km if mode == "delivered_effector" else r_loiter_km

    if mode == "delivered_effector":
        # [ASM-009, ASM-024, ASM-025] Delivered effector vs straight-line evading submarine
        v_weapon_km_s = (v_weapon_kt * KNOTS_TO_KMH) / 3600.0

        # Simple geometric basket derating if AOU at handoff exceeds R_engage (no Koopman math)
        aou_basket_factor = 1.0
        if tracking.handoff_pass and tracking.r_aou_at_handoff_km > r_engage_km and r_engage_km > 0.0:
            aou_basket_factor = max(0.05, (r_engage_km / tracking.r_aou_at_handoff_km) ** 2)
            warnings.append(
                ModelWarning(
                    code="AOU_EXCEEDS_WEAPON_BASKET",
                    severity="warning",
                    assumption_id="ASM-025",
                    message=(
                        f"AOU at handoff ({tracking.r_aou_at_handoff_km:.1f} km) exceeds "
                        f"terminal kill circle R_engage ({r_engage_km:.1f} km). Effective P_eff "
                        f"derated by {aou_basket_factor:.2f}×."
                    ),
                )
            )

        p_eff_eff = max(0.02, min(0.99, p_eff_nom * aou_basket_factor))

        if not tracking.handoff_pass:
            engaged = False
            outcome_status = "NO_TRACKING_HANDOFF"
            outcome_summary = "No engagement: Behind-picket tracking handoff failed prior to weapon release."
            band = EngagementBand(
                active=False,
                x_start_km=tracking.handoff_x_km,
                y_start_km=tracking.handoff_y_km,
                x_end_km=tracking.handoff_x_km,
                y_end_km=tracking.handoff_y_km,
                band_depth_km=0.0,
                t_start_s=tracking.t_handoff_s,
                t_neutralized_s=tracking.t_handoff_s,
                total_engage_duration_s=0.0,
            )
            vehicles.append(
                AnimatedVehicle(
                    id="DELIVERY-ORIGIN",
                    label="DELIVERY ORIGIN",
                    kind="delivery_origin",
                    color_slot=0,
                    r_bubble_km=r_launch_km,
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
            elif "envelope" in lower_reason:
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
                x_start_km=tracking.handoff_x_km,
                y_start_km=tracking.handoff_y_km,
                x_end_km=tracking.handoff_x_km,
                y_end_km=tracking.handoff_y_km,
                band_depth_km=0.0,
                t_start_s=tracking.t_handoff_s,
                t_neutralized_s=tracking.t_handoff_s,
                total_engage_duration_s=0.0,
            )
            vehicles.append(
                AnimatedVehicle(
                    id="DELIVERY-ORIGIN",
                    label="DELIVERY ORIGIN",
                    kind="delivery_origin",
                    color_slot=0,
                    r_bubble_km=r_launch_km,
                    waypoints=[
                        Waypoint(t_s=t_start_s, x_km=origin_x_km, y_km=origin_y_km, state="READY", bubble_active=False),
                        Waypoint(t_s=t_end_s, x_km=origin_x_km, y_km=origin_y_km, state="READY", bubble_active=False),
                    ],
                )
            )
        else:
            # Valid deterministic engagement against straight-line evading submarine [ASM-009, ASM-022..025]
            t_launch_s = t_launch_nom_s
            t_weapon_arrive_s = solve_piecewise_intercept_time_s(
                launch_x_km=origin_x_km,
                launch_y_km=origin_y_km,
                barrier=barrier,
                v_interceptor_km_s=v_weapon_km_s,
                t_launch_s=t_launch_s,
                t_evade_start_s=t_evade_s,
            )
            t_neutralized_s = t_weapon_arrive_s + t_kill_s
            x_engage_start_km = tracking.handoff_x_km
            y_engage_start_km = tracking.handoff_y_km
            x_weapon_arr_km, y_weapon_arr_km = sub_position_at_time(
                barrier, t_weapon_arrive_s, t_evade_start_s=t_evade_s
            )
            x_neutralized_km, y_neutralized_km = sub_position_at_time(
                barrier, t_neutralized_s, t_evade_start_s=t_evade_s
            )
            band_depth_km = max(0.0, y_neutralized_km - y_engage_start_km)

            engaged = True
            outcome_status = "NEUTRALIZED"
            outcome_summary = (
                f"NEUTRALIZED at +{(t_neutralized_s / 60.0):.1f}m vs {barrier.v_evade_knots:.0f} kt evade "
                f"(band {band_depth_km:.1f} km · dwell {active_feas.t_in_zone_s / 60.0:.1f}m ≥ {t_kill_s / 60.0:.1f}m)."
            )
            band = EngagementBand(
                active=True,
                x_start_km=x_engage_start_km,
                y_start_km=y_engage_start_km,
                x_end_km=x_neutralized_km,
                y_end_km=y_neutralized_km,
                band_depth_km=band_depth_km,
                t_start_s=tracking.t_handoff_s,
                t_neutralized_s=t_neutralized_s,
                total_engage_duration_s=t_neutralized_s - tracking.t_handoff_s,
            )

            t_origin_ready = t_launch_s + t_recover_s
            vehicles.append(
                AnimatedVehicle(
                    id="DELIVERY-ORIGIN",
                    label="DELIVERY ORIGIN",
                    kind="delivery_origin",
                    color_slot=0,
                    r_bubble_km=r_launch_km,
                    waypoints=[
                        Waypoint(t_s=t_start_s, x_km=origin_x_km, y_km=origin_y_km, state="READY", bubble_active=False),
                        Waypoint(t_s=t_launch_s, x_km=origin_x_km, y_km=origin_y_km, state="RECOVERING", bubble_active=True),
                        Waypoint(t_s=t_origin_ready, x_km=origin_x_km, y_km=origin_y_km, state="READY", bubble_active=False),
                        Waypoint(t_s=max(t_end_s, t_origin_ready + 1.0), x_km=origin_x_km, y_km=origin_y_km, state="READY", bubble_active=False),
                    ],
                )
            )

            weapon_label = spec["short_name"].split()[0].upper()
            wpn_wps = [
                Waypoint(t_s=t_start_s, x_km=origin_x_km, y_km=origin_y_km, state="READY", bubble_active=False),
                Waypoint(t_s=t_launch_s, x_km=origin_x_km, y_km=origin_y_km, state="TRANSITING", bubble_active=False),
                Waypoint(t_s=t_weapon_arrive_s, x_km=x_weapon_arr_km, y_km=y_weapon_arr_km, state="ENGAGED", bubble_active=True),
            ]
            if homing:
                wpn_wps.append(
                    Waypoint(t_s=t_neutralized_s, x_km=x_neutralized_km, y_km=y_neutralized_km, state="EXPENDED", bubble_active=False)
                )
                wpn_wps.append(
                    Waypoint(t_s=max(t_end_s, t_neutralized_s + 1.0), x_km=x_neutralized_km, y_km=y_neutralized_km, state="EXPENDED", bubble_active=False)
                )
            else:
                # Non-homing pattern holds at drop center during lethal dwell, then EXPENDED
                wpn_wps.append(
                    Waypoint(t_s=t_neutralized_s, x_km=x_weapon_arr_km, y_km=y_weapon_arr_km, state="EXPENDED", bubble_active=False)
                )
                wpn_wps.append(
                    Waypoint(t_s=max(t_end_s, t_neutralized_s + 1.0), x_km=x_weapon_arr_km, y_km=y_weapon_arr_km, state="EXPENDED", bubble_active=False)
                )

            vehicles.append(
                AnimatedVehicle(
                    id=f"WPN-{weapon_label}",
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
        # [ASM-021, ASM-026, ASM-030] Dynamic Tapered Loitering Munitions Field with R_comms
        y_field_top = y_picket_km + delivery_offset_km
        field_depth_km = max(10.0, y_horizon_end_km - y_field_top)
        dy_step = max(2.5, OVERLAP_SPACING_FACTOR * r_loiter_km)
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

        vis_half_w = max(barrier.d_km * 1.25, barrier.r_eff_km * 2.1, 32.0)

        tier_ys = [y_field_top + (r + 0.5) * dy_cell for r in range(n_rows)]
        engage_tier = 0
        for idx, yr in enumerate(tier_ys):
            if yr + r_loiter_km >= tracking.handoff_y_km:
                engage_tier = idx
                break

        can_engage = tracking.handoff_pass and active_feas.feasible
        t_trigger_s = tracking.t_handoff_s
        t_neutralized_s = tracking.t_handoff_s
        x_engage_start_km = tracking.handoff_x_km
        y_engage_start_km = tracking.handoff_y_km
        x_neutralized_km = tracking.handoff_x_km
        y_neutralized_km = tracking.handoff_y_km
        tier_centers: list[tuple[str, float, float]] = []

        for r in range(n_rows):
            y_r = tier_ys[r]
            delta_y_r = max(0.0, y_r - y_picket_km)
            r_capture_r = r_loiter_km + delta_y_r * taper_slope
            s_lat_r = max(1.0, OVERLAP_SPACING_FACTOR * r_capture_r)
            n_cols_r = max(1, int(math.ceil(w_corridor_km / s_lat_r)))
            loiter_tier_counts.append(n_cols_r)

            s_init_r = w_corridor_km / n_cols_r
            s_respaced_r = compute_even_respace_spacing_km(w_corridor_km, n_cols_r)  # [ASM-021]

            _, x_sub_at_yr = sub_time_and_x_at_depth(barrier, y_r, t_evade_start_s=t_evade_s)
            max_shift_km = max(0.0, delta_y_r * taper_slope * 0.65)
            x_start_r = x_sub_at_yr + (((-1.0) ** (r + 1)) * min(0.42 * s_lat_r, max_shift_km))
            tier_centers.append((f"LOIT-T{r + 1}", x_start_r, y_r))

            if r == engage_tier and can_engage:
                loiter_initial_spacing_km = s_init_r
                loiter_respaced_spacing_km = s_respaced_r

                y_sub_trigger = max(tracking.handoff_y_km, y_r - r_loiter_km)
                t_trig_calc, x_sub_trigger = sub_time_and_x_at_depth(
                    barrier, y_sub_trigger, t_evade_start_s=t_evade_s
                )
                t_trigger_s = max(tracking.t_handoff_s, t_trig_calc)
                t_neutralized_s = t_trigger_s + t_kill_s
                x_neutralized_km, y_neutralized_km = sub_position_at_time(
                    barrier, t_neutralized_s, t_evade_start_s=t_evade_s
                )

                glide_s = abs(x_sub_trigger - x_start_r) / max(v_loiter_km_s, 1e-6)
                t_conv_start = max(tracking.t_handoff_s, t_trigger_s - glide_s)

                loit_wps = [
                    Waypoint(t_s=t_start_s, x_km=x_start_r, y_km=y_r, state="READY", bubble_active=False),
                    Waypoint(t_s=t_conv_start, x_km=x_start_r, y_km=y_r, state="TRANSITING", bubble_active=False),
                    Waypoint(t_s=t_trigger_s, x_km=x_sub_trigger, y_km=y_sub_trigger, state="ENGAGED", bubble_active=True),
                    Waypoint(t_s=t_neutralized_s, x_km=x_neutralized_km, y_km=y_neutralized_km, state="EXPENDED", bubble_active=False),
                    Waypoint(t_s=max(t_end_s, t_neutralized_s + 1.0), x_km=x_neutralized_km, y_km=y_neutralized_km, state="EXPENDED", bubble_active=False),
                ]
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

                # [ASM-021] Remaining active peer munitions in engaged tier evenly re-space over t_recover
                s_local_respaced = s_lat_r * (s_respaced_r / max(s_init_r, 1e-6))
                k_side = 1
                while k_side <= 3:
                    x0_pos = x_start_r + k_side * s_lat_r
                    x0_neg = x_start_r - k_side * s_lat_r
                    x1_pos = x_start_r + (k_side - 0.5) * s_local_respaced
                    x1_neg = x_start_r - (k_side - 0.5) * s_local_respaced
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
                                        Waypoint(t_s=t_start_s, x_km=x0_p, y_km=y_r, state="READY", bubble_active=False),
                                        Waypoint(t_s=t_neutralized_s, x_km=x0_p, y_km=y_r, state="RECOVERING", bubble_active=False),
                                        Waypoint(t_s=t_respace_end, x_km=x1_p, y_km=y_r, state="READY", bubble_active=False),
                                        Waypoint(t_s=max(t_end_s, t_respace_end + 1.0), x_km=x1_p, y_km=y_r, state="READY", bubble_active=False),
                                    ],
                                )
                            )
                            added_any = True
                    if not added_any:
                        break
                    k_side += 1
            else:
                for k_off in range(-3, 4):
                    xp = x_start_r + k_off * s_lat_r
                    if abs(xp) <= vis_half_w:
                        vehicles.append(
                            AnimatedVehicle(
                                id=f"LOIT-T{r + 1}P{k_off + 3}",
                                label=f"L-T{r + 1}",
                                kind="loitering_peer",
                                color_slot=1,
                                r_bubble_km=r_loiter_km,
                                waypoints=[
                                    Waypoint(t_s=t_start_s, x_km=xp, y_km=y_r, state="READY", bubble_active=False),
                                    Waypoint(t_s=t_end_s, x_km=xp, y_km=y_r, state="READY", bubble_active=False),
                                ],
                            )
                        )

        if loiter_comms_linked and can_engage:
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
                            t_start_s=tracking.t_handoff_s,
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
            outcome_summary = "No engagement: Behind-picket tracking handoff failed prior to loitering cue."
            band = EngagementBand(
                active=False,
                x_start_km=x_engage_start_km,
                y_start_km=y_engage_start_km,
                x_end_km=x_engage_start_km,
                y_end_km=y_engage_start_km,
                band_depth_km=0.0,
                t_start_s=tracking.t_handoff_s,
                t_neutralized_s=tracking.t_handoff_s,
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
                x_start_km=x_engage_start_km,
                y_start_km=y_engage_start_km,
                x_end_km=x_engage_start_km,
                y_end_km=y_engage_start_km,
                band_depth_km=0.0,
                t_start_s=tracking.t_handoff_s,
                t_neutralized_s=tracking.t_handoff_s,
                total_engage_duration_s=0.0,
            )
        else:
            engaged = True
            outcome_status = "NEUTRALIZED"
            band_depth_km = max(0.0, y_neutralized_km - y_engage_start_km)
            outcome_summary = (
                f"NEUTRALIZED by LOIT-T{engage_tier + 1} at +{(t_neutralized_s / 60.0):.1f}m "
                f"(band {band_depth_km:.1f} km · dwell {active_feas.t_in_zone_s / 60.0:.1f}m ≥ {t_kill_s / 60.0:.1f}m)."
            )
            band = EngagementBand(
                active=True,
                x_start_km=x_engage_start_km,
                y_start_km=y_engage_start_km,
                x_end_km=x_neutralized_km,
                y_end_km=y_neutralized_km,
                band_depth_km=band_depth_km,
                t_start_s=tracking.t_handoff_s,
                t_neutralized_s=t_neutralized_s,
                total_engage_duration_s=t_neutralized_s - tracking.t_handoff_s,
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
        platform_group_id=spec["platform_group_id"],
        assumption_id=spec["assumption_id"],
        delivery_offset_km=delivery_offset_km,
        r_launch_km=r_launch_km,
        r_engage_km=r_engage_km,
        v_weapon_knots=v_weapon_kt,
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
        launch_distance_km=launch_dist_km,
        max_envelope_km=max_envelope_km,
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
