# Changelog

All notable stage updates, architectural changes, and assumption register revisions are documented in this file.

## Stage 0 - Workspace Initialization
- **Summary:** Initialized the project root with foundational governance and documentation files prior to any application code.
- **Added:**
  - `PROJECT_SEED.md`: Established core objective, architectural rules, and mandatory staged execution & documentation protocol.
  - `ASSUMPTIONS.md`: Established the assumption register table structure and baseline entry `ASM-001`.
  - `CHANGELOG.md`: Initialized stage tracking log.
- **Assumptions Added/Updated:**
  - `ASM-001` (Added): Placeholder baseline establishing reduced-order fidelity (avoiding full ASMD/UWW kinematics) with explicit derating/mitigation factors to be defined in subsequent stages.

## Stage 1a - Passive Detection Barrier & Timeline Simulation (2D Bounding Box)
- **Summary:** Implemented the first-principles Python passive barrier physics/costing engine cleanly separated from a local browser UI featuring a zoomable/pannable 2D planar water bounding box, animated Yasen-M submarine marker, interactive timeline scrubber with Exposure Window Bar, and live parametric controls.
- **Added:**
  - `backend/parameters.py`, `backend/assumptions.py`, `backend/barrier_model.py`, `backend/api.py`, `requirements.txt`.
  - `frontend/index.html`, `frontend/styles.css`, `frontend/canvas_renderer.js`, `frontend/timeline.js`, `frontend/app.js`.
  - `tests/test_barrier_model.py`, `tests/test_api.py`.
- **Assumptions Added/Updated:**
  - `ASM-001` (Updated), `SIMP-001` (Added), `ASM-002` through `ASM-007` (Added).

## Stage 1b - Runnable Behind-Picket Tracking Distribution & Handoff Simulation
- **Summary:** Extended the Python calculation engine and 2D browser simulation with a runnable behind-picket tracking response, Submarine Speed Toggle (`Quiet` vs. `Sprint/Dash`) with passive acoustic scaling, dynamic kinematic feasibility greying across 6 tracking capability archetypes (including a UUV Relay Field with post-leg comm-surface pop-up), linear AOU growth from `t = 0`, and automated behind-picket distribution with pass/fail handoff gating before `t_exp`.
- **Added / Updated:**
  - `backend/tracking_model.py`, `backend/assumptions.py`, `backend/barrier_model.py`, `backend/api.py`.
  - `frontend/stage1b_overlay.js`, `frontend/index.html`, `frontend/styles.css`, `frontend/timeline.js`, `frontend/app.js`.
  - `tests/test_tracking_model.py`, `tests/test_api.py`.
- **Assumptions Added/Updated:**
  - `ASM-002` (Updated), `ASM-008` through `ASM-016` (Added).

## Stage 1b.1 - UI Architecture, Honest Handoff, 2-Helo Leapfrog & Tapered UUV Field Refinements
- **Summary:** Refined Stage 1b UI and underlying physics based on operational review: expanded the 2D ocean canvas full-bleed with automatic fit-view, added click-to-configure hit-testing on all screen elements, reorganized the right panel into 4 tabs (`Threat`, `Capabilities`, `Outputs`, `Setup`) with per-archetype dropdown accordions, removed cost modeling (deferred to Stage 2+), simplified the picket to the canonical 2-sensor unit cell with analytically calculated behind-picket counts, enforced honest standby launch timing (no starting at `t_exp`), added transparent vehicle travel trails with disengaged desaturation, upgraded helicopters to an alternating 2-helo dipping leapfrog (max 1–2 rings active), and upgraded the UUV field to trajectory-aware front-to-back tapering.
- **Changed:**
  - `backend/barrier_model.py`: Refactored to canonical 2-sensor picket (`P-01`, `P-02`) separated by `d`, centered at `x = 0`; removed active cost calculations.
  - `backend/tracking_model.py`: Replaced manual station counts with analytically calculated behind-picket spacing (`S_lat`) and count (`N_behind`) optimized to intercept just prior to `t_exp` from honest standby positions; implemented `HELO-A` / `HELO-B` alternating dipping leapfrog tracks (only 1–2 range rings active at any time); implemented trajectory-aware tapered UUV relay field (`R_capture(r) = R_track_eff + Δy_r · (v_uuv / v_sub)`) with lateral intercept trails; removed manual `D_prosecute` and cost calculations; added MPA `ASM-020` ladder-track Stage 2 note.
  - `backend/assumptions.py` & `backend/api.py`: Updated schema and endpoints to match canonical 2-sensor picket, shared setup variables (`W`, `D`, `r_0`, `t_cue`), and per-archetype capability parameters without cost or `D_prosecute`.
  - `frontend/canvas_renderer.js` & `frontend/stage1b_overlay.js`: Full-bleed edge-to-edge ocean grid with automatic Fit View on load/resize, clickable hit-targets on every asset, width-aware offset vehicle nameplates (zero icon occlusion), transparent accumulated travel paths, and automatic desaturation for disengaged vehicles/sensors.
  - `frontend/index.html`, `frontend/styles.css`, `frontend/app.js`: Reorganized right panel into 4 tabs (`Threat`, `Capabilities`, `Outputs`, `Setup`) with expandable dropdown accordions for each tracking sensor (dynamically greyed when infeasible) and shared scenario parameters moved into `Setup`.
  - `tests/test_barrier_model.py`, `tests/test_tracking_model.py`, `tests/test_api.py`: Updated and expanded all 16 tests to cover canonical 2-sensor symmetry, zero cost fields, honest standby intercept, 2-helo max-2-ring invariant, and tapered UUV field counts.
