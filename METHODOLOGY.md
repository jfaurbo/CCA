# Technical Methodology & Closed-Form Mathematical Specification

> **Document Scope:** Audit-ready mathematical, architectural, and assumption-traceability reference for research scientists, acoustic physicists, and operations-research reviewers evaluating the **Hybrid Fleet Capability Sizing Simulator (Phase 1c.1)**.

---

## 1. Modeling Philosophy & Core Invariants

### 1.1 Reduced-Order $O(1)$ Closed-Form Architecture (`ASM-001`)

High-resolution anti-submarine warfare (ASW) engagement tools typically couple 3D range-dependent acoustic parabolic-equation/ray-tracing solvers with time-stepped 6-DOF tactical state machines. While appropriate for single-platform tactical evaluation, such engines are computationally expensive, sensitive to classified environmental databases, and opaque during early-stage force-structure exploration.

This program deliberately adopts a **reduced-order, deterministic $O(1)$ closed-form architecture** (`ASM-001`):

1. **Zero Time-Stepped Numerical Integration:** Every detection chord, AOU radius, piecewise ray intercept, field taper width, peer re-spacing trajectory, and weapon dwell check is solved analytically in $O(1)$ time per tier/archetype. Full end-to-end barrier + tracking + engagement evaluations execute in sub-millisecond Python runtime, enabling instant slider sweeps across continental/Canada-scale maritime choke corridors.
2. **Explicit Derating Over Hidden Heuristics:** Unmodeled physical degradations—thermocline shadowing, ambient shipping noise, target aspect variability, classification latency, and terminal acoustic countermeasures—are absorbed into explicit, user-inspectable derating multipliers ($\eta$ in `ASM-005`, $P_{\text{eff}}$ in `ASM-022`, and scaled $R_{\text{engage}}$ in `ASM-025`).
3. **Strict Assumption Traceability:** Every equation, physical constant, and scope boundary is tagged in code with an `ASM-xxx` or `SIMP-xxx` identifier cross-referenced to [`ASSUMPTIONS.md`](ASSUMPTIONS.md).

### 1.2 Governing Sizing Principle: Maximize Spacing / Range While Effective (`ASM-028`)

Across continental maritime approaches, over-packing sensors or patrols inflates fleet size artificially. Every layer of the model enforces a single optimization direction (`ASM-028`):

- **Front Passive Picket (`Stage 1a`):** Evaluate the widest sensor spacing $d$ that preserves an uninterrupted saddle chord $\Delta x_{\min} > 0$ sufficient for behind-picket cueing.
- **Behind-Picket Trackers (`Stage 1b / 1c.1`):** Place standby units at the widest lateral station spacing $S_{\text{lat}}$ capable of intercepting the submarine before its post-exit Area of Uncertainty $r_{\text{AOU}}(t)$ outgrows the tracker's effective sonar bubble $R_{\text{track,eff}}$ ($t_{\text{handoff}} \le t_{\max,\text{handoff}}$).
- **Tapered Autonomous Fields (`Stage 1b.v2 / 1c`):** Exploit lateral lead time in deeper UUV and loitering-munition tiers to widen capture spacing $S_{\text{lat}}(r)$ front-to-back, bounded rigorously by underwater acoustic communications (`R_comms`) and post-exit heading uncertainty ($\pm\Delta\psi$).

---

## 2. System Architecture & Backend / Frontend Separation

All physics, feasibility gating, sizing counts, and trajectory generation reside exclusively in pure Python modules (`backend/`) with zero HTTP or DOM dependencies. The browser client (`frontend/`) is a stateless 2D renderer and timeline interpolator.

```text
┌────────────────────────────────────────────────────────────────────────────┐
│                     Pure Python Physics & Sizing Engine                    │
│                                                                            │
│  parameters.py ──► assumptions.py (ASM-001..030, SIMP-001, ParamRange)     │
│                         │                                                  │
│       ┌─────────────────┼─────────────────┐                                │
│       ▼                 ▼                 ▼                                │
│ barrier_model.py  tracking_model.py  effector_model.py                     │
│  • P-01/P-02 cell  • Feasibility      • R_launch + R_engage dwell          │
│  • Cavitation k(v) • Post-exit AOU    • Straight-line v_evade sprint       │
│  • Δx_min & t_exp  • Max S_lat        • Derived engagement band            │
│  • Piecewise p(t)  • 2-Helo leapfrog  • Basket derating & P_eff / N_90     │
│                    • UUV R_comms/taper• Loitering field + peer re-space    │
└─────────────────────────┬──────────────────────────────────────────────────┘
                          │ Frozen Dataclasses (.to_dict())
                          ▼
┌────────────────────────────────────────────────────────────────────────────┐
│             backend/api.py (Thin Stateless FastAPI Transport)              │
│   GET /api/config  │  POST /api/evaluate  │  GET /  │  GET /briefing       │
└─────────────────────────┬──────────────────────────────────────────────────┘
                          │ Validated JSON Schema & Timestamped Waypoints
                          ▼
┌────────────────────────────────────────────────────────────────────────────┐
│                 frontend/ (Stateless Browser Visualization)                │
│  app.js + timeline.js + canvas_renderer.js + stage1b/phase1c_overlay.js    │
└────────────────────────────────────────────────────────────────────────────┘
```

