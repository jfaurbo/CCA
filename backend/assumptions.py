"""Centralized open-source baselines, derating bounds, and model constants.

Every hardcoded constant or heuristic is explicitly tagged with its matching
ID from ASSUMPTIONS.md (ASM-xxx / SIMP-xxx) for end-to-end traceability.
Cost models are deferred to Stage 2+ [ASM-007, ASM-016].
"""

from __future__ import annotations

from typing import Any

from backend.parameters import ParamRange

# Exact international nautical mile conversion (1 knot = 1.852 km/h)
KNOTS_TO_KMH: float = 1.852

# [ASM-002] Yasen-M (Project 885M SSGN) open-source threat reference baseline
YASEN_M_BASELINE: dict[str, Any] = {
    "id": "yasen_m_885m",
    "name": "Yasen-M (Project 885M SSGN)",
    "assumption_id": "ASM-002",
    "simplification_id": "SIMP-001",
    "quiet_speed_range_knots": [8.0, 10.0],  # [ASM-002]
    "sprint_speed_range_knots": [24.0, 31.0],  # [ASM-002, ASM-009]
    "hull_length_m": 130.0,  # [ASM-002]
    "hull_beam_m": 13.0,  # [ASM-002]
    "autonomous_speed_hook": "deferred_stage_2",  # [ASM-009, ASM-027]
    "source_note": (
        "Open-source naval estimates (USNI, CRS, Jane's). Quiet mode fixes transit at "
        "quietest tactical speed [SIMP-001]; Sprint/Dash mode increases v_sub and applies "
        "passive acoustic multiplier [ASM-009]."
    ),
}

# [ASM-003] Passive array-length-driven nominal detection range power-law constants
DEFAULT_R_BASE_KM = ParamRange(
    key="r_base_km",
    label="Reference Nominal Range (R_base)",
    value=18.0,  # [ASM-003]
    min_val=5.0,
    max_val=50.0,
    step=0.5,
    unit="km",
    assumption_id="ASM-003",
    description="Nominal passive detection range at reference aperture length L_base.",
)

DEFAULT_L_BASE_M = ParamRange(
    key="l_base_m",
    label="Reference Array Length (L_base)",
    value=200.0,  # [ASM-003]
    min_val=50.0,
    max_val=500.0,
    step=10.0,
    unit="m",
    assumption_id="ASM-003",
    description="Reference passive linear array aperture length for R_base.",
)

DEFAULT_ALPHA = ParamRange(
    key="alpha",
    label="Aperture Scaling Exponent (α)",
    value=0.45,  # [ASM-003]
    min_val=0.30,
    max_val=0.55,
    step=0.01,
    unit="",
    assumption_id="ASM-003",
    description="Power-law exponent linking passive array length L to nominal detection range.",
)

# [ASM-004] Cookie-cutter binary step detection threshold
COOKIE_CUTTER_PD_INSIDE: float = 1.0  # [ASM-004]
COOKIE_CUTTER_PD_OUTSIDE: float = 0.0  # [ASM-004]

# [ASM-005] Confidence derating factor (R_eff = eta * R_nom)
DEFAULT_ETA = ParamRange(
    key="eta",
    label="Confidence Derating (η)",
    value=0.75,  # [ASM-005]
    min_val=0.50,
    max_val=1.00,
    step=0.01,
    unit="",
    assumption_id="ASM-005",
    description="Reduced-order derating multiplier converting R_nom into R_eff.",
)

# [ASM-006, ASM-017] Canonical 2-sensor picket spacing & constraint ratios
MIN_SPACING_TO_REFF_RATIO: float = 0.5  # [ASM-006] Floor: d >= 0.5 * R_eff
GAP_SPACING_TO_REFF_RATIO: float = 2.0  # [ASM-006] Coverage gap warning: d >= 2.0 * R_eff

DEFAULT_PICKET_SPACING_KM = ParamRange(
    key="picket_spacing_km",
    label="Picket Sensor Spacing (d)",
    value=20.0,  # [ASM-017]
    min_val=5.0,
    max_val=80.0,
    step=0.5,
    unit="km",
    assumption_id="ASM-017",
    description="Lateral spacing between the two canonical picket sensors defining the saddle geometry.",
)