- **Assumptions Added/Updated:**
  - `ASM-007` & `ASM-016` (Updated → `Deferred (Stage 2+)`): Costing deferred until range, endurance, and engagement sizing are established.
  - `ASM-012`, `ASM-013`, `ASM-014` (Updated): Honest standby launch, 2-helo leapfrog, and post-leg comm-surface desaturation.
  - `ASM-017` (Added): Canonical 2-sensor picket symmetry and analytically calculated behind-line counts.
  - `ASM-018` (Added): Trajectory-aware UUV field tapering using lateral intercept lead time.
  - `ASM-019` (Added): Removal of manual `D_prosecute`; true prosecution depth deferred to Stage 2+ engagement/destroy modeling.
  - `ASM-020` (Added → `Deferred (Stage 2+)`): MPA ladder-track range overhead for sonobuoy seeding reserved for Stage 2+ vehicle range characterization.

## Stage 1b.v2 & Phase 1c - Even Field Re-Spacing, Deterministic Effectors, Derived Engagement Band & Loitering Munitions
- **Summary:** Completed Stage 1b.v2 (even gap re-spacing for tapered UUV fields + recovery states) and implemented Phase 1c deterministic effectors (`Torpedo`, `Depth Charge / ASW Munition`, `Stand-Off / Weapon-Intercept`, `Loitering Underwater Munitions Field`) with dynamically derived engagement depth bands anchored at `y_handoff`, stochastic-ready `P_eff` & expected-shot hooks, single-use `EXPENDED` state, and even peer re-spacing over `t_recover`.
- **Added / Updated:**
  - `backend/effector_model.py`: Pure Python Phase 1c calculation engine computing effector feasibility, derived engagement depth bands (`y_handoff → y_neutralized`), deterministic `NEUTRALIZED` outcomes with stochastic-ready `P_eff` / `1/P_eff` / `N_90` hooks, AOU basket derating, and tapered loitering munition fields with `EXPENDED` and even peer `RECOVERING` re-spacing (`platform_group_id` co-location hook).
  - `backend/tracking_model.py` & `backend/assumptions.py`: Upgraded tapered UUV relay field peers to animated `uuv_peer` vehicles executing even gap re-spacing over `t_recover` (`S_respaced = W / max(1, N_cols - 1)`), added `EFFECTOR_ARCHETYPES` and `t_recover_min`, and kept cost/endurance/Wave-2/static-mines deferred.
  - `backend/api.py`: Extended `/api/config` and `/api/evaluate` with Phase 1c effector inputs and outputs (`stage: "1c"`).
  - `frontend/phase1c_overlay.js`: Dedicated Phase 1c canvas layer rendering the derived engagement depth band, delivery origin & `R_launch` arc, weapon vectors & `R_reach` rings, `✦ NEUTRALIZED` markers, tapered loitering munitions, `EXPENDED` X-markers, and `RE-SPACING (RECOVERING)` peer trails.
  - `frontend/stage1b_overlay.js`, `frontend/canvas_renderer.js`, `frontend/timeline.js`, `frontend/index.html`, `frontend/styles.css`, `frontend/app.js`: Added animated UUV peer re-spacing, Phase 1c effector dropdown accordions inside `Capabilities`, `t_recover` slider inside `Setup`, Phase 1c engagement & `P_eff` telemetry inside `Outputs` (zero cost), `✦ Neut.` timeline marker, and desaturated `YASEN-M · NEUTRALIZED` state.
  - `tests/test_effector_model.py` & `tests/test_api.py`: Added comprehensive tests verifying derived engagement band math, out-of-envelope failure, AOU basket derating, loitering field tapering + `EXPENDED` + even peer re-spacing, and UUV even re-spacing (22 tests passing).