| Module | Primary Responsibility | Key Traceability IDs |
| :--- | :--- | :--- |
| `backend/parameters.py` | Frozen `ParamRange` specification storing nominal value, `[min_val, max_val]` clamps, units, `assumption_id`, and Stage 2+ stochastic `distribution` metadata (`"triangular"` default). | `ASM-001`, `ASM-027` |
| `backend/assumptions.py` | Single source of truth for Yasen-M baselines, cavitation constants, 12 global scenario sliders, 6 tracker archetype presets, and 4 effector archetype presets. | `SIMP-001`, `ASM-002`..`ASM-030` |
| `backend/barrier_model.py` | Stage 1a + 1c.1 passive barrier range scaling, canonical 2-node saddle geometry, exposure timeline, and closed-form piecewise submarine trajectory `sub_position_at_time()`. | `SIMP-001`, `ASM-003`..`ASM-006`, `ASM-009`, `ASM-017`, `ASM-030` |
| `backend/tracking_model.py` | Stage 1b.v2 + 1c.1 kinematic feasibility gates, post-exit AOU expansion, closed-form quadratic piecewise ray intercept solver, max-spacing station sizing, 2-helo alternating leapfrog, and tapered UUV relay field with `R_comms` and even peer re-spacing. | `ASM-008`..`ASM-015`, `ASM-017`..`ASM-021`, `ASM-028`..`ASM-030` |
| `backend/effector_model.py` | Phase 1c + 1c.1 delivered effector envelope & `R_engage` dwell-time validation, AOU basket derating, `y_handoff`-anchored derived engagement band, stochastic-ready `P_eff` / $N_{90}$ metrics, and tapered loitering underwater munitions field. | `ASM-009`, `ASM-010`, `ASM-019`, `ASM-021`..`ASM-026`, `ASM-030` |
| `backend/api.py` | Pydantic input validation (`BarrierRequest`), orchestration of `evaluate_barrier` → `evaluate_tracking` → `evaluate_effector`, submarine trajectory serialization, and static serving of `/` and `/briefing`. | All active IDs |

---

## 3. Coordinate Frame, Units & Simulation Clock

- **Planar 2D Ocean Frame (`ASM-006`):** Flat Cartesian plane in kilometers, neglecting Earth curvature and bathymetric masking over local choke-point scales:
  - $x \in [-W/2, +W/2]$: Lateral (West-to-East) axis across total corridor width $W$ (default $120\text{ km}$). The canonical 2-sensor saddle midpoint lies along $x_{\text{track}} = 0$.
  - $y \in [0, D]$: Longitudinal (North-to-South) transit depth (default $D = 95\text{ km}$). The passive picket axis is anchored at $y_{\text{picket}} = 0.35 D$.
- **Exact Nautical Velocity Conversion:** All speeds exposed in knots ($\text{kt}$) convert via the exact international nautical mile ($1\text{ nmi} = 1.852\text{ km}$):
  $$v_{\text{km/h}} = 1.852 \, v_{\text{kt}}, \qquad v_{\text{km/s}} = \frac{1.852 \, v_{\text{kt}}}{3600}$$
- **Simulation Clock Anchor:** Time $t = 0\text{ s}$ is defined strictly as the instant the submarine's track intersects the leading edge of the passive barrier exposure chord ($y = y_{\text{entry}}$). Pre-entry approach occurs at $t < 0$, passive barrier exit occurs at $t = t_{\text{exp}}$, tracker lock/handoff occurs at $t = t_{\text{handoff}}$, and neutralization occurs at $t = t_{\text{neutralized}}$.

---

## 4. Stage 1a & 1c.1 — Passive Detection Barrier & Submarine Kinematics (`barrier_model.py`)

### 4.1 Threat Baseline & Continuous Cavitation Curve (`ASM-002`, `SIMP-001`, `ASM-009`)

The reference threat represents an open-source Project 885M (*Yasen-M*) SSGN (`ASM-002`) with configurable quiet transit speed $v_{\text{quiet}}$ (default $9.0\text{ kt}$, `SIMP-001`) and sprint/evasive speed $v_{\text{sprint\_sub}}$ (default $25.0\text{ kt}$, `ASM-009`). Depending on the selected speed mode (`"quiet"` vs. `"sprint"`):

$$v_{\text{sub}} = \begin{cases} v_{\text{quiet}}, & \text{mode} = \text{quiet} \\ v_{\text{sprint\_sub}}, & \text{mode} = \text{sprint} \end{cases}, \qquad v_{\text{evade}} = \max(v_{\text{sub}},\, v_{\text{sprint\_sub}})$$

Rather than an artificial binary step jump between quiet and sprint radiated noise, Phase 1c.1 applies a continuous broadband cavitation range multiplier above incipient cavitation onset $v_{\text{cav}} = 13.0\text{ kt}$ (`ASM-009`):

$$k_{\text{acoustic}}(v_{\text{sub}}) = \begin{cases} 1.0, & v_{\text{sub}} \le v_{\text{cav}} \\[6pt] \min\!\left(k_{\max},\; \left(\dfrac{v_{\text{sub}}}{v_{\text{cav}}}\right)^{\beta}\right), & v_{\text{sub}} > v_{\text{cav}} \end{cases}$$

with default onset $v_{\text{cav}} = 13.0\text{ kt}$, acoustic range-scaling exponent $\beta = 0.85$, and ocean propagation horizon cap $k_{\max} = 2.20$. At $v_{\text{sub}} = 25.0\text{ kt}$, $k_{\text{acoustic}}(25) = (25/13)^{0.85} \approx 1.743\times$.

### 4.2 Passive Array Aperture Scaling, Derating & Cookie-Cutter Detection (`ASM-003`..`ASM-005`)

Nominal quiet passive detection range scales as a power law of hydrophone array length $L$ relative to reference aperture $L_{\text{base}} = 200.0\text{ m}$ and reference range $R_{\text{base}} = 18.0\text{ km}$ (`ASM-003`):

$$R_{\text{nom,quiet}}(L) = R_{\text{base}} \left(\frac{L}{L_{\text{base}}}\right)^{\alpha}, \qquad \Delta\text{AG}_{\text{dB}} = 10 \log_{10}\!\left(\frac{L}{L_{\text{base}}}\right)$$

where default $\alpha = 0.45$ (bounded in $[0.30, 0.55]$) reflects $\sim 3\text{ dB}$ array gain per aperture doubling under practical cylindrical/spherical transition spreading damped by absorption and transverse coherence limits. Applying the cavitation multiplier (`ASM-009`) and reduced-order confidence derating factor $\eta \in (0, 1]$ (default $\eta = 0.75$, `ASM-005`) yields:

$$R_{\text{nom}} = k_{\text{acoustic}}(v_{\text{sub}}) \cdot R_{\text{nom,quiet}}(L), \qquad R_{\text{eff}} = \eta \cdot R_{\text{nom}}$$

