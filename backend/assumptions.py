"""Centralized open-source baselines, derating bounds, and model constants.

Every hardcoded constant or heuristic is explicitly tagged with its matching
ID from ASSUMPTIONS.md (ASM-xxx / SIMP-xxx) for end-to-end traceability.
Core sizing principle: Maximize deployment spacing / range while effective [ASM-028].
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
    "source_note": (
        "Open-source naval estimates (USNI, CRS, Jane's). Continuous cavitation noise "
        "scaling above 13 kt on passive picket; straight-line evasive sprint on weapon entry [ASM-009]."
    ),
}

# [ASM-009] Continuous submarine cavitation acoustic curve constants (front passive picket)
CAVITATION_ONSET_KNOTS: float = 13.0  # [ASM-009] Quiet floor below ~13 kt
CAVITATION_EXPONENT: float = 0.85  # [ASM-009] Smooth broadband noise-to-range exponent
CAVITATION_MAX_MULT: float = 2.20  # [ASM-009] Ocean horizon cap


def compute_sub_acoustic_multiplier(v_sub_knots: float) -> float:
    """Continuous passive acoustic range multiplier as a function of submarine speed [ASM-009].

    Formula: k(v) = 1.0 for v <= v_cav; min(k_max, (v / v_cav)^beta) for v > v_cav.
    """
    if v_sub_knots <= CAVITATION_ONSET_KNOTS:
        return 1.0
    raw = (v_sub_knots / CAVITATION_ONSET_KNOTS) ** CAVITATION_EXPONENT
    return min(CAVITATION_MAX_MULT, max(1.0, raw))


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
    tooltip="Baseline detection distance of a standard 200-meter passive hydrophone array in ideal conditions before confidence derating is applied.",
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
    tooltip="Standard 200-meter reference array length used to scale passive listening range as array size grows or shrinks.",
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
    tooltip="Controls how strongly doubling the hydrophone cable length increases passive listening range.",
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
    tooltip="Real-world ocean safety margin on passive listening range. Lower values shrink the reliable detection circle to account for shipping noise, thermoclines, and bad ocean acoustics; 1.00 assumes textbook conditions.",
)

# [ASM-006, ASM-017] Canonical 2-sensor picket spacing & constraint ratios
MIN_SPACING_TO_REFF_RATIO: float = 0.5  # [ASM-006]
GAP_SPACING_TO_REFF_RATIO: float = 2.0  # [ASM-006]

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
    tooltip="Distance between neighboring passive tripwire sensors along the barrier line. Wider spacing needs fewer picket sensors across the corridor, but shrinks the overlap time—or opens an undetected gap if pushed past twice the listening range.",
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
    tooltip="Physical length of each passive listening cable on the picket line. Longer arrays gather more acoustic energy and hear the submarine from farther away, widening each picket circle.",
)

# [SIMP-001, ASM-009] Submarine quiet & sprint/evade speeds
DEFAULT_V_QUIET_KNOTS = ParamRange(
    key="v_quiet_knots",
    label="Quiet Transit Speed (v_quiet)",
    value=9.0,  # [SIMP-001]
    min_val=4.0,
    max_val=20.0,
    step=0.5,
    unit="kt",
    assumption_id="SIMP-001",
    description="Quiet tactical transit speed baseline (cavitation curve scales smoothly > 13 kt [ASM-009]).",
    tooltip="How fast the submarine cruises while sneaking through the corridor before a weapon engages it. Pushing above 13 knots causes propeller cavitation noise, making passive sensors hear it from much farther out.",
)

DEFAULT_V_SPRINT_SUB_KNOTS = ParamRange(
    key="v_sprint_sub_knots",
    label="Sprint / Evade Speed (v_evade)",
    value=25.0,  # [ASM-009] Used for Sprint mode AND straight-line evasive sprint on weapon entry
    min_val=18.0,
    max_val=31.0,
    step=0.5,
    unit="kt",
    assumption_id="ASM-009",
    description="Yasen-M sprint/dash and straight-line evasive sprint speed upon weapon water entry.",
    tooltip="Top speed the submarine uses either when dashing through in Sprint mode, or when bolting straight ahead to evade as soon as a weapon enters the water or activates.",
)

# [ASM-030] Post-exit submarine heading & uncertainty cone
DEFAULT_HEADING_UNCERTAINTY_DEG = ParamRange(
    key="heading_uncertainty_deg",
    label="Heading Uncertainty (±Δψ)",
    value=15.0,  # [ASM-030]
    min_val=0.0,
    max_val=30.0,
    step=1.0,
    unit="°",
    assumption_id="ASM-030",
    description="Max post-exit turn envelope bounding un-cued tapering, two-unit pincer dispatch, and random heading rolls.",
    tooltip="Widest left-or-right angle the submarine might turn after leaving the passive picket sensors. Wider angles spread out where the sub could go—requiring two tracking units (one from each side) to bracket the exit cone.",
)

DEFAULT_SUB_EXIT_HEADING_DEG = ParamRange(
    key="sub_exit_heading_deg",
    label="Post-Exit Heading (ψ)",
    value=0.0,  # [ASM-030] 0° = straight South; randomize within [-Δψ, +Δψ]
    min_val=-30.0,
    max_val=30.0,
    step=1.0,
    unit="°",
    assumption_id="ASM-030",
    description="Deterministic heading taken by submarine after exiting P-01/P-02 (use Randomize to sample).",
    tooltip="The specific direction the submarine turns once it clears the picket line (negative = West/left, 0° = straight South, positive = East/right). Click Randomize to test a surprise turn within the uncertainty cone.",
)

# Shared Setup tab parameters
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
    tooltip="Total left-to-right width of the ocean choke point being defended. While the map zooms in on the breached gap, the model scales total required pickets, trackers, and loitering munitions across this full width.",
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
    description="North-south water box depth for visualizing transit, tracking, interrogation, and engagement.",
    tooltip="North-to-south depth of the defended ocean box on the map. Increasing depth gives deeper room behind the picket line for tracking, interrogation, and head-on weapon interception.",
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
    description="Bounded AOU radius while inside P-01/P-02; expands linearly only after exit t_exp.",
    tooltip="Initial cross-fix position error when the passive picket sensors detect the submarine. Larger values mean trackers start with a fuzzier target location and have less time after barrier exit before the search area grows larger than their sonar bubble.",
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
    tooltip="Minutes it takes after the picket first hears the submarine to classify the sound and transmit launch orders to the waiting tracking units.",
)

DEFAULT_T_ACQUIRE_MIN = ParamRange(
    key="t_acquire_min",
    label="Time to Acquire (t_acquire)",
    value=2.0,  # [ASM-031]
    min_val=0.5,
    max_val=10.0,
    step=0.5,
    unit="min",
    assumption_id="ASM-031",
    description="Sonar contact dwell required after search bubble overlaps the threat to establish solid track.",
    tooltip="Once a tracking unit's sonar search bubble touches the submarine, this is how many minutes the target must stay inside that sonar range to build a firm track lock.",
)

DEFAULT_T_INTERROGATE_MIN = ParamRange(
    key="t_interrogate_min",
    label="Interrogation Buffer (t_interrogate)",
    value=10.0,  # [ASM-033]
    min_val=0.0,
    max_val=30.0,
    step=0.5,
    unit="min",
    assumption_id="ASM-033",
    description="Command-and-control interrogation & engagement authorization buffer between track lock and weapon dispatch.",
    tooltip="Command-and-control decision buffer after a tracker locks onto the contact. Accounts for the time human commanders or C2 take to verify identity and authorize firing before any weapon is dispatched.",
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
    tooltip="Time required for neighboring underwater units or loitering munitions to slide over and evenly close the gap after one unit engages or surfaces—or for a weapon launcher to reload.",
)

# Physical timing constants
C2_CUE_LATENCY_S: float = 120.0  # [ASM-012]
FIRE_CONTROL_LOCK_S: float = 60.0  # Legacy constant superseded by configurable t_interrogate_min [ASM-033]
HANDOFF_TARGET_MARGIN_S: float = 120.0  # [ASM-012, ASM-028] Target buffer inside max handoff window
HELO_DIP_CYCLE_S: float = 360.0  # [ASM-013]
HELO_PAIR_SIZE: int = 2  # [ASM-013]
UUV_MIN_LEG_DWELL_S: float = 240.0  # [ASM-010, ASM-014]
STATIC_SENSOR_MIN_DWELL_S: float = 120.0  # [ASM-010]
OVERLAP_SPACING_FACTOR: float = 1.5  # [ASM-013, ASM-014, ASM-018]

# ==============================================================================
# Agnostic Tracking Sensor Capabilities [ASM-013..018, ASM-028..034]
# Platform-agnostic classes (crewed/uncrewed/autonomous distinction deferred)
# ==============================================================================

TRACKER_ID_ALIASES: dict[str, str] = {
    "aircraft_sonobuoy": "fixed_wing",
    "helicopter_dipping": "rotary_wing",
    "usv": "surface",
    "uuv_relay_field": "sub_surface_slow",
    "crewed_surface_ssk": "crewed_surface",
    "rocket_sensor": "rocket",
}


def resolve_tracker_archetype_id(raw_id: str) -> str:
    """Normalize legacy or agnostic tracker archetype IDs."""
    return TRACKER_ID_ALIASES.get(raw_id, raw_id)


TRACKER_ARCHETYPES: dict[str, dict[str, Any]] = {
    "fixed_wing": {
        "id": "fixed_wing",
        "name": "Fixed Wing (Deployed Sonobuoys)",
        "short_name": "Fixed Wing",
        "mode": "air_sonobuoy",
        "sensor_type": "best-mode (active/passive)",
        "speculative": False,
        "platform_group_id": "tracker_fixed_wing",
        "assumption_id": "ASM-034",
        "stage2_note": "Fixed-wing ladder-track sonobuoy seeding range overhead deferred to Stage 2+ [ASM-020].",
        "summary": "Platform-agnostic fixed-wing aircraft (crewed or uncrewed) dashing ahead of the threat to drop a leading line of active/passive sonobuoys [ASM-028, ASM-034].",
        "params": {
            "v_sprint_knots": ParamRange(
                key="v_sprint_knots",
                label="Transit Speed (v_sprint)",
                value=320.0,
                min_val=150.0,
                max_val=500.0,
                step=10.0,
                unit="kt",
                assumption_id="ASM-013",
                description="Fixed-wing dash speed from loiter/standby area.",
                tooltip="How fast the fixed-wing aircraft flies from its loiter orbit to drop sonobuoys in front of the submarine. Faster speed lets one aircraft cover more picket sensors.",
            ),
            "r_track_km": ParamRange(
                key="r_track_km",
                label="Sonar Search Bubble (R_track)",
                value=5.0,
                min_val=1.5,
                max_val=15.0,
                step=0.5,
                unit="km",
                assumption_id="ASM-013",
                description="Baseline active/passive acoustic radius per deployed sonobuoy.",
                tooltip="Detection radius of each dropped sonobuoy in the water. Once this circle overlaps the submarine, the time-to-acquire countdown starts.",
            ),
            "standby_offset_km": ParamRange(
                key="standby_offset_km",
                label="Loiter Standoff Depth",
                value=85.0,
                min_val=20.0,
                max_val=350.0,
                step=5.0,
                unit="km",
                assumption_id="ASM-032",
                description="Down-track loiter orbit distance behind picket prior to cue dispatch.",
                tooltip="How far South behind the picket line the aircraft loiters while waiting for an alert. Positioned ahead of the submarine so it flies forward to intercept head-on.",
            ),
        },
    },
    "rotary_wing": {
        "id": "rotary_wing",
        "name": "Rotary Wing (Dipping Sonar)",
        "short_name": "Rotary Wing",
        "mode": "helo_dipping",
        "sensor_type": "active dipping",
        "speculative": False,
        "platform_group_id": "tracker_rotary_wing",
        "assumption_id": "ASM-034",
        "summary": "Platform-agnostic rotary-wing pair (crewed or uncrewed) flying ahead of the threat to lower dipping sonar in front of its bow, alternating leapfrog dips [ASM-013, ASM-034].",
        "params": {
            "v_sprint_knots": ParamRange(
                key="v_sprint_knots",
                label="Dash Speed (v_sprint)",
                value=135.0,
                min_val=80.0,
                max_val=220.0,
                step=5.0,
                unit="kt",
                assumption_id="ASM-013",
                description="Rotary-wing transit and leapfrog reposition speed.",
                tooltip="Flight speed used by the rotary-wing pair to dash from their loiter station to a dip point ahead of the submarine, and to leapfrog past each other.",
            ),
            "r_track_km": ParamRange(
                key="r_track_km",
                label="Dipping Sonar Bubble (R_track)",
                value=6.0,
                min_val=2.0,
                max_val=18.0,
                step=0.5,
                unit="km",
                assumption_id="ASM-013",
                description="Active dipping sonar detection radius.",
                tooltip="Range of the lowered dipping sonar in the water. Shown before contact; once the submarine touches this ring, the acquisition timer begins.",
            ),
            "standby_offset_km": ParamRange(
                key="standby_offset_km",
                label="Loiter Area Depth",
                value=32.0,
                min_val=12.0,
                max_val=90.0,
                step=2.0,
                unit="km",
                assumption_id="ASM-032",
                description="Down-track loiter area offset behind the picket line.",
                tooltip="How far behind the picket line the rotary-wing loiter station sits (in front of the oncoming submarine so units angle forward, never chasing).",
            ),
        },
    },
    "surface": {
        "id": "surface",
        "name": "Surface (Agile Sonar Vessel)",
        "short_name": "Surface",
        "mode": "mobile_pacer",
        "sensor_type": "best-mode (active/passive)",
        "speculative": False,
        "platform_group_id": "tracker_surface",
        "assumption_id": "ASM-034",
        "summary": "Platform-agnostic surface vessel (crewed or uncrewed) loitering down-track to cover multiple pickets and angling in front of the threat [ASM-028, ASM-032, ASM-034].",
        "params": {
            "v_sprint_knots": ParamRange(
                key="v_sprint_knots",
                label="Transit Speed (v_sprint)",
                value=28.0,
                min_val=12.0,
                max_val=50.0,
                step=1.0,
                unit="kt",
                assumption_id="ASM-013",
                description="Maximum transit speed from loiter area to lead intercept point.",
                tooltip="Top speed the surface unit uses to sprint from its loiter area into position in front of the approaching submarine.",
            ),
            "v_track_knots": ParamRange(
                key="v_track_knots",
                label="Max Tracking Speed (v_track)",
                value=14.0,
                min_val=6.0,
                max_val=35.0,
                step=1.0,
                unit="kt",
                assumption_id="ASM-013",
                description="Maximum speed while maintaining clean sonar track.",
                tooltip="Fastest speed the surface vessel can travel without its own hull and water flow noise blinding its sonar while holding contact.",
            ),
            "r_track_km": ParamRange(
                key="r_track_km",
                label="Sonar Search Bubble (R_track)",
                value=8.0,
                min_val=2.0,
                max_val=25.0,
                step=0.5,
                unit="km",
                assumption_id="ASM-029",
                description="Best-mode active/passive sonar search radius.",
                tooltip="Radius of the sonar search bubble projected around the surface unit. Visible continuously; acquisition starts the moment this circle overlaps the submarine.",
            ),
            "standby_offset_km": ParamRange(
                key="standby_offset_km",
                label="Loiter Area Depth",
                value=26.0,
                min_val=10.0,
                max_val=70.0,
                step=2.0,
                unit="km",
                assumption_id="ASM-032",
                description="Down-track loiter area offset behind picket.",
                tooltip="How far behind the picket line the surface loiter areas sit. Placed ahead of the intercept zone so responding units close head-on rather than chasing.",
            ),
        },
    },
    "crewed_surface": {
        "id": "crewed_surface",
        "name": "Crewed Surface (Large Towed / Hull Sonar)",
        "short_name": "Crewed Surface",
        "mode": "mobile_pacer",
        "sensor_type": "best-mode (active/passive)",
        "speculative": False,
        "platform_group_id": "tracker_crewed_surface",
        "assumption_id": "ASM-034",
        "summary": "Crewed surface combatant with high-power hull and towed sonar projecting a wide search bubble in front of the threat [ASM-013, ASM-034].",
        "params": {
            "v_sprint_knots": ParamRange(
                key="v_sprint_knots",
                label="Hull Transit Speed (v_sprint)",
                value=24.0,
                min_val=14.0,
                max_val=34.0,
                step=1.0,
                unit="kt",
                assumption_id="ASM-013",
                description="Maximum ship intercept transit speed.",
                tooltip="Top speed of the crewed surface ship when moving from its patrol station to cut off and lead the submarine.",
            ),
            "v_track_knots": ParamRange(
                key="v_track_knots",
                label="Max Tracking Speed (v_track)",
                value=14.0,
                min_val=6.0,
                max_val=28.0,
                step=1.0,
                unit="kt",
                assumption_id="ASM-013",
                description="Maximum effective sonar pacing speed.",
                tooltip="Fastest speed the ship can steam while towing its sonar array without flow noise degrading the track.",
            ),
            "r_track_km": ParamRange(
                key="r_track_km",
                label="Hull / Towed Bubble (R_track)",
                value=12.0,
                min_val=4.0,
                max_val=30.0,
                step=0.5,
                unit="km",
                assumption_id="ASM-013",
                description="Best-mode active/passive tracking bubble radius.",
                tooltip="Large active/passive sonar search radius around the ship. Wider range means fewer ships are needed and a single ship can often cover angled exits.",
            ),
            "standby_offset_km": ParamRange(
                key="standby_offset_km",
                label="Loiter Area Depth",
                value=28.0,
                min_val=10.0,
                max_val=70.0,
                step=2.0,
                unit="km",
                assumption_id="ASM-032",
                description="Down-track patrol offset behind picket.",
                tooltip="How far behind the picket line the ship patrols while waiting for a cue, positioned down-track so it intercepts from in front.",
            ),
        },
    },
    "sub_surface_slow": {
        "id": "sub_surface_slow",
        "name": "Sub-Surface — Slow (Pre-Positioned Relay Field)",
        "short_name": "Sub-Surface (Slow)",
        "mode": "uuv_relay_field",
        "sensor_type": "best-mode (active/passive)",
        "speculative": False,
        "platform_group_id": "tracker_sub_surface_slow",
        "assumption_id": "ASM-030",
        "summary": "Slow sub-surface vehicles (crewed or uncrewed) pre-staged in a tapered multi-tier field ahead of the threat with underwater acoustic comms (R_comms) [ASM-018, ASM-030, ASM-034].",
        "params": {
            "v_sprint_knots": ParamRange(
                key="v_sprint_knots",
                label="Underwater Speed (v_sub_surf)",
                value=4.0,
                min_val=1.0,
                max_val=10.0,
                step=0.5,
                unit="kt",
                assumption_id="ASM-018",
                description="Slow underwater lateral intercept & peer re-spacing speed.",
                tooltip="Underwater cruising speed used to glide sideways ahead of the approaching submarine and re-space across gaps. Slow arrival requires pre-staging in tiers.",
            ),
            "r_track_km": ParamRange(
                key="r_track_km",
                label="Sonar Search Bubble (R_track)",
                value=5.0,
                min_val=1.5,
                max_val=15.0,
                step=0.5,
                unit="km",
                assumption_id="ASM-014",
                description="Best-mode active/passive sonar search bubble radius.",
                tooltip="Sonar detection ring around each sub-surface unit, shown continuously prior to contact. Overlap starts the time-to-acquire sequence.",
            ),
            "r_comms_km": ParamRange(
                key="r_comms_km",
                label="Acoustic Comms Range (R_comms)",
                value=15.0,  # [ASM-030]
                min_val=2.0,
                max_val=50.0,
                step=1.0,
                unit="km",
                assumption_id="ASM-030",
                description="Underwater acoustic relay range linking tiers; surfacing required when exceeded.",
                tooltip="Maximum distance underwater acoustic modems can pass tracking updates from row to row. If rows are farther apart than this, units must surface to report and rear rows require more vehicles.",
            ),
            "standby_offset_km": ParamRange(
                key="standby_offset_km",
                label="Field Setback Depth",
                value=6.0,
                min_val=0.0,
                max_val=30.0,
                step=1.0,
                unit="km",
                assumption_id="ASM-014",
                description="Setback between picket axis and leading edge of sub-surface field.",
                tooltip="Distance behind the picket line where the first row of slow sub-surface vehicles begins waiting in front of the threat.",
            ),
        },
    },
    "sub_surface_fast": {
        "id": "sub_surface_fast",
        "name": "Sub-Surface — Fast (Mobile Underwater Intercept)",
        "short_name": "Sub-Surface (Fast)",
        "mode": "mobile_pacer",
        "sensor_type": "best-mode (active/passive)",
        "speculative": False,
        "platform_group_id": "tracker_sub_surface_fast",
        "assumption_id": "ASM-034",
        "summary": "Fast sub-surface platform (e.g., high-speed underwater vehicle or submarine, crewed or uncrewed) sprinting from a loiter station to arrive in front of the threat [ASM-032, ASM-034].",
        "params": {
            "v_sprint_knots": ParamRange(
                key="v_sprint_knots",
                label="Arrival Sprint Speed (v_sprint)",
                value=18.0,
                min_val=10.0,
                max_val=30.0,
                step=1.0,
                unit="kt",
                assumption_id="ASM-034",
                description="Fast underwater transit speed affecting arrival on station ahead of threat.",
                tooltip="Underwater dash speed to reach the intercept point in front of the threat on time. Faster arrival lets each sub-surface unit cover more picket sensors without pre-staging a dense grid.",
            ),
            "v_track_knots": ParamRange(
                key="v_track_knots",
                label="Max Tracking Speed (v_track)",
                value=12.0,
                min_val=5.0,
                max_val=24.0,
                step=1.0,
                unit="kt",
                assumption_id="ASM-034",
                description="Quiet underwater sonar pacing speed while holding contact.",
                tooltip="Maximum speed the underwater platform can maintain while keeping its sonar quiet enough to hold a continuous track.",
            ),
            "r_track_km": ParamRange(
                key="r_track_km",
                label="Sonar Search Bubble (R_track)",
                value=8.0,
                min_val=2.0,
                max_val=25.0,
                step=0.5,
                unit="km",
                assumption_id="ASM-034",
                description="Submerged acoustic search bubble radius.",
                tooltip="Submerged sonar detection radius (often benefiting from favorable depth below surface thermoclines). Overlap starts the acquisition timer.",
            ),
            "standby_offset_km": ParamRange(
                key="standby_offset_km",
                label="Loiter Area Depth",
                value=22.0,
                min_val=8.0,
                max_val=60.0,
                step=2.0,
                unit="km",
                assumption_id="ASM-032",
                description="Down-track underwater loiter station offset behind picket.",
                tooltip="How far behind the picket line the fast sub-surface unit loiters so it can angle forward into the submarine's path without chasing.",
            ),
        },
    },
    "rocket": {
        "id": "rocket",
        "name": "Rocket (Boost-Glide Sensor Delivery)",
        "short_name": "Rocket*",
        "mode": "rocket_sensor",
        "sensor_type": "best-mode (active/passive)",
        "speculative": True,
        "platform_group_id": "tracker_rocket",
        "assumption_id": "ASM-015",
        "summary": "Experimental boost-glide rocket inserting static acoustic sensors ahead of the threat's path before AOU expands [ASM-015, ASM-034].",
        "params": {
            "v_sprint_knots": ParamRange(
                key="v_sprint_knots",
                label="Rocket Insertion Speed (v_sprint)",
                value=1200.0,
                min_val=400.0,
                max_val=2500.0,
                step=50.0,
                unit="kt",
                assumption_id="ASM-015",
                description="Average supersonic boost-glide payload delivery speed.",
                tooltip="Average flight speed of the rocket delivering acoustic sensors to splash down ahead of the submarine.",
            ),
            "v_track_knots": ParamRange(
                key="v_track_knots",
                label="In-Water Drift/Speed (v_track)",
                value=0.0,
                min_val=0.0,
                max_val=4.0,
                step=0.5,
                unit="kt",
                assumption_id="ASM-015",
                description="In-water mobility after splashdown (0 kt = stationary floating sensor).",
                tooltip="Horizontal speed of the sensor payload once splashed in the water (0 knots means a stationary floating acoustic buoy).",
            ),
            "r_track_km": ParamRange(
                key="r_track_km",
                label="Splashed Sensor Bubble (R_track)",
                value=6.0,
                min_val=2.0,
                max_val=15.0,
                step=0.5,
                unit="km",
                assumption_id="ASM-015",
                description="Best-mode acoustic radius of rocket-delivered sensor payload.",
                tooltip="Listening/pinging range of each rocket-delivered sensor once in the water ahead of the submarine.",
            ),
            "standby_offset_km": ParamRange(
                key="standby_offset_km",
                label="Launcher Standoff Depth",
                value=90.0,
                min_val=25.0,
                max_val=400.0,
                step=10.0,
                unit="km",
                assumption_id="ASM-015",
                description="Down-track launcher standoff distance behind picket.",
                tooltip="How far behind the picket line the rocket launcher is stationed, firing forward to splash sensors in front of the oncoming threat.",
            ),
        },
    },
}

DEFAULT_TRACKER_ARCHETYPE_ID: str = "surface"

# ==============================================================================
# Effector Delivery Mechanism Presets (6 Notched Speed Classes) [ASM-034]
# ==============================================================================

DELIVERY_PRESETS: dict[str, dict[str, Any]] = {
    "sub_surface_slow": {
        "id": "sub_surface_slow",
        "label": "Sub-Surface (Slow · 6 kt)",
        "short_label": "Sub-Surface Slow",
        "speed_knots": 6.0,
        "tooltip": "Slow underwater delivery vehicle carrying the munition to a release point ahead of the threat.",
    },
    "sub_surface_fast": {
        "id": "sub_surface_fast",
        "label": "Sub-Surface (Fast · 20 kt)",
        "short_label": "Sub-Surface Fast",
        "speed_knots": 20.0,
        "tooltip": "Fast underwater vehicle or submarine delivering the munition to launch position.",
    },
    "surface": {
        "id": "surface",
        "label": "Surface (30 kt)",
        "short_label": "Surface",
        "speed_knots": 30.0,
        "tooltip": "Surface vessel (crewed or uncrewed) sprinting at 30 knots to deliver the weapon ahead of the submarine.",
    },
    "rotary_wing": {
        "id": "rotary_wing",
        "label": "Rotary Wing (135 kt)",
        "short_label": "Rotary Wing",
        "speed_knots": 135.0,
        "tooltip": "Rotary-wing aircraft flying at 135 knots to drop the munition into the water ahead of the submarine.",
    },
    "fixed_wing": {
        "id": "fixed_wing",
        "label": "Fixed Wing (320 kt)",
        "short_label": "Fixed Wing",
        "speed_knots": 320.0,
        "tooltip": "Fixed-wing aircraft dashing at 320 knots to release the munition ahead of the submarine.",
    },
    "rocket": {
        "id": "rocket",
        "label": "Rocket (1200 kt)",
        "short_label": "Rocket",
        "speed_knots": 1200.0,
        "tooltip": "Supersonic standoff rocket boosting the munition rapidly to a water-entry splash point ahead of the submarine.",
    },
}

DEFAULT_DELIVERY_MODE: str = "surface"

EFFECTOR_ID_ALIASES: dict[str, str] = {
    "standoff_weapon": "torpedo",
}


def resolve_effector_archetype_id(raw_id: str) -> str:
    """Normalize legacy or current effector archetype IDs."""
    return EFFECTOR_ID_ALIASES.get(raw_id, raw_id)


# ==============================================================================
# Consolidated Effectors: Torpedo, Depth Charge & Loitering Munition [ASM-022..034]
# ==============================================================================

EFFECTOR_ARCHETYPES: dict[str, dict[str, Any]] = {
    "torpedo": {
        "id": "torpedo",
        "name": "Torpedo (Two-Stage Delivered Homing)",
        "short_name": "Torpedo",
        "mode": "delivered_effector",
        "homing": True,
        "default_delivery_mode": "surface",
        "platform_group_id": "effector_delivered_torpedo",
        "assumption_id": "ASM-034",
        "summary": "Delivered via selectable carrier speed (Surface 30 kt default, Air, Sub-Surface, or Rocket) to a splash point in front of the threat; once in water, swims head-on at torpedo speed (v_weapon) gaining closing-distance advantage [ASM-025, ASM-032, ASM-034].",
        "params": {
            "v_delivery_knots": ParamRange(
                key="v_delivery_knots",
                label="Delivery Speed (v_delivery)",
                value=30.0,
                min_val=4.0,
                max_val=2000.0,
                step=1.0,
                unit="kt",
                assumption_id="ASM-034",
                description="Carrier transit/flight speed prior to dropping torpedo in the water.",
                tooltip="How fast the delivery vehicle or rocket carries the torpedo to the water drop point before splashdown. Selecting a Delivery Mechanism preset above sets this automatically, or fine-tune it here.",
            ),
            "delivery_offset_km": ParamRange(
                key="delivery_offset_km",
                label="Delivery Station Depth",
                value=36.0,
                min_val=5.0,
                max_val=160.0,
                step=2.0,
                unit="km",
                assumption_id="ASM-032",
                description="Down-track behind-picket station depth (in front of oncoming threat).",
                tooltip="How far South behind the picket line the weapon carrier waits. Keeping it ahead (down-track) of the submarine lets both carrier and torpedo close head-on instead of chasing from behind.",
            ),
            "r_delivery_km": ParamRange(
                key="r_delivery_km",
                label="Carrier Delivery Reach",
                value=45.0,
                min_val=5.0,
                max_val=250.0,
                step=5.0,
                unit="km",
                assumption_id="ASM-034",
                description="Maximum distance delivery mechanism can travel from station to drop point.",
                tooltip="Farthest distance the ship, aircraft, or rocket can carry the torpedo from its waiting station to the water splashdown point.",
            ),
            "r_launch_km": ParamRange(
                key="r_launch_km",
                label="Torpedo Water Range (R_torp)",
                value=18.0,  # [ASM-025]
                min_val=2.0,
                max_val=60.0,
                step=1.0,
                unit="km",
                assumption_id="ASM-025",
                description="Maximum distance the torpedo itself can swim after entering the water.",
                tooltip="How far the torpedo can swim under its own battery/fuel once dropped in the water. Because it launches in front of an oncoming submarine, the sub closes part of the gap—extending effective launch separation!",
            ),
            "v_weapon_knots": ParamRange(
                key="v_weapon_knots",
                label="Torpedo Water Speed (v_weapon)",
                value=45.0,
                min_val=25.0,
                max_val=65.0,
                step=1.0,
                unit="kt",
                assumption_id="ASM-025",
                description="In-water homing torpedo speed after splashdown (must exceed v_evade).",
                tooltip="Speed of the torpedo swimming through the water after splashdown. Must be faster than the submarine's evasive sprint speed to maintain homing capture.",
            ),
            "r_engage_km": ParamRange(
                key="r_engage_km",
                label="Terminal Homing Circle (R_engage)",
                value=3.0,  # [ASM-025]
                min_val=0.5,
                max_val=15.0,
                step=0.5,
                unit="km",
                assumption_id="ASM-025",
                description="Effective terminal engagement/kill radius (time inside >= t_kill => valid hit).",
                tooltip="Radius of the torpedo's terminal homing seeker zone. Once the submarine enters this circle, the torpedo prosecutes it for the Required Dwell time to score neutralization.",
            ),
            "t_kill_min": ParamRange(
                key="t_kill_min",
                label="Required Dwell (t_kill)",
                value=3.0,
                min_val=0.5,
                max_val=15.0,
                step=0.5,
                unit="min",
                assumption_id="ASM-025",
                description="Time required inside R_engage for deterministic neutralization.",
                tooltip="Minutes of terminal homing pursuit inside the kill circle needed to neutralize the submarine.",
            ),
            "p_eff": ParamRange(
                key="p_eff",
                label="Derated Effectiveness (P_eff)",
                value=0.65,
                min_val=0.10,
                max_val=0.95,
                step=0.05,
                unit="",
                assumption_id="ASM-022",
                description="Single-shot neutralization probability compensating for omitted tactics.",
                tooltip="Estimated probability that a single valid torpedo engagement neutralizes the submarine after accounting for decoys and maneuvers.",
            ),
        },
    },
    "depth_charge": {
        "id": "depth_charge",
        "name": "Depth Charge (Direct Over-Target Delivery)",
        "short_name": "Depth Charge",
        "mode": "delivered_effector",
        "homing": False,
        "default_delivery_mode": "surface",
        "platform_group_id": "effector_delivered_dc",
        "assumption_id": "ASM-034",
        "summary": "Non-homing munition delivered at carrier speed (30 kt Surface default) directly ahead of the submarine; zero horizontal in-water propulsion after drop [ASM-025, ASM-034].",
        "params": {
            "v_delivery_knots": ParamRange(
                key="v_delivery_knots",
                label="Delivery Speed (v_delivery)",
                value=30.0,
                min_val=4.0,
                max_val=2000.0,
                step=1.0,
                unit="kt",
                assumption_id="ASM-034",
                description="Carrier speed delivering depth charge ahead of threat (30 kt Surface default).",
                tooltip="Speed of the surface vessel (30 kt default), aircraft, or rocket carrying the depth charge to drop it directly in front of the submarine. Once dropped in the water, a depth charge has zero horizontal speed.",
            ),
            "delivery_offset_km": ParamRange(
                key="delivery_offset_km",
                label="Delivery Station Depth",
                value=34.0,
                min_val=5.0,
                max_val=160.0,
                step=2.0,
                unit="km",
                assumption_id="ASM-032",
                description="Down-track behind-picket delivery station depth.",
                tooltip="How far South behind the picket line the delivery platform waits so it can angle in front of the oncoming submarine rather than chasing it.",
            ),
            "r_delivery_km": ParamRange(
                key="r_delivery_km",
                label="Carrier Delivery Reach",
                value=35.0,
                min_val=5.0,
                max_val=250.0,
                step=5.0,
                unit="km",
                assumption_id="ASM-034",
                description="Maximum distance carrier can travel from station to drop directly over target.",
                tooltip="Farthest distance the delivery vessel or aircraft can reach from its station to drop the depth-charge pattern directly ahead of the submarine.",
            ),
            "r_engage_km": ParamRange(
                key="r_engage_km",
                label="Blast / Sink Pattern Radius (R_engage)",
                value=0.8,  # [ASM-025]
                min_val=0.2,
                max_val=5.0,
                step=0.2,
                unit="km",
                assumption_id="ASM-025",
                description="Effective sink/blast pattern circle (time inside >= t_kill => valid hit).",
                tooltip="Radius of the stationary depth-charge blast pattern in the water. Because it cannot chase, the submarine must remain inside this circle at least as long as Required Dwell before sprinting out.",
            ),
            "t_kill_min": ParamRange(
                key="t_kill_min",
                label="Required Dwell (t_kill)",
                value=1.0,  # [ASM-025]
                min_val=0.2,
                max_val=8.0,
                step=0.2,
                unit="min",
                assumption_id="ASM-025",
                description="Pattern sink & lethal exposure time required inside R_engage.",
                tooltip="How long it takes the depth charges to sink to submarine depth and detonate. If the evading submarine sprints out of the pattern circle faster than this, it escapes!",
            ),
            "p_eff": ParamRange(
                key="p_eff",
                label="Derated Effectiveness (P_eff)",
                value=0.35,
                min_val=0.10,
                max_val=0.85,
                step=0.05,
                unit="",
                assumption_id="ASM-022",
                description="Single-salvo neutralization probability.",
                tooltip="Chance that a single depth-charge salvo neutralizes the submarine if dropped within the valid pattern window.",
            ),
        },
    },
    "loitering_munition": {
        "id": "loitering_munition",
        "name": "Loitering Munition (Waiting Underwater Torpedo)",
        "short_name": "Loitering Munition",
        "mode": "loitering_field",
        "homing": True,
        "platform_group_id": "effector_loiter_field",  # [ASM-026]
        "assumption_id": "ASM-026",
        "summary": "Pre-positioned waiting torpedo field behind the picket: maneuvers at v_loiter after interrogation to lead the threat, activates only when R_loiter overlaps the submarine, then sprints/homes to neutralize [ASM-021, ASM-026, ASM-030, ASM-034].",
        "params": {
            "delivery_offset_km": ParamRange(
                key="delivery_offset_km",
                label="Field Setback Behind Picket",
                value=14.0,
                min_val=0.0,
                max_val=45.0,
                step=1.0,
                unit="km",
                assumption_id="ASM-026",
                description="Distance behind picket axis where the loitering munition field begins.",
                tooltip="How far South behind the picket line the first row of waiting underwater munitions is stationed.",
            ),
            "r_loiter_km": ParamRange(
                key="r_loiter_km",
                label="Activation / Seeker Circle (R_loiter)",
                value=3.5,
                min_val=1.0,
                max_val=12.0,
                step=0.5,
                unit="km",
                assumption_id="ASM-026",
                description="Terminal seeker activation circle per loitering munition.",
                tooltip="Range ring around each waiting munition. Engagement ONLY triggers once this circle physically overlaps the submarine—never beforehand.",
            ),
            "v_loiter_knots": ParamRange(
                key="v_loiter_knots",
                label="Positioning Speed (v_loiter)",
                value=8.0,
                min_val=2.0,
                max_val=20.0,
                step=0.5,
                unit="kt",
                assumption_id="ASM-026",
                description="Pre-contact convergence & peer re-spacing speed.",
                tooltip="Cruising speed the waiting munition uses once cued (after the interrogation buffer) to swim into the submarine's path ahead of arrival, and for neighbors to re-space afterward.",
            ),
            "v_weapon_knots": ParamRange(
                key="v_weapon_knots",
                label="Terminal Attack Speed (v_weapon)",
                value=40.0,
                min_val=25.0,
                max_val=60.0,
                step=1.0,
                unit="kt",
                assumption_id="ASM-034",
                description="Terminal torpedo homing sprint speed once R_loiter overlaps the target.",
                tooltip="High-speed torpedo sprint activated once the submarine enters the munition's activation ring, allowing it to close onto the evading submarine.",
            ),
            "r_comms_km": ParamRange(
                key="r_comms_km",
                label="Acoustic Comms Range (R_comms)",
                value=15.0,  # [ASM-030]
                min_val=2.0,
                max_val=50.0,
                step=1.0,
                unit="km",
                assumption_id="ASM-030",
                description="Underwater acoustic relay range for cued convergence, tapering & re-spacing.",
                tooltip="Maximum underwater modem range linking rows of loitering munitions so they can receive C2 cues to move into the submarine's path ahead of arrival.",
            ),
            "t_kill_min": ParamRange(
                key="t_kill_min",
                label="Required Dwell (t_kill)",
                value=2.0,
                min_val=0.5,
                max_val=12.0,
                step=0.5,
                unit="min",
                assumption_id="ASM-026",
                description="Terminal homing duration required after R_loiter overlap.",
                tooltip="Minutes of terminal homing pursuit after the munition's range ring overlaps the submarine before neutralization occurs.",
            ),
            "p_eff": ParamRange(
                key="p_eff",
                label="Derated Effectiveness (P_eff)",
                value=0.50,
                min_val=0.15,
                max_val=0.90,
                step=0.05,
                unit="",
                assumption_id="ASM-022",
                description="Single-unit neutralization probability upon deterministic trigger.",
                tooltip="Probability that a single triggered loitering munition neutralizes the submarine.",
            ),
        },
    },
}

DEFAULT_EFFECTOR_ARCHETYPE_ID: str = "torpedo"


def get_parameter_schema() -> dict[str, Any]:
    """Return structured parameter metadata, tooltips, delivery presets, and baseline constants."""
    sliders = [
        DEFAULT_CORRIDOR_WIDTH_KM,
        DEFAULT_TRANSIT_DEPTH_KM,
        DEFAULT_PICKET_SPACING_KM,
        DEFAULT_ARRAY_LENGTH_M,
        DEFAULT_ETA,
        DEFAULT_V_QUIET_KNOTS,
        DEFAULT_V_SPRINT_SUB_KNOTS,
        DEFAULT_HEADING_UNCERTAINTY_DEG,
        DEFAULT_SUB_EXIT_HEADING_DEG,
        DEFAULT_R0_AOU_KM,
        DEFAULT_T_CUE_MIN,
        DEFAULT_T_ACQUIRE_MIN,
        DEFAULT_T_INTERROGATE_MIN,
        DEFAULT_T_RECOVER_MIN,
    ]
    physics_constants = [
        DEFAULT_R_BASE_KM,
        DEFAULT_L_BASE_M,
        DEFAULT_ALPHA,
    ]

    def _serialize(source: dict[str, dict[str, Any]]) -> dict[str, Any]:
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
        "archetypes": _serialize(TRACKER_ARCHETYPES),
        "delivery_presets": DELIVERY_PRESETS,
        "default_delivery_mode": DEFAULT_DELIVERY_MODE,
        "default_effector": DEFAULT_EFFECTOR_ARCHETYPE_ID,
        "effectors": _serialize(EFFECTOR_ARCHETYPES),
        "constraints": {
            "min_spacing_to_reff_ratio": MIN_SPACING_TO_REFF_RATIO,
            "gap_spacing_to_reff_ratio": GAP_SPACING_TO_REFF_RATIO,
            "cookie_cutter_pd_inside": COOKIE_CUTTER_PD_INSIDE,
            "cookie_cutter_pd_outside": COOKIE_CUTTER_PD_OUTSIDE,
            "knots_to_kmh": KNOTS_TO_KMH,
            "cavitation_onset_knots": CAVITATION_ONSET_KNOTS,
            "cavitation_exponent": CAVITATION_EXPONENT,
            "cavitation_max_mult": CAVITATION_MAX_MULT,
            "helo_dip_cycle_s": HELO_DIP_CYCLE_S,
            "helo_pair_size": HELO_PAIR_SIZE,
            "uuv_min_leg_dwell_s": UUV_MIN_LEG_DWELL_S,
        },
    }
