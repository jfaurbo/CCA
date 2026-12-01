# Maritime Gap & Blockade Mapper — Architecture & Execution Plan

A standalone, single-file offline web module (`dist/maritime-gap-mapper.html`) that computes and visualizes the global minimum maritime containment barriers required to isolate any country or coalition outside configurable missile threat envelopes, and exports structured scenario JSON for the Hybrid Fleet Simulator.

---

## 1. UX/UI Component Map & Progressive Disclosure States

### Layout Hierarchy (100% Viewport Map-First Workspace)
All chrome floats lightly over an interactive full-bleed HiDPI Canvas map (`#F8FAFC` Light Mode default / `#0B1120` Tactical Dark Mode toggle), with tabular monospace numerals (`font-variant-numeric: tabular-nums`) across all distance readouts, pills, sliders, and table cells.

| Surface | Position | Components | Cognitive-Load Discipline |
| :--- | :--- | :--- | :--- |
| **Top Floating Command Bar** | Top-center, compact pill | Type-ahead Country Search (add/focus), Scenario Presets dropdown (*NATO vs. Russia*, *Western vs. China*, *Western vs. BRICS*, *Western vs. CRINK*, *US vs. Canada*, *Clear*), `2D Flat \| 3D Globe` segmented control, Light/Dark theme toggle | Single horizontal row; zero secondary clutter |
| **Bottom-Left Hero Telemetry & Standoff Pill** | Bottom-left floating card | Hero Total Naval Barrier (`nm` / `km` unit toggle) with compact split (`Chokepoints`, `Cordons`, and `Land-Denied` *only* when active) OR inline `0 nm — Landlocked` badge; inline Target MRBM quick-pills (`0 \| 500 \| 1,500 \| 2,500 km`) + expandable fine-tune slider (`0 – 3,000 km`) | Max 3–4 core data points; crisp shimmer indicator during active solver pass |
| **Right Collapsible Slide-Over Inspector** | Right edge (`340 px`, collapsible to single floating icon button for clean screenshots) | **Tab 1 — Gaps:** Longest-to-shortest interactive gap table (`Gap Name`, `Type`, `Length`); row click smoothly pans/rotates map to gap & pulses highlight.<br>**Tab 2 — Scenario & Roles:** Active role-brush selector (`Target`, `Target Ally`, `Blockader`, `Neutral/Clear`), painted-country roster chips, conditional modeling controls, and collapsible *Advanced Rules* (*Hardened Chokepoint Exception `< 30 km`*, *Overseas Territories*).<br>**Tab 3 — Layers & Export:** Layer visibility switches (*Barriers*, *Missile Rings*, *Country Shading*, *Distance Labels*) + one-click exports (*Export Scenario JSON*, *Copy Briefing Table*, *Export Map Snapshot PNG/SVG*). | Slide-over auto-hides during Map Snapshot export while keeping Hero Telemetry & compact legend visible |
| **Contextual Map Popover** | Anchored near right-clicked / focused country (optional quick role switch) | Compact 4-role badge switcher (`Target`, `Ally`, `Blockader`, `Neutral`) when inspecting an existing painted country | Direct manipulation without forcing tab switches |

### Progressive Disclosure State Machine
No rigid mode tabs — capabilities surface naturally as scenario state grows:
1. **Empty State:** Calm world map + subtle one-line prompt in the Hero pill (*"Click any country to compute maritime containment barriers, or choose a preset"*).
2. **Level 1 — Instant Isolationist:** Single click on any country paints it **Target (`#DC2626`)** and immediately solves global containment assuming all other landmasses are valid anchors.
3. **Level 2 — Seamless Multi-Country Coalition:** `Shift+Click` (or Search add) merges additional countries into the **Target** coalition; redundant internal barriers disappear automatically.
4. **Level 3a — Target Ally Active (`targetAllies.size > 0`):** Automatically reveals *"Extend Target MRBM to Allies"* toggle and *"Neutral Coastline Policy"* (`Permissive` vs. `Strict 12 nm`) in Tab 2. Barriers never anchor on Target or Target Ally coastlines.
5. **Level 3b — Blockader Active (`blockaders.size > 0`):** Automatically reveals the **Containment Domain** segmented switch (`All-Domain / Subsurface` vs. `Surface Denial`).
   - Selecting **Surface Denial** reveals the **Blockader Missile Range** pills (`0 | 500 | 1,500 | 2,500 km`) + slider (`0 – 3,000 km`), renders Blockader missile rings + diagonal-hatched **Contested Zone** overlaps, and activates the `Land-Denied` metric in the Hero Telemetry pill.

---

## 2. Offline Data Pipeline, Spherical Ocean-Graph Design & Size Budget