Detection probability inside each sensor's effective circle is modeled as a deterministic cookie-cutter step (`ASM-004`):

$$P_d(r) = \begin{cases} 1.0, & r \le R_{\text{eff}} \\ 0.0, & r > R_{\text{eff}} \end{cases}$$

### 4.3 Canonical 2-Node Unit Cell, Spacing Floor & Saddle Pinch-Point (`ASM-006`, `ASM-017`)

Exploiting the periodic symmetry of a homogeneous linear barrier across corridor width $W$, the engine simulates the canonical 2-sensor unit cell (`P-01` at $(-d/2, y_{\text{picket}})$, `P-02` at $(+d/2, y_{\text{picket}})$) while computing corridor-wide asset requirements analytically (`ASM-017`):

1. **Minimum Spacing Floor Clamp (`ASM-006`):** To prevent degenerate overlapping placement, requested spacing $d_{\text{raw}}$ is clamped at $d_{\min} = 0.5 R_{\text{eff}}$:
   $$d = \max(d_{\text{raw}},\, 0.5 R_{\text{eff}})$$
2. **Coverage Gap Gate (`ASM-006`):** A barrier gap exists iff $d \ge 2.0 R_{\text{eff}}$, allowing an un-cued midpoint transit ($\Delta x_{\min} = 0$).
3. **Corridor-Wide Equivalent Sizing (`ASM-017`):**
   $$N_{\text{picket}} = \max\!\left(2,\; \left\lceil \frac{W}{d} \right\rceil\right), \qquad L_{\text{corridor}} = N_{\text{picket}} \cdot L$$
4. **Worst-Case Midpoint Saddle Chord & Exposure Window (`ASM-006`):** A submarine penetrating perpendicular to the barrier at the worst-case midpoint offset $x_{\text{track}} = 0$ (distance $d/2$ from both `P-01` and `P-02`) traverses the intersection lens chord:
   $$\Delta x_{\min} = 2 \sqrt{\max\!\left(0,\; R_{\text{eff}}^2 - \left(\frac{d}{2}\right)^2\right)}, \qquad t_{\text{exp}} = \frac{\Delta x_{\min}}{v_{\text{sub}}}$$
   Entry and exit depths occur symmetrically about $y_{\text{picket}}$:
   $$y_{\text{entry}} = y_{\text{picket}} - \frac{\Delta x_{\min}}{2} \;\;(t = 0), \qquad y_{\text{exit}} = y_{\text{picket}} + \frac{\Delta x_{\min}}{2} \;\;(t = t_{\text{exp}})$$

### 4.4 Piecewise $O(1)$ Angled & Evasive Submarine Trajectory (`ASM-009`, `ASM-030`)

To capture post-barrier maneuver uncertainty and post-lock evasion without iterative pathfinding, `sub_position_at_time(barrier, t, t_evade_start)` defines an exact piecewise trajectory:

- **Segment 1 — Pre-Entry & In-Barrier ($t \le t_{\text{exp}}$):** Submarine transits straight South along $x = 0$ at $v_0 = v_{\text{sub}}$ (accelerating to $v_{\text{evade}}$ at $t_{\text{evade}}$ if tracker lock occurs inside the barrier):
  $$x(t) = 0, \qquad y(t) = \begin{cases} y_{\text{entry}} + v_0 t, & t_{\text{evade}} = \varnothing \text{ or } t \le t_{\text{evade}} \\ y_{\text{entry}} + v_0 t_{\text{evade}} + v_{\text{evade}}(t - t_{\text{evade}}), & t > t_{\text{evade}} \end{cases}$$
- **Segment 2 — Post-Exit Turn & Straight-Line Evasive Sprint ($t > t_{\text{exp}}$):** Upon clearing `P-01`/`P-02` at $(0, y_{\text{at\_exit}})$, the submarine adopts deterministic heading $\psi \in [-\Delta\psi, +\Delta\psi]$ measured from due South (`ASM-030`). Post-exit distance $s_{\text{post}}(t)$ accumulates at $v_0$ prior to $t_{\text{evade}}$ and at $v_{\text{evade}}$ thereafter (`ASM-009`):
  $$s_{\text{post}}(t) = \begin{cases} v_0 (t - t_{\text{exp}}), & t_{\text{evade}} = \varnothing \text{ or } t \le t_{\text{evade}} \\ v_{\text{evade}} (t - t_{\text{exp}}), & t_{\text{evade}} \le t_{\text{exp}} \\ v_0 (t_{\text{evade}} - t_{\text{exp}}) + v_{\text{evade}} (t - t_{\text{evade}}), & t_{\text{exp}} < t_{\text{evade}} < t \end{cases}$$
  $$\mathbf{p}_{\text{sub}}(t) = \big(s_{\text{post}}(t) \sin\psi,\;\; y_{\text{at\_exit}} + s_{\text{post}}(t) \cos\psi\big)$$

---

## 5. Stage 1b, 1b.v2 & 1c.1 — Behind-Picket Tracking & Field Dynamics (`tracking_model.py`)

### 5.1 Affordable-Mass Best-Mode Active Sensing (`ASM-013`, `ASM-029`)

Under an affordable-mass hybrid posture (`ASM-029`), behind-picket trackers operate active sonar or best-mode active/passive processing once cued by the front passive barrier, eliminating passive-only bearings-only Target Motion Analysis (TMA) maneuvers:

$$R_{\text{track,eff}} = \begin{cases} R_{\text{track,nom}}, & \text{sensor\_type} = \text{active dipping} \\ R_{\text{track,nom}} \cdot \max\!\big(1.0,\, k_{\text{acoustic}}(v_{\text{sub}})\big), & \text{sensor\_type} = \text{best-mode (active/passive)} \end{cases}$$

### 5.2 Dynamic Kinematic Feasibility Gates (`ASM-010`)

Every archetype is continuously evaluated against active $v_{\text{sub}}$; infeasible options are automatically flagged and disabled in the UI unless their parametric sliders are raised into a feasible regime:

| Archetype Mode | Archetype IDs | Kinematic Feasibility Condition (`ASM-010`) | Constants |
| :--- | :--- | :--- | :--- |
| `mobile_pacer` | `usv`, `crewed_surface_ssk` | $v_{\text{sprint}} > v_{\text{sub}}$ **and** $v_{\text{track}} \ge v_{\text{sub}}$ | — |
| `helo_dipping` | `helicopter_dipping` | $v_{\text{sprint}} > v_{\text{sub}}$ **and** $v_{\text{sustain}} = \dfrac{2 h_{\text{hop}}}{t_{\text{dip}} + h_{\text{hop}} / v_{\text{sprint}}} \ge v_{\text{sub}}$ | $h_{\text{hop}} = 1.5 R_{\text{track,eff}}$, $t_{\text{dip}} = 360\text{ s}$ |
| `uuv_relay_field` | `uuv_relay_field` | Leg chord dwell $t_{\text{dwell}} = \dfrac{1.5 R_{\text{track,eff}}}{v_{\text{sub}}} \ge t_{\text{dwell,uuv}}$ | $t_{\text{dwell,uuv}} = 240\text{ s}$ ($4.0\text{ min}$) |
| `air_sonobuoy`, `rocket_sensor` | `aircraft_sonobuoy`, `rocket_sensor` | $v_{\text{sprint}} > 3 v_{\text{sub}}$ **and** static dwell $\dfrac{1.5 R_{\text{track,eff}}}{v_{\text{sub}}} \ge t_{\text{dwell,static}}$ | $t_{\text{dwell,static}} = 120\text{ s}$ ($2.0\text{ min}$) |

### 5.3 Post-Exit AOU Growth & Maximum Valid Handoff Window (`ASM-011`, `ASM-012`, `ASM-028`)

While the submarine remains inside the `P-01`/`P-02` passive detection lens ($0 \le t \le t_{\text{exp}}$), continuous dual-node acoustic contact bounds positional uncertainty at initial cross-fix radius $r_0$ (default $2.5\text{ km}$). Isotropic kinematic AOU expansion begins strictly at barrier exit $t = t_{\text{exp}}$ (`ASM-011`):

$$r_{\text{AOU}}(t) = \begin{cases} 0, & t < 0 \\ r_0, & 0 \le t \le t_{\text{exp}} \\ r_0 + v_{\text{sub}} (t - t_{\text{exp}}), & t > t_{\text{exp}} \end{cases}$$

A behind-picket tracker re-acquires the submarine cleanly provided it arrives while $r_{\text{AOU}}(t) \le R_{\text{track,eff}}$. Solving $r_0 + v_{\text{sub}}(t_{\max} - t_{\text{exp}}) = R_{\text{track,eff}}$ yields the maximum valid post-exit handoff time (`ASM-012`, `ASM-028`):

$$t_{\max,\text{handoff}} = t_{\text{exp}} + \max\!\left(0,\; \frac{R_{\text{track,eff}} - r_0}{v_{\text{sub}}}\right)$$

Handoff succeeds (`handoff_pass = True`) iff `!has_coverage_gap`, $\Delta x_{\min} > 0$, `feasible == True`, and $t_{\text{handoff}} \le t_{\max,\text{handoff}}$. When $t_{\text{exp}} < t_{\text{handoff}} \le t_{\max,\text{handoff}}$, the event is classified as a **Post-Exit Re-Acquisition** (`post_exit_reacq = True`).

### 5.4 Max-Spacing Standby Distribution & Closed-Form Piecewise Intercept (`ASM-012`, `ASM-017`, `ASM-028`)

Standby platforms wait along $y_{\text{stn}} = y_{\text{picket}} + \Delta y_{\text{standby}}$ and launch honestly at C2 cue time $t_{\text{cue}}$ (default $120\text{ s}$ after $t = 0$, `ASM-012`). Targeting arrival at $t_{\text{target}} = \max(t_{\text{cue}},\, t_{\max,\text{handoff}} - t_{\text{margin}})$ where $t_{\text{margin}} = \min(120\text{ s},\, 0.12\, t_{\max,\text{handoff}})$:

$$\tau_{\text{avail}} = t_{\text{target}} - t_{\text{cue}}, \qquad R_{\text{reach}} = v_{\text{sprint}} \, \tau_{\text{avail}}, \qquad \Delta y = y_{\text{stn}} - y_{\text{sub}}(t_{\text{target}})$$

When $R_{\text{reach}} > |\Delta y|$, the maximum lateral reach $\Delta x_{\max}$ defines the widest effective station spacing $S_{\text{lat}}$ across corridor $W$:

$$\Delta x_{\max} = \sqrt{R_{\text{reach}}^2 - \Delta y^2}, \qquad S_{\text{lat}} = \max(1.0,\; 2 \Delta x_{\max}), \qquad N_{\text{behind}} = \left\lceil \frac{W}{S_{\text{lat}}} \right\rceil$$

The worst-case responder launches from lateral offset $\Delta x_{\text{worst}} = \min\!\big(\Delta x_{\max},\; W / (2 N_{\text{behind}})\big)$ at $(x_{\text{launch}}, y_{\text{launch}}) = (x_{\text{sub}}(t_{\text{target}}) + \Delta x_{\text{worst}},\, y_{\text{stn}})$.

Exact intercept time $t_{\text{arrive}} = t_{\text{launch}} + \tau$ against each linear segment $\mathbf{p}_{\text{seg}}(\tau) = \mathbf{p}_0 + \mathbf{v}_{\text{tgt}} \tau$ of the submarine's piecewise path is solved via the quadratic collision equation (`solve_piecewise_intercept_time_s`):

$$(\|\mathbf{v}_{\text{tgt}}\|_2^2 - v_{\text{int}}^2)\tau^2 + 2(\Delta\mathbf{p}_0 \cdot \mathbf{v}_{\text{tgt}})\tau + \|\Delta\mathbf{p}_0\|_2^2 = 0, \qquad \Delta\mathbf{p}_0 = \mathbf{p}_0 - \mathbf{p}_{\text{launch}}$$