- **Assumptions Added/Updated:**
  - `ASM-021` (Added): Even peer gap re-spacing (`S_respaced = W / max(1, N_cols - 1)`) over `t_recover` (default `10 min`) for UUV and loitering fields.
  - `ASM-022` (Added): Deterministic engagement playback with stochastic-ready `P_eff` / `1/P_eff` / `N_90` outcome hooks.
  - `ASM-023` (Added): Unified `NEUTRALIZED` outcome collapsing structural kill, UNDEX mission-kill, and forced abort.
  - `ASM-024` (Added): Derived engagement depth band anchored dynamically at tracking handoff `y_handoff` with depth `v_sub · (t_neutralized - t_handoff)`.
  - `ASM-025` (Added): Delivered effector presets (`Torpedo`, `Depth Charge / ASW`, `Stand-Off / Intercept`), hull-decoupled `delivery_offset_km`, launch envelope gate, and AOU basket derating.
  - `ASM-026` (Added): Loitering underwater munitions field (no static mines) with tapered density, single-use `EXPENDED`, even peer re-spacing, and `platform_group_id` co-location hook.
  - `ASM-027` (Added): Explicit Stage 2+ deferrals (Wave-2 subs, static mines, drift, endurance, Moneyball costing, platform co-location bundles, map tiles, Monte Carlo, evolutionary algorithms, autonomous sub speed switching).

## Phase 1c.1 - Tactical & Combat Systems Review Corrections (Low-Compute Continental-Scale Physics)
- **Summary:** Implemented all approved $O(1)$ tactical and combat systems corrections to keep calculations scalable to Canada-wide maritime approaches while maximizing operational realism: established "maximize deployment spacing/range while effective" as a core sizing principle (`ASM-028`), anchored AOU growth strictly post-exit (`t > t_exp`) with post-exit re-acquisition, added straight-line post-lock evasive sprint (`v_evade`), simplified effector kill logic to `R_launch + R_engage` dwell time (`t_in_zone >= t_kill`), standardized active-capable trackers under an affordable-mass force posture (`ASM-029`), added continuous submarine cavitation scaling above `13 kt`, and introduced underwater acoustic comms (`R_comms`) with randomizable post-exit submarine heading (`ψ ∈ [-Δψ, +Δψ]`, `ASM-030`).
- **Changed:**
  - `backend/assumptions.py`: Replaced binary `k_acoustic_sprint` with continuous cavitation function `compute_sub_acoustic_multiplier(v_sub_knots)` (`ASM-009`), added `heading_uncertainty_deg` (`±Δψ`), `sub_exit_heading_deg` (`ψ`), `r_comms_km` (`15 km` default, `2–50 km`) on UUV and Loitering fields, and replaced effector `r_reach_km` with scaled terminal kill circle `r_engage_km` (`Torpedo: 3.0 km`, `Stand-Off: 2.5 km`, `Depth Charge: 0.8 km`; `Loitering: R_loiter 3.5 km`) with `homing` flags (`ASM-025`).
  - `backend/barrier_model.py`: Applied continuous cavitation curve to `P-01`/`P-02`, added `v_evade_knots`, and added closed-form $O(1)$ piecewise submarine trajectory helper `sub_position_at_time` supporting post-exit heading `ψ` and straight-line evasive sprint `v_evade`.
  - `backend/tracking_model.py`: Kept AOU bounded at `r_0` while inside `P-01`/`P-02` (`0 <= t <= t_exp`) and expanding linearly only after `t_exp` (`ASM-011`); added post-exit re-acquisition window `t_max_handoff = t_exp + max(0, (R_track_eff - r_0) / v_sub)` maximizing behind-picket lateral spacing `S_lat` (`ASM-012`, `ASM-028`); solved closed-form piecewise angled intercepts (`solve_piecewise_intercept_time_s`); added `R_comms` underwater acoustic relay links vs. `tan(Δψ)` heading-uncertainty-capped tapering on UUV Relay Field (`ASM-030`).
  - `backend/effector_model.py`: Implemented straight-line post-lock evasive sprint `v_evade` (`ASM-009`), simplified `R_launch + R_engage` dwell-time hit rule (`t_in_zone >= t_kill` with clean `INSUFFICIENT_DWELL` failure, `ASM-025`), angled derived engagement bands (`x_start_km`, `x_end_km`), and `R_comms` acoustic relay links + heading-uncertainty tapering on Loitering Munition Field.
  - `backend/api.py`: Updated `/api/evaluate` (`stage: "1c.1"`) with `heading_uncertainty_deg`, `sub_exit_heading_deg`, `tracker_r_comms_km`, `effector_r_engage_km`, `effector_r_comms_km`, and exact backend-computed `sub_trajectory` waypoints.
  - `frontend/index.html`, `frontend/styles.css`, `frontend/app.js`, `frontend/timeline.js`, `frontend/canvas_renderer.js`, `frontend/stage1b_overlay.js`, `frontend/phase1c_overlay.js`: Added live cavitation readout and `Post-Exit Heading (ψ)` slider + one-click `🎲 Randomize` button in `Threat`, `Heading Uncertainty (±Δψ)` slider in `Setup`, `Dwell in R_engage` / `Acoustic Comms` / `t_max` telemetry in `Outputs`, hatched `Post-Exit Re-Acq` bar on timeline, translucent `±Δψ` heading cone, rotated submarine hull along `ψ`, post-exit AOU visualization, and pulsing cyan underwater `R_comms` links between tiers.
  - `tests/test_barrier_model.py`, `tests/test_tracking_model.py`, `tests/test_effector_model.py`, `tests/test_api.py`: Expanded test suite to 24 passing unit & API tests verifying all Phase 1c.1 physics and invariants.
