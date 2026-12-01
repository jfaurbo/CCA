# Hybrid Fleet Capability Sizing Simulator

A first-principles, reduced-order ($O(1)$ closed-form) capability-requirement sizing tool and interactive 2D timeline simulator for hybrid anti-submarine warfare (ASW) barrier, behind-picket tracking, and terminal engagement architectures.

Built exclusively on open-source baselines (`ASM-xxx`), the Python physics engine is cleanly separated from a stateless HTML5 Canvas frontend so research scientists can inspect, reproduce, and critique every geometric equation, derating multiplier, and structural assumption without opaque simulation overhead.

---

## Quick Start

### 1. Prerequisites

- **Python 3.10+** (`python3` on Linux/macOS, `py` on Windows)
- A modern desktop browser (Chrome, Edge, Firefox, or Safari)

### 2. Install Dependencies

**Windows (PowerShell):**
```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install -r requirements.txt
```

**Linux / macOS:**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 3. Run the FastAPI Server

**Windows:**
```powershell
py -m uvicorn backend.api:app --reload --port 8000
```

**Linux / macOS:**
```bash
python3 -m uvicorn backend.api:app --reload --port 8000
```

### 4. Open in Browser

| View | Local URL | Purpose |
| :--- | :--- | :--- |
| **Interactive Simulator** | [`http://127.0.0.1:8000`](http://127.0.0.1:8000) | Live 2D ocean canvas, timeline scrubber, parametric sliders, and telemetry |
| **Process Briefing Deck** | [`http://127.0.0.1:8000/briefing`](http://127.0.0.1:8000/briefing) | 8-slide design-process walkthrough, rationale, and S&T critique agenda |
| **OpenAPI Schema** | [`http://127.0.0.1:8000/docs`](http://127.0.0.1:8000/docs) | Interactive REST API contract for `/api/config` and `/api/evaluate` |

> **Tip:** You can also open the Process Briefing directly from the simulator's top header bar via the **`Process Briefing ↗`** button.

### 5. Run the Unit Test Suite

All unit and API contract tests use Python's built-in `unittest` runner with zero external test dependencies:

```bash
# Linux / macOS
python3 -m unittest discover -s tests -v

# Windows
py -m unittest discover -s tests -v
```

---

## Documentation Map

| Document | Audience & Scope |
| :--- | :--- |
| **[`METHODOLOGY.md`](METHODOLOGY.md)** | **Deep-Dive Technical Explainer:** System architecture, exact closed-form $O(1)$ equations across Stages 1a, 1b, 1c, and Phase 1c.1, `ASM-xxx` traceability mapping, and **Known Limitations & High-Leverage Critique Points** for peer review. |
| **[`ASSUMPTIONS.md`](ASSUMPTIONS.md)** | **Assumption & Simplification Register:** Canonical ledger of all active and Stage 2+ deferred `ASM-xxx` / `SIMP-xxx` baselines, parameter bounds, derating factors, and rationales. |
| **[`CHANGELOG.md`](CHANGELOG.md)** | **Staged Build History:** Chronological engineering log documenting how each stage (Stage 0 → 1a → 1b/1b.1 → 1b.v2 & 1c → Phase 1c.1) evolved and why specific refinements were introduced. |
| **[`/briefing`](http://127.0.0.1:8000/briefing)** ([`frontend/briefing.html`](frontend/briefing.html)) | **Interactive Design-Process Walkthrough:** Self-contained 8-slide web presentation (arrow-key navigable & print-to-PDF ready) walking through modeling trade-offs and open S&T review questions. |

---

## Repository Layout

```text
├── backend/
│   ├── parameters.py       # Bounded ParamRange dataclass & Stage 2+ distribution metadata
│   ├── assumptions.py      # Centralized ASM-xxx constants, cavitation curve, & archetype presets
│   ├── barrier_model.py    # Stage 1a/1c.1 passive 2-node picket saddle & piecewise sub kinematics
│   ├── tracking_model.py   # Stage 1b/1c.1 feasibility, post-exit AOU, leapfrog & UUV R_comms field
│   ├── effector_model.py   # Phase 1c/1c.1 R_launch + R_engage dwell gating, band, & loitering field
│   └── api.py              # Thin stateless FastAPI layer (/api/config, /api/evaluate, /, /briefing)
├── frontend/
│   ├── index.html          # Main 2D simulator shell & 4-tab parametric inspector
│   ├── briefing.html       # Self-contained 8-slide Design-Process Briefing presentation
│   ├── assets/             # Captured high-DPI simulator reference views embedded in /briefing
│   ├── canvas_renderer.js  # Pan/zoom planar ocean grid, P-01/P-02 picket, & angled sub hull
│   ├── stage1b_overlay.js  # Tracker trajectories, AOU circle, 2-helo dips, & UUV R_comms/re-spacing
│   ├── phase1c_overlay.js  # Derived engagement band, R_launch arcs, R_engage rings, & loitering field
│   ├── timeline.js         # Scrubber playback, exposure window, & post-exit re-acquisition bar
│   ├── app.js              # UI state orchestrator & debounced /api/evaluate synchronization
│   └── styles.css          # Simulator stylesheet
├── tests/                  # Deterministic physics & ASGI contract unit tests
├── ASSUMPTIONS.md          # Master ASM-xxx / SIMP-xxx register
├── METHODOLOGY.md          # Audit-ready mathematical & architectural specification
├── CHANGELOG.md            # Stage-by-stage build log
└── PROJECT_SEED.md         # Stage 0 founding charter & governance rules
```