selecting the smallest root $\tau$ within Segment 1 ($[t_{\text{launch}}, t_{\text{exp}}]$) or, if none exists prior to barrier exit, within Segment 2 ($[ \max(t_{\text{launch}}, t_{\text{exp}}), \infty )$).

- **2-Helo Alternating Dipping Leapfrog (`ASM-013`):** Each station deploys a pair (`HELO-A`, `HELO-B`, $N_{\text{total}} = 2 N_{\text{behind}}$). Dip coordinates step down-track every $\Delta y_{\text{hop}} = \max(2.0,\, 1.45 R_{\text{track,eff}})$; `HELO-A` prosecutes even dips ($k = 0, 2, \dots$) while `HELO-B` prosecutes odd dips ($k = 1, 3, \dots$) via lateral bypass arcs, guaranteeing continuous contact with at most 1–2 active dipping sonar rings in the water at any instant.
- **MPA Sonobuoy & Rocket Sensor Salvo Sizing (`ASM-013`, `ASM-015`):** Initial AOU seeding plus down-track pacing tiers require:
  $$N_{\text{expendables}} = \max\!\left(1,\; \left\lceil c_{\text{seed}} \left(\frac{r_{\text{AOU}}(t_{\text{arrive}})}{R_{\text{track,eff}}}\right)^2 \right\rceil\right) + \max(0,\; N_{\text{tiers}} - 1)$$
  with $c_{\text{seed}} = 1.25$ for MPA sonobuoys and $c_{\text{seed}} = 1.0$ for rocket-delivered acoustic payloads.

### 5.5 Tapered UUV Relay Field, `R_comms` vs. $\tan(\Delta\psi)$ Bounds & Even Re-Spacing (`ASM-014`, `ASM-018`, `ASM-021`, `ASM-030`)

For the distributed UUV field beginning at $y_{\text{top}} = y_{\text{picket}} + \Delta y_{\text{standby}}$ across field depth $D_{\text{field}} = y_{\text{end}} - y_{\text{top}}$:

1. **Longitudinal Tier Geometry:**
   $$N_{\text{rows}} = \max\!\left(1,\; \left\lceil \frac{D_{\text{field}}}{\max(2.0,\; 1.5 R_{\text{track,eff}})} \right\rceil\right), \qquad \Delta y_{\text{cell}} = \frac{D_{\text{field}}}{N_{\text{rows}}}, \qquad y_r = y_{\text{top}} + \left(r + \frac{1}{2}\right)\Delta y_{\text{cell}}$$
2. **Underwater Acoustic Comms (`R_comms`) & Heading-Uncertainty Tapering (`ASM-018`, `ASM-030`):** Adjacent tiers maintain underwater acoustic relay iff $\Delta y_{\text{cell}} \le R_{\text{comms}}$ (default $R_{\text{comms}} = 15.0\text{ km}$). When linked, real-time heading cues propagate underwater, allowing deeper rows to glide laterally at $v_{\text{uuv}}$ over the full transit lead $\Delta y_r / v_{\text{sub}}$. When $\Delta y_{\text{cell}} > R_{\text{comms}}$, units operate blind to post-exit turns until surfacing (`▲ SURF/COMMS` over $t_{\text{recover}}$), so lateral tapering is strictly reduced by $\tan(\Delta\psi)$ to prevent flank leakage:
   $$m_{\text{taper}} = \begin{cases} \dfrac{v_{\text{uuv}}}{v_{\text{sub}}}, & \Delta y_{\text{cell}} \le R_{\text{comms}} \\[10pt] \max\!\left(0,\; \dfrac{v_{\text{uuv}}}{v_{\text{sub}}} - \tan(\Delta\psi)\right), & \Delta y_{\text{cell}} > R_{\text{comms}} \end{cases}$$
3. **Per-Tier Capture Width & Unit Count:** With setback $\Delta y_r = \max(0,\, y_r - y_{\text{picket}})$:
   $$R_{\text{cap}}(r) = R_{\text{track,eff}} + \Delta y_r \cdot m_{\text{taper}}, \qquad S_{\text{lat}}(r) = \max(1.0,\; 1.5 R_{\text{cap}}(r)), \qquad N_{\text{cols}}(r) = \left\lceil \frac{W}{S_{\text{lat}}(r)} \right\rceil$$
   Total field inventory is $N_{\text{UUV,total}} = \sum_{r=0}^{N_{\text{rows}}-1} N_{\text{cols}}(r)$.
4. **Even Peer Gap Re-Spacing (`ASM-021`):** When one UUV in tier $r$ glides off-station or surfaces for comms, the remaining $\max(1, N_{\text{cols}}(r) - 1)$ peer UUVs redistribute uniformly across $W$:
   $$S_{\text{init}}(r) = \frac{W}{N_{\text{cols}}(r)} \;\longrightarrow\; S_{\text{respaced}}(r) = \frac{W}{\max(1,\; N_{\text{cols}}(r) - 1)}$$
   completing their lateral glide over $\Delta t_{\text{respace}} = \max(t_{\text{recover}},\, |\Delta x_{\text{shift}}| / v_{\text{uuv}})$.

---

## 6. Stage 1c & Phase 1c.1 — Deterministic Effectors, Dwell Gating & Engagement Band (`effector_model.py`)

### 6.1 Post-Lock Evasive Sprint & Fire-Control Timeline (`ASM-009`, `ASM-013`, `ASM-023`)

Upon valid tracker handoff at $t_{\text{handoff}}$, the submarine immediately accelerates along its current ray to straight-line evasive sprint $v_{\text{evade}}$ (`ASM-009`). Delivered effectors release after fire-control lock latency $t_{\text{fc}} = 60.0\text{ s}$ (`ASM-013`):

$$t_{\text{launch}} = t_{\text{handoff}} + t_{\text{fc}}$$

Structural hull destruction, UNDEX mission-kill, and forced tactical abort collapse into a single deterministic `NEUTRALIZED` state (`ASM-023`).

### 6.2 Delivered Effectors: Envelope, `R_engage` Dwell Rule & Basket Derating (`ASM-010`, `ASM-025`)