DEFAULT_ARRAY_LENGTH_M = ParamRange(
    key="array_length_m",
    label="Array Length (L)",
    value=200.0,  # [ASM-003]
    min_val=50.0,
    max_val=1000.0,
    step=10.0,
    unit="m",
    assumption_id="ASM-003",
    description="Passive hydrophone array aperture length per homogeneous picket node.",
)

# [SIMP-001] Submarine quiet tactical transit speed
DEFAULT_V_QUIET_KNOTS = ParamRange(
    key="v_quiet_knots",
    label="Quiet Transit Speed (v_quiet)",
    value=9.0,  # [SIMP-001]
    min_val=4.0,
    max_val=20.0,
    step=0.5,
    unit="kt",
    assumption_id="SIMP-001",
    description="Fixed quiet tactical transit speed used as worst-case passive detection baseline.",
)

# [ASM-009] Submarine Sprint/Dash speed & acoustic bubble multiplier
DEFAULT_V_SPRINT_SUB_KNOTS = ParamRange(
    key="v_sprint_sub_knots",
    label="Sprint / Dash Speed (v_sub)",
    value=25.0,  # [ASM-009]
    min_val=18.0,
    max_val=31.0,
    step=0.5,
    unit="kt",
    assumption_id="ASM-009",
    description="Yasen-M high-speed dash velocity when Sub Speed Toggle is set to Sprint/Dash.",
)

DEFAULT_K_ACOUSTIC_SPRINT = ParamRange(
    key="k_acoustic_sprint",
    label="Sprint Passive Acoustic Factor",
    value=1.65,  # [ASM-009]
    min_val=1.25,
    max_val=2.20,
    step=0.05,
    unit="×",
    assumption_id="ASM-009",
    description="Passive range/bubble expansion factor applied during Sprint/Dash mode.",
)

ACTIVE_SONAR_SPRINT_FACTOR: float = 1.0  # [ASM-009]

# Shared Setup tab parameters (common across all capabilities)
DEFAULT_CORRIDOR_WIDTH_KM = ParamRange(
    key="corridor_width_km",
    label="Total Corridor Width (W)",
    value=120.0,  # [ASM-017]
    min_val=30.0,
    max_val=500.0,
    step=10.0,
    unit="km",
    assumption_id="ASM-017",
    description="Total geographic choke/corridor width used to compute analytical asset counts.",
)

DEFAULT_TRANSIT_DEPTH_KM = ParamRange(
    key="transit_depth_km",
    label="Simulation Horizon Depth (D)",
    value=95.0,  # [ASM-019]
    min_val=40.0,
    max_val=250.0,
    step=5.0,
    unit="km",
    assumption_id="ASM-019",
    description="North-south water box depth for visualizing transit, tracking, and engagement.",
)

DEFAULT_R0_AOU_KM = ParamRange(
    key="r0_aou_km",
    label="Initial Cue Uncertainty (r_0)",
    value=2.5,  # [ASM-011]
    min_val=0.5,
    max_val=10.0,
    step=0.5,
    unit="km",
    assumption_id="ASM-011",
    description="Initial AOU radius at leading-edge detection t=0 before tracker handoff.",
)

DEFAULT_T_CUE_MIN = ParamRange(
    key="t_cue_min",
    label="C2 Cue Latency (t_cue)",
    value=2.0,  # [ASM-012]
    min_val=0.0,
    max_val=15.0,
    step=0.5,
    unit="min",
    assumption_id="ASM-012",
    description="Classification & command relay delay after t=0 prior to tracker launch.",
)

DEFAULT_T_RECOVER_MIN = ParamRange(
    key="t_recover_min",
    label="Field Recovery / Re-Space (t_recover)",
    value=10.0,  # [ASM-021, ASM-026]
    min_val=2.0,
    max_val=30.0,
    step=1.0,
    unit="min",
    assumption_id="ASM-021",
    description="Duration for field recovery, comm-surface, or even peer re-spacing after departure/expenditure.",
)