### Build-Time Data Pipeline (`build/build_data.py` + `build/bundle.py`)
1. **Source GIS Dataset:** Natural Earth 1:50m Admin-0 Countries (`ne_50m_admin_0_countries.geojson`, 242 features), normalized on `ADM0_A3` / `ISO_A3_EH` (fixing Natural Earth's `-99` ISO codes for `NOR`, `FRA`, etc.).
2. **Mainland vs. Overseas Tagging:**
   - Primary coastal exclaves (e.g., Kaliningrad for `RUS`, Alaska & Hawaii for `USA`, Corsica for `FRA`, Svalbard for `NOR`, Ceuta/Balearics for `ESP`) remain in each country's `mainland` coastal set.
   - Overseas territories (e.g., `GRL`/`FRO` for `DNK`, French Guiana/Réunion/Polynesia/New Caledonia for `FRA`, `PRI`/`GUM`/`VIR` for `USA`, `FLK`/`BMU`/`IOT` for `GBR`, Caribbean `NLD`) are linked via `sovereign_iso3` + `tier = "overseas"` so the *Overseas Territories* toggle dynamically expands or restricts any country's coastal & missile footprint.
3. **Adaptive Spherical Voronoi Ocean Graph ($S^2$):**
   - Constructed natively on the 3D unit sphere $(x, y, z) \in S^2$ — **zero polar singularity and zero antimeridian seam**.
   - **3-tier adaptive icosahedral geodesic sampling:**
     - Global pelagic ocean: icosahedron frequency $f = 52$ (~145 km spacing).
     - Coastal & marginal sea belt (within 500 km of coastlines): $f = 104$ (~73 km spacing).
     - Narrow seas & chokepoint approaches (within 180 km of key straits/archipelagos): $f = 208$ (~36 km spacing).
   - **Spherical Delaunay Triangulation** (`scipy.spatial.ConvexHull` on $S^2$) computes dual **Voronoi wall segments** and exact geodesic dual lengths $L_{uv}$ (in nautical miles) for every adjacent ocean-cell pair.
   - **Land Intersection Pruning & Canal Exclusion:** Every Delaunay ocean edge whose geodesic segment crosses 50m land polygons is removed. Because Suez, Panama, Kiel, and Corinth are solid land in Natural Earth 50m, artificial canals are permanently impassable.
   - **Explicit Narrow Natural Strait Portals:** A curated registry explicitly injects and verifies navigable portal edges (with true geodesic widths, opposing coastal anchors, country ISO3s, canonical names, and `hardened_eligible = width_km < 30`) for all required straits:
     *Bosporus, Dardanelles, Danish Straits (Øresund, Great Belt, Little Belt), Gibraltar, Hormuz, Bab el-Mandeb, Malacca & Singapore, Sunda, Lombok, Makassar, Luzon, Korea/Tsushima, Tsugaru, La Pérouse (Soya), Tartary, Bering, Denmark Strait, English Channel (Dover), Messina*, plus key maritime passages (*Cabot, Belle Isle, Kerch, Taiwan, Otranto, Qiongzhou, Cook, Magellan, Davis, Nares*).
4. **Compact Binary / Base64 Inline Serialization:**
   - Country map geometry: quantized delta-encoded polygon arcs (precision ~0.01° ≈ 1 km) + country metadata & precomputed bounding caps.
   - Ocean graph (~35,000–42,000 nodes, ~105,000–125,000 edges): packed into compact `Int16`/`Uint16`/`Uint32` binary arrays, `zlib`/`gzip` compressed via `CompressionStream` (or embedded raw typed arrays + compact LZ/delta coding) and base64-inlined.
   - Coastal representative sample points (~8,000 3D unit-vector points grouped by country cluster) for fast `< 15 ms` spherical distance-field evaluation and exact geodesic missile-ring rendering.

### File Size Budget (Target `< 10 MB`, Hard Ceiling `15 MB`)
| Asset (Inlined into `dist/maritime-gap-mapper.html`) | Est. Uncompressed | Est. Inlined Size |
| :--- | :---: | :---: |
| Quantized Natural Earth 50m country polygons + metadata | ~1.1 MB | ~0.55 MB |
| Adaptive Spherical Ocean Graph (nodes, edges, Voronoi duals, strait portals) | ~4.2 MB | ~2.20 MB |
| Coastal sample points & spatial clusters (for MRBM distance + rendering) | ~0.35 MB | ~0.20 MB |
| Bundled `d3-geo` (Natural Earth 1 + Orthographic + spherical clipping) | ~0.05 MB | ~0.05 MB |
| Application HTML + CSS + Canvas Renderer + Inline Web Worker Solver | ~0.18 MB | ~0.18 MB |
| **Total Single-File Bundle (`dist/maritime-gap-mapper.html`)** | **~5.9 MB** | **~3.2 MB** |

*(Well under the 10 MB target, leaving >6 MB of headroom.)*

---

## 3. Solver Architecture & Line-Tightening Strategy

### Off-Main-Thread Inline Web Worker
- All distance-field updates, Dinic max-flow/min-cut passes, and geodesic line-tightening run inside an inline `Blob` Web Worker (with transparent async fallback if a restricted environment blocks `file://` Blob workers).
- Continuous MRBM slider drags debounce gracefully (50 ms) with in-flight cancellation/latest-wins queueing and a subtle telemetry shimmer so UI animations stay at 60 FPS.

### Global Minimum-Cut Formulation
1. **Cached Spherical Distance Fields:**
   - `distTargetKm[u]` and `distBlockaderKm[u]` are computed via bounding-cap-culled 3D dot products on $S^2$ (~10 ms) and cached whenever the country role assignment is unchanged, making MRBM slider drags near-instant (`< 1 ms` re-thresholding).
2. **Source $S$, Sink $T$, and Edge Capacities (Integer Tenths-of-nm):**
   - **Super-Source $S$:** Connected with $\infty$ capacity to all ocean nodes bordering Target coastlines (connected via water).
   - **Super-Sink $T$ (Open Global Oceans):** Connected with $\infty$ capacity to deep pelagic open-ocean nodes (`distToLand > 750 km`, `lat < 65°N`, outside Target MRBM + 250 km buffer, excluding enclosed marginal seas) — guaranteeing the cut disconnects Targets from the open global oceans without ever prematurely pinning marginal seas (like the Norwegian Sea, East/South China Sea, or Mediterranean) or cheating by encircling a single sink point on $S^2$.
   - **Target Ally Coastline Rule:** Ocean nodes bordering Target Ally coastlines fuse coastal passage edges with $\infty$ capacity so barriers never anchor on Target or Target Ally coasts (and Target Ally coasts radiate Target MRBM when *"Extend Target MRBM to Allies"* is active).
   - **Target MRBM Envelope:** Edges inside `mrbm_target_km` receive $\infty$ capacity unless exempted by *Hardened Chokepoint Exception* (strait width `< 30 km`). Because disconnected basins (e.g., Caspian Sea or Mediterranean for Iran) have no water path from $S$, setting internal edges to $\infty$ never leaks barriers into unreachable seas.
   - **Neutral Coastline Policy (`Strict 12 nm`):** Neutral-bordered narrow straits `< 24 nm` wide (not bordered by a Blockader) receive $\infty$ capacity, preventing barriers from cutting through neutral territorial waters.
   - **Surface Denial & Contested Zones:** In *Surface Denial* mode, any ocean edge inside `mrbm_blockader_km` (including mutual Target+Blockader **Contested Zone** overlaps) receives tiny epsilon flow capacity (`1` unit) so naval barrier cost is `0 nm` while still finding clean minimal cut topology; its geodesic length is logged under `land_denied_coverage_nm` and excluded from drawn naval barriers.
3. **Graph Contraction + Dinic's Algorithm:**
   - Collapse connected $\infty$-capacity Source/MRBM components and Sink nodes before running Dinic's algorithm on flat `Int32Array` CSR buffers (~20–90 ms per solve).
   - Extract the exact cut $(S^*, T^*)$ via residual-graph BFS.

### 4-Stage Taut Barrier Geometry & Line-Tightening
Raw min-cut Voronoi dual edges are never drawn directly as staircases:
1. **Dual Chain Assembly:** Stitch adjacent cut dual segments (and Strait Portal spans) into contiguous spherical chains, partitioning **Naval Barrier** chains from **Land-Denied** chains.
2. **Exact Anchor Snapping:** Snap open chain endpoints to exact nearest valid non-target coastline vertices (recording `{ iso3, name, role, coords }`), or directly onto the exact outer geodesic arc of the Blockader's missile envelope (`role: "blockader_envelope"`) in Surface Denial mode.
3. **Spherical Geodesic String-Pulling & Standoff Smoothing:**
   - **Visibility Shortcut Pass:** Replace sub-chains with direct great-circle arcs wherever the geodesic clears all land polygons and remains outside `mrbm_target_km` (collapsing chokepoint gaps like GIUK, Bering, Hormuz, Korea, Luzon into single razor-sharp geodesic lines).
   - **Convex Standoff Smoothing:** For curved open-ocean MRBM standoff arcs, apply iterative geodesic Chaikin smoothing projected outward onto `dist >= mrbm_target_km` followed by spherical Ramer-Douglas-Peucker simplification (~4 km tolerance).
   - **Exact Geodesic Length Re-Integration:** Recompute each gap's final `length_nm` by summing exact spherical great-circle segment lengths, removing grid metrication bias.
4. **Canonical Naming & Cordon Classification:** Match gaps against our named chokepoint catalog (or synthesize clean `"Anchor A – Anchor B"` / regional cordon names) and classify segments `> 1,000 nm` or open-ocean standoff arcs as `open_ocean_cordon` (rendered dashed) vs. `chokepoint_gap` (rendered solid with floating `nm` pill).