Delivered effectors (`torpedo`, `depth_charge`, `standoff_weapon`) launch from hull-decoupled behind-picket origin $(x_{\text{origin}},\, y_{\text{picket}} + \Delta y_{\text{delivery}})$ with standoff reach $R_{\text{launch}}$ and terminal kill circle $R_{\text{engage}}$:

1. **Standoff Envelope Gate:** Distance to submarine at release must satisfy:
   $$D_{\text{launch}} = \|\mathbf{p}_{\text{sub}}(t_{\text{launch}}) - \mathbf{p}_{\text{origin}}\|_2 \le R_{\text{launch}} + R_{\text{engage}}$$
2. **Velocity Overmatch Gate (`ASM-010`):** Homing payloads (`torpedo`, `standoff_weapon`) require $v_{\text{weapon}} > v_{\text{evade}}$; ballistic/dropped patterns (`depth_charge`) require $v_{\text{weapon}} > v_{\text{sub}}$.
3. **Simplified `R_engage` Dwell-Time Hit Rule (`ASM-025`):** Avoiding multi-dimensional Koopman search integrals, a hit is valid iff the submarine's exposure inside $R_{\text{engage}}$ meets required lethal dwell $t_{\text{kill}}$:
   $$t_{\text{in\_zone}} = \begin{cases} t_{\text{kill}}, & \text{homing and } v_{\text{weapon}} > v_{\text{evade}} \\[6pt] \dfrac{2 R_{\text{engage}}}{v_{\text{evade}}}, & \text{non-homing pattern (straight sprint across } 2 R_{\text{engage}}\text{)} \end{cases}, \qquad \text{dwell\_pass} \iff t_{\text{in\_zone}} \ge t_{\text{kill}}$$
4. **Geometric AOU Basket Derating (`ASM-025`):** If post-exit handoff AOU exceeds the weapon's terminal capture circle ($r_{\text{AOU}}(t_{\text{handoff}}) > R_{\text{engage}}$), nominal single-shot effectiveness $P_{\text{eff,nom}}$ is derated by the area ratio:
   $$f_{\text{basket}} = \begin{cases} 1.0, & r_{\text{AOU}}(t_{\text{handoff}}) \le R_{\text{engage}} \\[8pt] \max\!\left(0.05,\; \left(\dfrac{R_{\text{engage}}}{r_{\text{AOU}}(t_{\text{handoff}})}\right)^2\right), & r_{\text{AOU}}(t_{\text{handoff}}) > R_{\text{engage}} \end{cases}$$
   $$P_{\text{eff,effective}} = \min\!\big(0.99,\; \max(0.02,\; P_{\text{eff,nom}} \cdot f_{\text{basket}})\big)$$

### 6.3 Tapered Loitering Underwater Munitions Field (`ASM-021`, `ASM-026`, `ASM-030`)

The `loitering_munition` archetype replaces static mines with mobile autonomous munitions characterized by activation/kill radius $R_{\text{loiter}}$ (default $3.5\text{ km}$), convergence speed $v_{\text{loiter}}$ ($6.0\text{ kt}$), and acoustic relay range $R_{\text{comms}}$ ($15.0\text{ km}$):

- **Tapered Tier Sizing:** Identical in form to Section 5.5 with $N_{\text{rows}} \in [1, 8]$, $m_{\text{taper}} = v_{\text{loiter}}/v_{\text{sub}}$ when $\Delta y_{\text{cell}} \le R_{\text{comms}}$ else $\max(0,\, v_{\text{loiter}}/v_{\text{sub}} - \tan(\Delta\psi))$, and $R_{\text{cap}}(r) = R_{\text{loiter}} + \Delta y_r \cdot m_{\text{taper}}$.
- **Dwell Gate & Single-Use Expenditure:** Valid trigger requires $t_{\text{in\_zone}} = \frac{2 R_{\text{loiter}}}{v_{\text{evade}}} \ge t_{\text{kill}}$. Upon neutralization at $t_{\text{neutralized}} = t_{\text{trigger}} + t_{\text{kill}}$, the engaging munition transitions permanently to `EXPENDED`, while remaining active peers in that tier execute even gap re-spacing $S_{\text{respaced}}(r) = W / \max(1, N_{\text{cols}}(r) - 1)$ over $t_{\text{recover}}$ (`ASM-021`).

### 6.4 Derived Engagement Depth Band & Stochastic-Ready Salvo Hooks (`ASM-019`, `ASM-022`, `ASM-024`)

Manual firing-line depths (`D_prosecute`) are eliminated (`ASM-019`). Instead, the engagement band starts dynamically at $(x_{\text{handoff}}, y_{\text{handoff}})$ and terminates at $(x_{\text{neutralized}}, y_{\text{neutralized}}) = \mathbf{p}_{\text{sub}}(t_{\text{neutralized}})$ (`ASM-024`):

$$\Delta y_{\text{band}} = \max(0,\; y_{\text{neutralized}} - y_{\text{handoff}})$$

For post-exit engagements along heading $\psi$, $\Delta y_{\text{band}} = v_{\text{evade}} (t_{\text{neutralized}} - t_{\text{handoff}}) \cos\psi$.

While timeline scrubbing triggers deterministically (`stochastic_mode = "deterministic"`), the backend computes analytical Bernoulli salvo metrics ready for Stage 2+ Monte Carlo sampling (`ASM-022`):

$$\mathbb{E}[N_{\text{shots}}] = \frac{1}{P_{\text{eff,effective}}}, \qquad N_{90} = \left\lceil \frac{\ln(0.10)}{\ln(1 - P_{\text{eff,effective}})} \right\rceil$$

---

## 7. Complete `ASM-xxx` / `SIMP-xxx` Traceability Map