# Stage 1b / Phase 1c physical timing constants
C2_CUE_LATENCY_S: float = 120.0  # [ASM-012]
HANDOFF_TARGET_MARGIN_S: float = 180.0  # [ASM-012]
HELO_DIP_CYCLE_S: float = 360.0  # [ASM-013]
HELO_PAIR_SIZE: int = 2  # [ASM-013]
UUV_COMM_SURFACE_S: float = 600.0  # [ASM-014, ASM-021]
UUV_MIN_LEG_DWELL_S: float = 240.0  # [ASM-010, ASM-014]
STATIC_SENSOR_MIN_DWELL_S: float = 120.0  # [ASM-010]
OVERLAP_SPACING_FACTOR: float = 1.5  # [ASM-013, ASM-014, ASM-018]

# [ASM-013, ASM-014, ASM-015, ASM-018, ASM-020, ASM-021] Stage 1b.v2 Tracking Archetypes
TRACKER_ARCHETYPES: dict[str, dict[str, Any]] = {
    "aircraft_sonobuoy": {
        "id": "aircraft_sonobuoy",
        "name": "Fast Aircraft + Sonobuoys",
        "short_name": "Fast Aircraft + Sonobuoys",
        "mode": "air_sonobuoy",
        "sensor_type": "passive",
        "speculative": False,
        "platform_group_id": "tracker_mpa",
        "assumption_id": "ASM-013",
        "stage2_note": "MPA ladder-track sonobuoy seeding range overhead deferred to Stage 2+ [ASM-020].",
        "summary": "High-speed MPA dashing from standoff orbit to seed passive sonobuoys ahead of AOU growth (ladder-track range noted in ASM-020).",
        "params": {
            "v_sprint_knots": ParamRange(
                key="v_sprint_knots",
                label="Aircraft Sprint Speed (v_sprint)",
                value=320.0,  # [ASM-013]
                min_val=180.0,
                max_val=500.0,
                step=10.0,
                unit="kt",
                assumption_id="ASM-013",
                description="MPA dash speed from standoff standby orbit to cue datum.",
            ),
            "r_track_km": ParamRange(
                key="r_track_km",
                label="Sonobuoy Bubble (R_track)",
                value=5.0,  # [ASM-013]
                min_val=1.5,
                max_val=15.0,
                step=0.5,
                unit="km",
                assumption_id="ASM-013",
                description="Nominal passive acoustic radius per deployed sonobuoy.",
            ),
            "standby_offset_km": ParamRange(
                key="standby_offset_km",
                label="Standby Orbit Offset",
                value=120.0,  # [ASM-013]
                min_val=20.0,
                max_val=350.0,
                step=10.0,
                unit="km",
                assumption_id="ASM-013",
                description="Standoff distance behind picket prior to cue dispatch.",
            ),
        },
    },
    "helicopter_dipping": {
        "id": "helicopter_dipping",
        "name": "Helicopters (Dipping Sonar)",
        "short_name": "Helicopters (Dipping Sonar)",
        "mode": "helo_dipping",
        "sensor_type": "active",
        "speculative": False,
        "platform_group_id": "tracker_helo_pair",
        "assumption_id": "ASM-013",
        "summary": "Alternating 2-helo leapfrog pair (HELO-A / HELO-B): active dipper holds track while partner leapfrogs ahead (max 1–2 rings ever active).",
        "params": {
            "v_sprint_knots": ParamRange(
                key="v_sprint_knots",
                label="Helo Dash Speed (v_sprint)",
                value=135.0,  # [ASM-013]
                min_val=80.0,
                max_val=220.0,
                step=5.0,
                unit="kt",
                assumption_id="ASM-013",
                description="Helicopter transit and leapfrog reposition speed.",
            ),
            "r_track_km": ParamRange(
                key="r_track_km",
                label="Active Dip Bubble (R_track)",
                value=6.0,  # [ASM-013]
                min_val=2.0,
                max_val=18.0,
                step=0.5,
                unit="km",
                assumption_id="ASM-013",
                description="Active dipping sonar detection radius (speed-invariant [ASM-009]).",
            ),
            "standby_offset_km": ParamRange(
                key="standby_offset_km",
                label="Standby Line Offset",
                value=22.0,  # [ASM-013]
                min_val=10.0,
                max_val=80.0,
                step=2.0,
                unit="km",
                assumption_id="ASM-013",
                description="Behind-picket standby patrol offset for helicopter pair.",
            ),
        },
    },
    "usv": {
        "id": "usv",
        "name": "USV (Uncrewed Surface)",
        "short_name": "USV (Uncrewed Surface)",
        "mode": "mobile_pacer",
        "sensor_type": "passive",
        "speculative": False,
        "platform_group_id": "tracker_usv",
        "assumption_id": "ASM-013",
        "summary": "Uncrewed surface trackers spaced behind picket to intercept just before passive exit and pace the target continuously.",
        "params": {
            "v_sprint_knots": ParamRange(
                key="v_sprint_knots",
                label="USV Sprint Speed (v_sprint)",
                value=28.0,  # [ASM-013]
                min_val=12.0,
                max_val=50.0,
                step=1.0,
                unit="kt",
                assumption_id="ASM-013",
                description="Maximum transit/intercept speed from behind-picket standby station.",
            ),
            "v_track_knots": ParamRange(
                key="v_track_knots",
                label="USV Tracking Speed (v_track)",
                value=14.0,  # [ASM-013]
                min_val=6.0,
                max_val=35.0,
                step=1.0,
                unit="kt",
                assumption_id="ASM-013",
                description="Maximum quiet acoustic pacing/tracking speed while holding contact.",
            ),
            "r_track_km": ParamRange(
                key="r_track_km",
                label="USV Sonar Bubble (R_track)",
                value=8.0,  # [ASM-013]
                min_val=2.0,
                max_val=25.0,
                step=0.5,
                unit="km",
                assumption_id="ASM-013",
                description="Nominal passive sonar tracking bubble radius.",
            ),
            "standby_offset_km": ParamRange(
                key="standby_offset_km",
                label="Standby Line Offset",
                value=18.0,  # [ASM-013]
                min_val=8.0,
                max_val=50.0,
                step=2.0,
                unit="km",
                assumption_id="ASM-013",
                description="Behind-picket standby patrol offset (honest launch behind passive zone).",
            ),
        },
    },
    "uuv_relay_field": {
        "id": "uuv_relay_field",
        "name": "UUV (Tapered Relay Field / Comm-Surface)",
        "short_name": "UUV (Relay Field / Comm-Surface)",
        "mode": "uuv_relay_field",
        "sensor_type": "passive",
        "speculative": False,
        "platform_group_id": "tracker_uuv_field",  # [ASM-026] Co-location hook for future bundling
        "assumption_id": "ASM-018",
        "summary": "Trajectory-aware tapered UUV field behind picket: lateral intercept, comm-surface pop-up, and even peer re-spacing across vacated gaps [ASM-021].",
        "params": {
            "v_sprint_knots": ParamRange(
                key="v_sprint_knots",
                label="UUV Local Maneuver Speed (v_uuv)",
                value=4.0,  # [ASM-018]
                min_val=1.0,
                max_val=10.0,
                step=0.5,
                unit="kt",
                assumption_id="ASM-018",
                description="Lateral intercept & re-spacing speed without slow-UUV overtaking.",
            ),
            "r_track_km": ParamRange(
                key="r_track_km",
                label="UUV Relay Bubble (R_track)",
                value=5.0,  # [ASM-014]
                min_val=1.5,
                max_val=15.0,
                step=0.5,
                unit="km",
                assumption_id="ASM-014",
                description="Nominal passive bubble driving front-tier density and minimum leg dwell.",
            ),
            "standby_offset_km": ParamRange(
                key="standby_offset_km",
                label="Field Setback Offset",
                value=4.0,  # [ASM-014]
                min_val=0.0,
                max_val=25.0,
                step=1.0,
                unit="km",
                assumption_id="ASM-014",
                description="Setback between picket axis and leading edge of tapered UUV relay field.",
            ),
        },
    },
    "crewed_surface_ssk": {
        "id": "crewed_surface_ssk",
        "name": "Crewed Surface / SSK",
        "short_name": "Crewed Surface / SSK",
        "mode": "mobile_pacer",
        "sensor_type": "passive",
        "speculative": False,
        "platform_group_id": "tracker_crewed_ssk",
        "assumption_id": "ASM-013",
        "summary": "Crewed ASW frigate or diesel-electric SSK with larger passive sonar bubble but constrained quiet tracking speed.",
        "params": {
            "v_sprint_knots": ParamRange(
                key="v_sprint_knots",
                label="Hull Sprint Speed (v_sprint)",
                value=22.0,  # [ASM-013]
                min_val=14.0,
                max_val=34.0,
                step=1.0,
                unit="kt",
                assumption_id="ASM-013",
                description="Maximum tactical intercept speed (SSK/frigate band).",
            ),
            "v_track_knots": ParamRange(
                key="v_track_knots",
                label="Quiet Tracking Speed (v_track)",
                value=12.0,  # [ASM-013]
                min_val=6.0,
                max_val=28.0,
                step=1.0,
                unit="kt",
                assumption_id="ASM-013",
                description="Maximum quiet acoustic pacing speed before self-noise degrades sonar.",
            ),
            "r_track_km": ParamRange(
                key="r_track_km",
                label="Hull/Towed Bubble (R_track)",
                value=12.0,  # [ASM-013]
                min_val=4.0,
                max_val=30.0,
                step=0.5,
                unit="km",
                assumption_id="ASM-013",
                description="Nominal passive sonar tracking bubble radius.",
            ),
            "standby_offset_km": ParamRange(
                key="standby_offset_km",
                label="Standby Line Offset",
                value=20.0,  # [ASM-013]
                min_val=8.0,
                max_val=50.0,
                step=2.0,
                unit="km",
                assumption_id="ASM-013",
                description="Behind-picket standby patrol offset.",
            ),
        },
    },
    "rocket_sensor": {
        "id": "rocket_sensor",
        "name": "Rocket-Delivered Sensor (Experimental)",
        "short_name": "Rocket-Delivered Sensor*",
        "mode": "rocket_sensor",
        "sensor_type": "passive",
        "speculative": True,  # [ASM-015]
        "platform_group_id": "tracker_rocket",
        "assumption_id": "ASM-015",
        "summary": "Speculative boost-glide rocket inserting static acoustic sensors rapidly ahead of AOU growth [ASM-015].",
        "params": {
            "v_sprint_knots": ParamRange(
                key="v_sprint_knots",
                label="Rocket Insertion Speed (v_sprint)",
                value=1200.0,  # [ASM-015]
                min_val=400.0,
                max_val=2500.0,
                step=50.0,
                unit="kt",
                assumption_id="ASM-015",
                description="Average supersonic rocket/boost-glide payload delivery speed.",
            ),
            "v_track_knots": ParamRange(
                key="v_track_knots",
                label="Water Tracking Speed (v_track)",
                value=0.0,  # [ASM-015]
                min_val=0.0,
                max_val=4.0,
                step=0.5,
                unit="kt",
                assumption_id="ASM-015",
                description="In-water mobility after splashdown (zero/static baseline).",
            ),
            "r_track_km": ParamRange(
                key="r_track_km",
                label="Splashed Sensor Bubble (R_track)",
                value=6.0,  # [ASM-015]
                min_val=2.0,
                max_val=15.0,
                step=0.5,
                unit="km",
                assumption_id="ASM-015",
                description="Nominal passive acoustic radius of rocket-delivered sensor payload.",
            ),
            "standby_offset_km": ParamRange(
                key="standby_offset_km",
                label="Standoff Launch Range",
                value=150.0,  # [ASM-015]
                min_val=30.0,
                max_val=400.0,
                step=10.0,
                unit="km",
                assumption_id="ASM-015",
                description="Standoff distance from launcher behind picket to cue datum.",
            ),
        },
    },
}