- **Assumptions Added/Updated:**
  - `ASM-028` (Added): Core sizing principle — maximize deployment spacing/range while still effective (including post-exit re-acquisition up to `r_AOU(t) <= R_track_eff`).
  - `ASM-029` (Added): Affordable-mass active-capable behind-picket trackers (`R_track_eff = max(R_active, R_passive)`), avoiding covert-only passive TMA complexity.
  - `ASM-030` (Added): Underwater acoustic comms range (`R_comms`) and randomizable post-exit submarine heading (`ψ ∈ [-Δψ, +Δψ]`) governing UUV/loitering tapering and comm-surface transitions.
  - `ASM-009`, `ASM-011`, `ASM-012`, `ASM-013`, `ASM-014`, `ASM-018`, `ASM-024`, `ASM-025`, `ASM-026` (Updated): Aligned with continuous cavitation curve, straight-line evasive sprint, post-exit AOU growth, and simplified `R_launch + R_engage` dwell-time hit rule.

## Phase 1c.1 (Docs) - Scientific Documentation Suite & Interactive Process Briefing (`/briefing`)
- **Summary:** Added the root quick-start guide (`README.md`), audit-ready mathematical & assumption-traceability reference (`METHODOLOGY.md`), and self-contained 8-slide interactive Design-Process Briefing (`/briefing`) so research scientists can run the simulator, audit the closed-form $O(1)$ equations from first principles, and critique high-leverage modeling simplifications.
- **Added / Updated:**
  - `README.md`: Cross-platform quick-start instructions (Windows `py` & Linux/macOS `python3`), FastAPI server & `unittest` commands, repository layout, and Documentation Map linking `METHODOLOGY.md`, `ASSUMPTIONS.md`, `CHANGELOG.md`, and `/briefing`.
  - `METHODOLOGY.md`: End-to-end technical specification covering pure-Python/stateless-UI separation, coordinate conventions, exact closed-form $O(1)$ derivations across Stages 1a, 1b/1b.v2, 1c, and Phase 1c.1, complete `ASM-001`..`ASM-030` traceability table, and **Known Limitations & High-Leverage Critique Points** for S&T peer review.
  - `frontend/briefing.html` & `frontend/assets/*.png`: Self-contained 8-slide HTML/CSS/JS presentation served at `GET /briefing` with keyboard Left/Right navigation, progress rail, slide counter, click-to-zoom high-DPI live simulator screenshots, and clean landscape print-to-PDF styling.
  - `backend/api.py`, `frontend/index.html`, `frontend/styles.css`, `tests/test_api.py`: Added `GET /briefing` route, top-bar `Process Briefing ↗` link (`target="_blank"`), and ASGI contract test coverage (25 tests passing).
- **Assumptions Added/Updated:**
  - None modified; all active and Stage 2+ deferred `ASM-xxx` / `SIMP-xxx` entries documented and cross-linked for S&T peer review.