| ID | Status | Governing Equation / Rule | Code Location |
| :--- | :--- | :--- | :--- |
| `ASM-001` | Active | Reduced-order $O(1)$ closed-form physics with explicit derating ($\eta$, $P_{\text{eff}}$) | Architecture-wide |
| `SIMP-001` | Active | Quiet transit baseline $v_{\text{quiet}} = 9.0\text{ kt}$ ($4\text{--}20\text{ kt}$) | `assumptions.py`, `barrier_model.py` |
| `ASM-002` | Active | Yasen-M (Project 885M SSGN) open-source speed & hull reference | `YASEN_M_BASELINE` |
| `ASM-003` | Active | Passive aperture power law $R_{\text{nom,quiet}} = R_{\text{base}}(L/L_{\text{base}})^{\alpha}$ | `compute_nominal_range_km()` |
| `ASM-004` | Active | Binary cookie-cutter step detection ($P_d = 1$ inside $R_{\text{eff}}$, $0$ outside) | `evaluate_barrier()`, `submarine_state_at_time()` |
| `ASM-005` | Active | Confidence derating $R_{\text{eff}} = \eta R_{\text{nom}}$ (default $\eta = 0.75$) | `compute_effective_range_km()` |
| `ASM-006` | Active | Planar 2D ocean, floor $d \ge 0.5 R_{\text{eff}}$, gap $d \ge 2 R_{\text{eff}}$, chord $\Delta x_{\min}$ | `compute_worst_case_chord_km()`, `evaluate_barrier()` |
| `ASM-007` | Deferred | Front passive node unit/installation cost heuristics | Deferred to Stage 2+ |
| `ASM-008` | Active (Rule) | Deferral of vehicle fuel, battery endurance, and range cutoffs | `tracking_model.py`, `effector_model.py` |
| `ASM-009` | Active | Cavitation curve $k_{\text{acoustic}}(v)$ above $13\text{ kt}$ + straight-line sprint $v_{\text{evade}}$ | `compute_sub_acoustic_multiplier()`, `sub_position_at_time()` |
| `ASM-010` | Active | Dynamic speed, leapfrog sustain, and chord-dwell feasibility gates | `evaluate_archetype_feasibility()`, `evaluate_effector_feasibility()` |
| `ASM-011` | Active | Bounded in-barrier AOU ($r_0$) and linear post-exit growth $r_0 + v_{\text{sub}}(t - t_{\text{exp}})$ | `compute_aou_radius_km()` |
| `ASM-012` | Active | Honest $t_{\text{cue}}$ standby launch & post-exit handoff gate $t_{\text{handoff}} \le t_{\max,\text{handoff}}$ | `evaluate_tracking()`, `solve_piecewise_intercept_time_s()` |
| `ASM-013` | Active | Tracker presets, $t_{\text{fc}} = 60\text{ s}$ lock, and 2-helo alternating dipping leapfrog | `TRACKER_ARCHETYPES`, `evaluate_tracking()` |
| `ASM-014` | Active | UUV relay bubble ($5\text{ km}$), $4\text{ min}$ min leg dwell, and comm-surface cycle | `evaluate_tracking()` (`uuv_relay_field`) |
| `ASM-015` | Active | Experimental boost-glide Rocket-Delivered Sensor ($1200\text{ kt}$) | `TRACKER_ARCHETYPES["rocket_sensor"]` |
| `ASM-016` | Deferred | Behind-picket tracker platform/expendable cost heuristics | Deferred to Stage 2+ |
| `ASM-017` | Active | Canonical 2-node (`P-01`, `P-02`) periodic symmetry & $\lceil W / S_{\text{lat}} \rceil$ counts | `evaluate_barrier()`, `evaluate_tracking()` |
| `ASM-018` | Active | Trajectory-aware UUV lateral lead tapering $R_{\text{cap}}(r) = R_{\text{track,eff}} + \Delta y_r m_{\text{taper}}$ | `evaluate_tracking()` (`uuv_relay_field`) |
| `ASM-019` | Active | Removal of arbitrary manual prosecution depth `D_prosecute` | `assumptions.py`, `effector_model.py` |
| `ASM-020` | Deferred | MPA ladder-track sonobuoy seeding flight-path overhead | Reserved note on `aircraft_sonobuoy` |
| `ASM-021` | Active | Even peer gap re-spacing $S_{\text{respaced}} = W / \max(1, N_{\text{cols}} - 1)$ over $t_{\text{recover}}$ | `compute_even_respace_spacing_km()` |
| `ASM-022` | Active | Deterministic scrubber playback + analytical $P_{\text{eff}}$, $1/P_{\text{eff}}$, $N_{90}$ hooks | `EffectorOutcome` in `effector_model.py` |
| `ASM-023` | Active | Unified `NEUTRALIZED` state (structural kill / mission-kill / forced abort) | `effector_model.py` |
| `ASM-024` | Active | Derived engagement band anchored at $(x_{\text{handoff}}, y_{\text{handoff}})$ along evasive ray | `EngagementBand` in `effector_model.py` |
| `ASM-025` | Active | Delivered presets, `R_launch + R_engage` envelope/dwell rule, & AOU basket derating | `evaluate_effector_feasibility()`, `evaluate_effector()` |
| `ASM-026` | Active | Tapered Loitering Underwater Munitions Field, `EXPENDED` state, & `platform_group_id` | `evaluate_effector()` (`loitering_field`) |
| `ASM-027` | Deferred | Explicit Stage 2+ roadmap exclusions (Wave-2, static mines, drift, Monte Carlo, cost) | Project-wide |
| `ASM-028` | Active | Core sizing invariant: maximize deployment spacing/range while effective | `assumptions.py`, `tracking_model.py` |
| `ASM-029` | Active | Affordable-mass best-mode active/passive sensing without covert attrition penalty | `_effective_bubble_km()` |
| `ASM-030` | Active | Underwater acoustic comms (`R_comms`) & post-exit heading $\psi \in [-\Delta\psi, +\Delta\psi]$ | `tracking_model.py`, `effector_model.py` |
| `ASM-031` | Active | Pre-contact search bubbles, 2D angle-agnostic overlap $\|\Delta\mathbf{p}\| \le R_{\text{track,eff}}$, & $t_{\text{acquire}}$ | `solve_circle_entry_exit_s()`, `evaluate_tracking()` |
| `ASM-032` | Active | Strict leading / head-on geometry (zero tail-chase), 2-unit pincer, & $D_{\text{sep,max}} = R_{\text{torp}}(1 + v_{\text{evade}}/v_{\text{weapon}})$ | `evaluate_tracking()`, `_compute_delivered_geometry()` |
| `ASM-033` | Active | C2 interrogation buffer $t_{\text{engage\_auth}} = t_{\text{handoff}} + t_{\text{interrogate}}$ (default $10\text{ min}$) | `evaluate_tracking()`, `evaluate_effector()` |
| `ASM-034` | Active | Agnostic tracker classes, 6-preset two-stage weapon delivery ($30\text{ kt}$ Surface default), & torpedo/DC localization equivalence | `TRACKER_ARCHETYPES`, `DELIVERY_PRESETS`, `EFFECTOR_ARCHETYPES` |