DEFAULT_TRACKER_ARCHETYPE_ID: str = "usv"

# ==============================================================================
# Phase 1c: Deterministic Effectors & Loitering Munition Field [ASM-022..026]
# ==============================================================================

EFFECTOR_ARCHETYPES: dict[str, dict[str, Any]] = {
    "torpedo": {
        "id": "torpedo",
        "name": "Torpedo (Lightweight / Heavyweight)",
        "short_name": "Torpedo",
        "mode": "delivered_effector",
        "platform_group_id": "effector_delivered_torpedo",  # [ASM-025] Decoupled from specific hull
        "assumption_id": "ASM-025",
        "summary": "Homing ASW torpedo launched from configurable delivery origin upon tracking handoff; derives engagement band from run + prosecution time.",
        "params": {
            "delivery_offset_km": ParamRange(
                key="delivery_offset_km",
                label="Delivery Origin Offset",
                value=12.0,  # [ASM-025]
                min_val=0.0,
                max_val=80.0,
                step=2.0,
                unit="km",
                assumption_id="ASM-025",
                description="Behind-picket launch origin offset (decoupled from specific hull).",
            ),
            "r_launch_km": ParamRange(
                key="r_launch_km",
                label="Launch Standoff (R_launch)",
                value=8.0,  # [ASM-025]
                min_val=1.0,
                max_val=40.0,
                step=1.0,
                unit="km",
                assumption_id="ASM-025",
                description="Delivery release standoff envelope prior to water entry.",
            ),
            "r_reach_km": ParamRange(
                key="r_reach_km",
                label="Post-Release Reach (R_reach)",
                value=15.0,  # [ASM-025]
                min_val=3.0,
                max_val=50.0,
                step=1.0,
                unit="km",
                assumption_id="ASM-025",
                description="In-water torpedo homing & run reach after release.",
            ),
            "v_weapon_knots": ParamRange(
                key="v_weapon_knots",
                label="Torpedo Speed (v_weapon)",
                value=45.0,  # [ASM-025]
                min_val=25.0,
                max_val=65.0,
                step=1.0,
                unit="kt",
                assumption_id="ASM-025",
                description="Homing torpedo speed (must exceed active v_sub [ASM-010]).",
            ),
            "t_kill_min": ParamRange(
                key="t_kill_min",
                label="Prosecution Time (t_kill)",
                value=6.0,  # [ASM-024, ASM-025]
                min_val=1.0,
                max_val=20.0,
                step=0.5,
                unit="min",
                assumption_id="ASM-025",
                description="Terminal homing/search/prosecution duration driving engagement band depth.",
            ),
            "p_eff": ParamRange(
                key="p_eff",
                label="Derated Effectiveness (P_eff)",
                value=0.65,  # [ASM-022, ASM-025]
                min_val=0.10,
                max_val=0.95,
                step=0.05,
                unit="",
                assumption_id="ASM-022",
                description="Single-shot neutralization probability (deterministic playback; stochastic-ready hook).",
            ),
        },
    },
    "depth_charge": {
        "id": "depth_charge",
        "name": "Depth Charge / ASW Munition",
        "short_name": "Depth Charge / ASW",
        "mode": "delivered_effector",
        "platform_group_id": "effector_delivered_dc",
        "assumption_id": "ASM-025",
        "summary": "Short-range ballistic/dropped ASW munition requiring close delivery origin and tight AOU localization; lower derated P_eff.",
        "params": {
            "delivery_offset_km": ParamRange(
                key="delivery_offset_km",
                label="Delivery Origin Offset",
                value=8.0,  # [ASM-025]
                min_val=0.0,
                max_val=40.0,
                step=1.0,
                unit="km",
                assumption_id="ASM-025",
                description="Close-in behind-picket delivery origin offset.",
            ),
            "r_launch_km": ParamRange(
                key="r_launch_km",
                label="Launch Standoff (R_launch)",
                value=4.0,  # [ASM-025]
                min_val=0.5,
                max_val=15.0,
                step=0.5,
                unit="km",
                assumption_id="ASM-025",
                description="Close-in standoff release/throw envelope.",
            ),
            "r_reach_km": ParamRange(
                key="r_reach_km",
                label="Lethal / Splash Basket (R_reach)",
                value=2.0,  # [ASM-025]
                min_val=0.5,
                max_val=8.0,
                step=0.5,
                unit="km",
                assumption_id="ASM-025",
                description="Effective sink/blast pattern basket (sensitive to AOU size).",
            ),
            "v_weapon_knots": ParamRange(
                key="v_weapon_knots",
                label="Delivery Speed (v_weapon)",
                value=120.0,  # [ASM-025]
                min_val=40.0,
                max_val=300.0,
                step=10.0,
                unit="kt",
                assumption_id="ASM-025",
                description="Ballistic throw / overhead drop delivery speed.",
            ),
            "t_kill_min": ParamRange(
                key="t_kill_min",
                label="Prosecution Time (t_kill)",
                value=3.0,  # [ASM-024, ASM-025]
                min_val=1.0,
                max_val=12.0,
                step=0.5,
                unit="min",
                assumption_id="ASM-025",
                description="Pattern drop, sink, and damage-assessment duration.",
            ),
            "p_eff": ParamRange(
                key="p_eff",
                label="Derated Effectiveness (P_eff)",
                value=0.35,  # [ASM-022, ASM-025]
                min_val=0.10,
                max_val=0.85,
                step=0.05,
                unit="",
                assumption_id="ASM-022",
                description="Single-salvo neutralization probability prior to AOU basket derating.",
            ),
        },
    },
    "standoff_weapon": {
        "id": "standoff_weapon",
        "name": "Stand-Off / Weapon-Intercept (ASROC-Class)",
        "short_name": "Stand-Off / Intercept",
        "mode": "delivered_effector",
        "platform_group_id": "effector_delivered_standoff",
        "assumption_id": "ASM-025",
        "summary": "Long-standoff rocket-boosted ASW payload delivering a terminal homing munition rapidly from deep behind the picket.",
        "params": {
            "delivery_offset_km": ParamRange(
                key="delivery_offset_km",
                label="Delivery Origin Offset",
                value=38.0,  # [ASM-025]
                min_val=5.0,
                max_val=150.0,
                step=5.0,
                unit="km",
                assumption_id="ASM-025",
                description="Deep behind-picket standoff launch origin offset.",
            ),
            "r_launch_km": ParamRange(
                key="r_launch_km",
                label="Standoff Boost Range (R_launch)",
                value=45.0,  # [ASM-025]
                min_val=10.0,
                max_val=180.0,
                step=5.0,
                unit="km",
                assumption_id="ASM-025",
                description="Stand-off rocket boost delivery range.",
            ),
            "r_reach_km": ParamRange(
                key="r_reach_km",
                label="Terminal Homing Reach (R_reach)",
                value=12.0,  # [ASM-025]
                min_val=3.0,
                max_val=35.0,
                step=1.0,
                unit="km",
                assumption_id="ASM-025",
                description="Post-splash terminal homing payload reach.",
            ),
            "v_weapon_knots": ParamRange(
                key="v_weapon_knots",
                label="Boost Delivery Speed (v_weapon)",
                value=450.0,  # [ASM-025]
                min_val=180.0,
                max_val=1200.0,
                step=25.0,
                unit="kt",
                assumption_id="ASM-025",
                description="Average rocket boost-to-splash delivery velocity.",
            ),
            "t_kill_min": ParamRange(
                key="t_kill_min",
                label="Terminal Prosecution (t_kill)",
                value=5.0,  # [ASM-024, ASM-025]
                min_val=1.0,
                max_val=15.0,
                step=0.5,
                unit="min",
                assumption_id="ASM-025",
                description="Terminal search & engagement duration after payload water entry.",
            ),
            "p_eff": ParamRange(
                key="p_eff",
                label="Derated Effectiveness (P_eff)",
                value=0.55,  # [ASM-022, ASM-025]
                min_val=0.10,
                max_val=0.95,
                step=0.05,
                unit="",
                assumption_id="ASM-022",
                description="Single-shot neutralization probability.",
            ),
        },
    },
    "loitering_munition": {
        "id": "loitering_munition",
        "name": "Loitering Underwater Munitions Field",
        "short_name": "Loitering Munition Field",
        "mode": "loitering_field",
        "platform_group_id": "effector_loiter_field",  # [ASM-026] Co-location hook with tracker_uuv_field
        "assumption_id": "ASM-026",
        "summary": "Dynamic tapered underwater loitering field (no static mines): trajectory-aware lateral convergence, single-use EXPENDED state, and even peer re-spacing [ASM-021, ASM-026].",
        "params": {
            "delivery_offset_km": ParamRange(
                key="delivery_offset_km",
                label="Field Setback Behind Picket",
                value=8.0,  # [ASM-026]
                min_val=0.0,
                max_val=35.0,
                step=1.0,
                unit="km",
                assumption_id="ASM-026",
                description="Distance behind picket axis where the loitering munition field begins.",
            ),
            "r_loiter_km": ParamRange(
                key="r_loiter_km",
                label="Activation Radius (R_loiter)",
                value=3.5,  # [ASM-026]
                min_val=1.0,
                max_val=12.0,
                step=0.5,
                unit="km",
                assumption_id="ASM-026",
                description="Autonomous local activation & engagement radius per loitering unit.",
            ),
            "v_loiter_knots": ParamRange(
                key="v_loiter_knots",
                label="Convergence Speed (v_loiter)",
                value=6.0,  # [ASM-026]
                min_val=2.0,
                max_val=15.0,
                step=0.5,
                unit="kt",
                assumption_id="ASM-026",
                description="Local lateral convergence & peer re-spacing speed (no long-range overtake).",
            ),
            "t_kill_min": ParamRange(
                key="t_kill_min",
                label="Terminal Engagement (t_kill)",
                value=4.0,  # [ASM-024, ASM-026]
                min_val=1.0,
                max_val=15.0,
                step=0.5,
                unit="min",
                assumption_id="ASM-026",
                description="Terminal sprint & neutralization duration inside activation envelope.",
            ),
            "p_eff": ParamRange(
                key="p_eff",
                label="Derated Effectiveness (P_eff)",
                value=0.50,  # [ASM-022, ASM-026]
                min_val=0.15,
                max_val=0.90,
                step=0.05,
                unit="",
                assumption_id="ASM-022",
                description="Single-unit neutralization probability upon deterministic trigger.",
            ),
        },
    },
}