## Phase 1c.2 - Pre-Contact Search Bubbles, Leading/Pincer Geometry, 10-Min C2 Interrogation, Agnostic Capabilities & Two-Stage Delivery
- **Summary:** Implemented eight operational refinements across backend physics and UI: enabled continuous pre-acquisition sonar search bubbles with angle-agnostic 2D overlap triggering a `Time to Acquire` (`t_acquire`) countdown (`ASM-031`); enforced strict leading / head-on intercept geometry (eliminating tail-chases) with picket-straddling Loiter AOOs, two-unit Left/Right pincer responses for angled exits, and head-on torpedo closing-distance advantage (`ASM-032`); inserted a configurable `10.0 min` C2 `Interrogation Buffer` (`t_interrogate`) between track lock and engagement authorization (`ASM-033`); updated tracking sensors to platform-agnostic classes (`Fixed Wing`, `Rotary Wing`, `Surface`, `Crewed Surface`, `Sub-Surface Slow`, `Sub-Surface Fast`, `Rocket`) and consolidated effectors (`Torpedo`, `Depth Charge` at `30 kt` Surface default, `Loitering Munition`) with a 6-preset `Delivery Mechanism` dropdown + fine-tune speed slider (`ASM-034`); fixed Loitering Munition convergence and ring-overlap activation; and added plain-language hover tooltips across every slider and control.
- **Changed:**
  - `backend/parameters.py` & `backend/assumptions.py`: Added `tooltip` metadata to `ParamRange`, added `t_acquire_min` (`2.0m`) and `t_interrogate_min` (`10.0m`), updated `TRACKER_ARCHETYPES` to 7 platform-agnostic classes (with legacy ID aliases), added 6 `DELIVERY_PRESETS` (`Sub-Surface Slow 6 kt`, `Sub-Surface Fast 20 kt`, `Surface 30 kt`, `Rotary Wing 135 kt`, `Fixed Wing 320 kt`, `Rocket 1200 kt`), and consolidated `EFFECTOR_ARCHETYPES` to `Torpedo`, `Depth Charge`, and `Loitering Munition`.
  - `backend/tracking_model.py`: Added `solve_circle_entry_exit_s()` for exact 2D angle-agnostic sonar overlap + `t_acquire` gating, enabled pre-contact `SEARCHING` sonar bubbles, placed symmetric `LOITER AOO-L` / `LOITER AOO-R` stations ahead of the threat reporting `pickets_per_station`, and added 2-unit pincer dispatch when post-exit `±Δψ` cones exceed single-unit reach.
  - `backend/effector_model.py` & `backend/api.py`: Added `t_engage_auth = t_handoff + t_interrogate`, shifted submarine evasive sprint `v_evade` to weapon water-entry (`t_evade_start_s`), implemented two-stage carrier-to-splash + head-on torpedo water run (`D_sep_max = R_torp * (1 + v_evade / v_weapon)`), and fixed Loitering Munition tier selection so munitions visibly converge at `v_loiter` after interrogation and trigger `ENGAGED` strictly upon `R_loiter` ring overlap.
  - `frontend/index.html`, `frontend/styles.css`, `frontend/app.js`, `frontend/timeline.js`, `frontend/canvas_renderer.js`, `frontend/stage1b_overlay.js`, `frontend/phase1c_overlay.js`: Added floating plain-language hover tooltips (`#ui-slider-tooltip`), 6-preset `Delivery Mechanism` dropdown + speed slider, `Interrogation` timeline bar & `⚡ Auth` markers, pre-contact `SEARCHING` / `ACQUIRING` / `INTERROGATING` overlays, `LOITER AOO` boxes, and animated delivery-to-splash carrier trajectories.
  - `tests/test_tracking_model.py`, `tests/test_effector_model.py`, `tests/test_api.py`: Updated and expanded unit and API contract tests covering all Phase 1c.2 invariants.
- **Assumptions Added/Updated:**
  - `ASM-031` (Added): Pre-acquisition sonar search bubbles, 2D angle-agnostic overlap, and `t_acquire` sequence.
  - `ASM-032` (Added): Strict leading / head-on intercept geometry (no tail-chase), picket-straddling AOOs, 2-unit pincer dispatch, and head-on torpedo closing advantage.
  - `ASM-033` (Added): `10.0 min` C2 interrogation buffer between tracker lock and engagement authorization.
  - `ASM-034` (Added): Agnostic tracker classes, 6-preset two-stage weapon delivery (`30 kt` Surface default), and explicit torpedo vs. depth-charge localization equivalence simplification.
  - `ASM-009`, `ASM-024`, `ASM-025`, `ASM-026` (Updated): Aligned evasive sprint trigger to weapon water-entry, engagement band anchor to `t_engage_auth`, and loitering trigger to physical `R_loiter` overlap.