---

## 8. Known Limitations & High-Leverage Critique Points for S&T Peer Review

Research scientists reviewing this model are encouraged to focus critique and calibration recommendations on six high-leverage structural simplifications:

### 8.1 Isotropic Cookie-Cutter Detection & Scalar $\eta$ vs. Ocean Acoustic Propagation (`ASM-003`..`ASM-005`)
- **Current Simplification:** Passive range scales smoothly as $L^{\alpha}$ ($\alpha = 0.45$) and collapses environmental variability into scalar $\eta = 0.75$ inside an isotropic circle $R_{\text{eff}}$.
- **Scientific Critique Question:** In high-latitude/North Atlantic choke points (e.g., GIUK-N or Canadian Arctic gateways), surface ducts, ice-keel scattering, convergence zones, and aspect-dependent bow/beam/stern radiated noise create strongly anisotropic detection lobes. Should Stage 2 replace scalar $\eta$ with environment-preset multipliers (e.g., *Shallow Littoral*, *Deep Convergence Zone*, *Under-Ice Marginal*) or a continuous log-normal $P_d(r)$ transition curve?

### 8.2 Pump-Jet Cavitation Onset & Exponent Calibration (`ASM-009`)
- **Current Simplification:** Broadband passive range boost begins at $v_{\text{cav}} = 13.0\text{ kt}$ with exponent $\beta = 0.85$ and cap $k_{\max} = 2.20$.
- **Scientific Critique Question:** Modern pump-jet propulsors on fourth-generation SSGNs may delay incipient cavitation to higher tactical speeds ($15\text{--}18\text{ kt}$) while exhibiting steeper source-level growth ($\text{SL} \propto 50\text{--}60 \log_{10} v$) once cavitating. What open-source parameter bounds for $(v_{\text{cav}}, \beta, k_{\max})$ best bracket modern quiet threats?

### 8.3 Constant In-Lens AOU ($r_0$) & Isotropic Post-Exit Expansion (`ASM-006`, `ASM-011`)
- **Current Simplification:** Dual-sensor cross-fix error stays constant at $r_0 = 2.5\text{ km}$ throughout $[0, t_{\text{exp}}]$ (omitting collinear Geometric Dilution of Precision near the baseline axis), and expands post-exit as a uniform disk $r_0 + v_{\text{sub}}(t - t_{\text{exp}})$.
- **Scientific Critique Question:** Because post-exit heading is already bounded within $\pm\Delta\psi$ (`ASM-030`), true kinematic reachable area is a forward sector annulus rather than an omni-directional circle of radius $v_{\text{sub}} \Delta t$. Replacing the omni-directional AOU disk with a sector-area AOU would reduce MPA/Rocket seeding counts ($N_{\text{expendables}}$) and tighten basket derating $f_{\text{basket}}$.

### 8.4 Active Sonar Counter-Detection & Pre-Handoff Evasion (`ASM-009`, `ASM-029`)
- **Current Simplification:** The submarine maintains $v_{\text{sub}}$ until tracker arrival $t_{\text{handoff}}$, accelerating to $v_{\text{evade}}$ only upon active lock.
- **Scientific Critique Question:** Active sonar interception pulses (e.g., dipping sonar or USV active pings) typically propagate one-way at $2\text{--}3\times$ the two-way detection range $R_{\text{track,eff}}$, alerting the submarine to counter-detect and sprint or turn *prior* to $t_{\text{handoff}}$. How sensitive is max lateral spacing $S_{\text{lat}}$ to an acoustic counter-detection lead factor?

### 8.5 Terminal Homing Endgame vs. Simplified `R_engage` Dwell & Area Ratio (`ASM-009`, `ASM-025`)
- **Current Simplification:** Homing torpedoes deterministically satisfy dwell whenever $v_{\text{weapon}} > v_{\text{evade}}$ within $R_{\text{launch}} + R_{\text{engage}}$, while AOU mismatch applies a static $(R_{\text{engage}} / r_{\text{AOU}})^2$ probability penalty.
- **Scientific Critique Question:** A torpedo launched near maximum standoff $R_{\text{launch}}$ against a $25\text{--}31\text{ kt}$ tail-chase target consumes substantial battery endurance during run-out, shrinking residual kinematic tail-chase capability, while acoustic decoys/mobile submarine simulators force re-attack loops. Should $R_{\text{engage}}$ or $P_{\text{eff}}$ decay explicitly as a function of launch range fraction $D_{\text{launch}} / R_{\text{launch}}$?

### 8.6 Idealized Acoustic Comms Threshold (`R_comms`) & Endurance-Free Re-Spacing (`ASM-008`, `ASM-021`, `ASM-030`)
- **Current Simplification:** Underwater acoustic connectivity acts as a clean step function $\Delta y_{\text{cell}} \le R_{\text{comms}}$, and UUV/loitering peers glide repeatedly at $4\text{--}6\text{ kt}$ without hotel-load or propulsion battery depletion (`ASM-008`).
- **Scientific Critique Question:** Low-baud underwater acoustic modems suffer high packet loss and multi-second latency in reverberant channels, and $4\text{--}6\text{ kt}$ lateral dashes draw cubic propulsion power ($P \propto v^3$) that rapidly exhausts UUV kilowatt-hour reserves—making Stage 2 endurance coupling critical before cost-per-corridor ("Moneyball") conclusions are drawn.