DEFAULT_EFFECTOR_ARCHETYPE_ID: str = "torpedo"


def get_parameter_schema() -> dict[str, Any]:
    """Return structured parameter metadata and baseline constants for frontend sync."""
    sliders = [
        DEFAULT_CORRIDOR_WIDTH_KM,
        DEFAULT_TRANSIT_DEPTH_KM,
        DEFAULT_PICKET_SPACING_KM,
        DEFAULT_ARRAY_LENGTH_M,
        DEFAULT_ETA,
        DEFAULT_V_QUIET_KNOTS,
        DEFAULT_V_SPRINT_SUB_KNOTS,
        DEFAULT_K_ACOUSTIC_SPRINT,
        DEFAULT_R0_AOU_KM,
        DEFAULT_T_CUE_MIN,
        DEFAULT_T_RECOVER_MIN,
    ]
    physics_constants = [
        DEFAULT_R_BASE_KM,
        DEFAULT_L_BASE_M,
        DEFAULT_ALPHA,
    ]

    def _serialize_archetypes(source: dict[str, dict[str, Any]]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for aid, arch in source.items():
            out[aid] = {
                **{k: v for k, v in arch.items() if k != "params"},
                "params": {pk: pv.to_dict() for pk, pv in arch["params"].items()},
            }
        return out

    return {
        "threat": YASEN_M_BASELINE,
        "sliders": {p.key: p.to_dict() for p in sliders},
        "physics_constants": {p.key: p.to_dict() for p in physics_constants},
        "default_archetype": DEFAULT_TRACKER_ARCHETYPE_ID,
        "archetypes": _serialize_archetypes(TRACKER_ARCHETYPES),
        "default_effector": DEFAULT_EFFECTOR_ARCHETYPE_ID,
        "effectors": _serialize_archetypes(EFFECTOR_ARCHETYPES),
        "constraints": {
            "min_spacing_to_reff_ratio": MIN_SPACING_TO_REFF_RATIO,
            "gap_spacing_to_reff_ratio": GAP_SPACING_TO_REFF_RATIO,
            "cookie_cutter_pd_inside": COOKIE_CUTTER_PD_INSIDE,
            "cookie_cutter_pd_outside": COOKIE_CUTTER_PD_OUTSIDE,
            "knots_to_kmh": KNOTS_TO_KMH,
            "c2_cue_latency_s": C2_CUE_LATENCY_S,
            "helo_dip_cycle_s": HELO_DIP_CYCLE_S,
            "helo_pair_size": HELO_PAIR_SIZE,
            "uuv_comm_surface_s": UUV_COMM_SURFACE_S,
            "uuv_min_leg_dwell_s": UUV_MIN_LEG_DWELL_S,
            "active_sonar_sprint_factor": ACTIVE_SONAR_SPRINT_FACTOR,
        },
    }
