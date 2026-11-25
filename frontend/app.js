/**
 * Stage 1b Application Orchestrator.
 *
 * - Manages 4 right-panel tabs (Threat, Capabilities, Outputs, Setup).
 * - Clickable canvas elements automatically switch tabs & expand the matching dropdown.
 * - Each tracking archetype is an expandable dropdown with ONLY its own controls.
 * - All physics, feasibility, handoff, and calculated behind-picket sizing live in Python.
 */

(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);

  const GLOBAL_SLIDERS = {
    corridor_width_km: {
      input: $("slider-corridor-width"),
      label: $("val-corridor-width"),
      format: (v) => `${Number(v).toFixed(0)} km`,
      parse: (v) => Number(v),
    },
    transit_depth_km: {
      input: $("slider-transit-depth"),
      label: $("val-transit-depth"),
      format: (v) => `${Number(v).toFixed(0)} km`,
      parse: (v) => Number(v),
    },
    picket_spacing_km: {
      input: $("slider-picket-spacing"),
      label: $("val-picket-spacing"),
      format: (v) => `${Number(v).toFixed(1)} km`,
      parse: (v) => Number(v),
    },
    array_length_m: {
      input: $("slider-array-length"),
      label: $("val-array-length"),
      format: (v) => `${Number(v).toFixed(0)} m`,
      parse: (v) => Number(v),
    },
    eta: {
      input: $("slider-eta"),
      label: $("val-eta"),
      format: (v) => Number(v).toFixed(2),
      parse: (v) => Number(v),
    },
    v_quiet_knots: {
      input: $("slider-v-quiet"),
      label: $("val-v-quiet"),
      format: (v) => `${Number(v).toFixed(1)} kt`,
      parse: (v) => Number(v),
    },
    v_sprint_sub_knots: {
      input: $("slider-v-sprint-sub"),
      label: $("val-v-sprint-sub"),
      format: (v) => `${Number(v).toFixed(1)} kt`,
      parse: (v) => Number(v),
    },
    k_acoustic_sprint: {
      input: $("slider-k-acoustic"),
      label: $("val-k-acoustic"),
      format: (v) => `${Number(v).toFixed(2)}×`,
      parse: (v) => Number(v),
    },
    r0_aou_km: {
      input: $("slider-r0-aou"),
      label: $("val-r0-aou"),
      format: (v) => `${Number(v).toFixed(1)} km`,
      parse: (v) => Number(v),
    },
    t_cue_min: {
      input: $("slider-t-cue"),
      label: $("val-t-cue"),
      format: (v) => `${Number(v).toFixed(1)} min`,
      parse: (v) => Number(v),
    },
  };

  let defaultSchema = null;
  let subSpeedMode = "quiet";
  let selectedArchetypeId = "usv";
  let picketOpen = false;
  let archetypeValues = {}; // { [archId]: { v_sprint_knots, v_track_knots, r_track_km, standby_offset_km } }
  let showStage1bOverlay = true;
  let evalRequestSeq = 0;
  let debounceTimer = null;

  /* ---------------- Tab Management ---------------- */
  const tabButtons = Array.from(document.querySelectorAll(".tab-btn"));
  const tabPanes = {
    threat: $("tab-threat"),
    capabilities: $("tab-capabilities"),
    outputs: $("tab-outputs"),
    setup: $("tab-setup"),
  };

  function activateTab(tabName) {
    for (const btn of tabButtons) {
      const isMatch = btn.dataset.tab === tabName;
      btn.classList.toggle("active", isMatch);
      btn.setAttribute("aria-selected", String(isMatch));
    }
    for (const [name, pane] of Object.entries(tabPanes)) {
      const isMatch = name === tabName;
      pane.hidden = !isMatch;
      pane.classList.toggle("active", isMatch);
    }
  }

  for (const btn of tabButtons) {
    btn.addEventListener("click", () => activateTab(btn.dataset.tab));
  }

  function pulseElement(el) {
    if (!el) return;
    el.classList.remove("highlight-pulse");
    void el.offsetWidth;
    el.classList.add("highlight-pulse");
    el.scrollIntoView({ behavior: "smooth", block: "nearest" });
    window.setTimeout(() => el.classList.remove("highlight-pulse"), 1100);
  }

  function setPicketAccordionOpen(open) {
    picketOpen = Boolean(open);
    const item = $("accordion-picket");
    const body = $("body-picket");
    const btn = $("btn-toggle-picket");
    item.classList.toggle("open", picketOpen);
    body.hidden = !picketOpen;
    btn.setAttribute("aria-expanded", String(picketOpen));
  }

  $("btn-toggle-picket").addEventListener("click", () => {
    setPicketAccordionOpen(!picketOpen);
    renderer.setSelectedEntity("picket");
  });

  /* ---------------- Canvas Renderer & Click-to-Configure ---------------- */
  const renderer = new window.BarrierCanvasRenderer(
    $("barrier-canvas"),
    $("canvas-viewport"),
    $("canvas-tooltip"),
    {
      onZoomChange: (pct) => {
        $("zoom-readout").textContent = `${pct}%`;
      },
      onElementClick: (hit) => {
        if (hit.type === "threat") {
          activateTab("threat");
          pulseElement($("card-threat"));
        } else if (hit.type === "picket") {
          activateTab("capabilities");
          setPicketAccordionOpen(true);
          pulseElement($("accordion-picket"));
        } else if (hit.type === "tracker") {
          activateTab("capabilities");
          const cardEl = document.getElementById(`acc-arch-${selectedArchetypeId}`);
          pulseElement(cardEl);
        } else if (hit.type === "setup") {
          activateTab("setup");
        }
      },
    }
  );

  renderer.registerLayerHook("stage1b_tracking_overlay", (ctx, r) => {
    if (showStage1bOverlay && window.Stage1bOverlayRenderer) {
      window.Stage1bOverlayRenderer.renderStage1bOverlay(ctx, r);
    }
  });

  $("header-threat-pill").addEventListener("click", () => {
    activateTab("threat");
    renderer.setSelectedEntity("threat");
    pulseElement($("card-threat"));
  });

  /* ---------------- Timeline Controller ---------------- */
  const timeline = new window.TimelineController(
    {
      playBtn: $("btn-play-pause"),
      playIcon: $("play-icon"),
      playLabel: $("play-label"),
      resetBtn: $("btn-reset-time"),
      jumpEntryBtn: $("btn-jump-entry"),
      speedButtons: Array.from(document.querySelectorAll(".speed-btn")),
      scrubber: $("time-scrubber"),
      exposureWindowFill: $("exposure-window-fill"),
      exposureWindowLabel: $("exposure-window-label"),
      markerEntry: $("marker-entry"),
      markerExit: $("marker-exit"),
      markerExitLabel: $("marker-exit-label"),
      markerHandoff: $("marker-handoff"),
      markerHandoffLabel: $("marker-handoff-label"),
      playheadNeedle: $("playhead-needle"),
      axisTStart: $("axis-t-start"),
      axisTEnd: $("axis-t-end"),
      axisSummary: $("axis-exposure-summary"),
      readoutSimTime: $("readout-sim-time"),
      readoutStatus: $("readout-contact-status"),
      readoutAou: $("readout-aou"),
      readoutElapsed: $("readout-elapsed-dwell"),
      readoutRemaining: $("readout-remaining-dwell"),
    },
    {
      onTimeUpdate: (subState, animPhase) => {
        renderer.updateSubmarineState(subState, animPhase);
      },
    }
  );

  function formatHeroTime(seconds) {
    if (seconds <= 0) return "0m 00s";
    const h = Math.floor(seconds / 3600);
    const m = Math.floor((seconds % 3600) / 60);
    const s = Math.round(seconds % 60);
    if (h > 0) return `${h}h ${String(m).padStart(2, "0")}m`;
    return `${m}m ${String(s).padStart(2, "0")}s`;
  }

  function formatParamValue(val, unit) {
    const n = Number(val);
    if (unit === "kt") return `${n >= 100 ? n.toFixed(0) : n.toFixed(1)} kt`;
    if (unit === "km") return `${n.toFixed(1)} km`;
    return `${n} ${unit || ""}`.trim();
  }

  function updateSpeedModeUI() {
    $("btn-mode-quiet").classList.toggle("active", subSpeedMode === "quiet");
    $("btn-mode-sprint").classList.toggle("active", subSpeedMode === "sprint");

    $("row-v-quiet").hidden = subSpeedMode !== "quiet";
    $("row-v-sprint-sub").hidden = subSpeedMode !== "sprint";
    $("row-k-acoustic").hidden = subSpeedMode !== "sprint";

    const vQuiet = Number(GLOBAL_SLIDERS.v_quiet_knots.input.value);
    const vSprint = Number(GLOBAL_SLIDERS.v_sprint_sub_knots.input.value);
    const kAc = Number(GLOBAL_SLIDERS.k_acoustic_sprint.input.value);
    $("label-mode-quiet").textContent = `${vQuiet.toFixed(1)} kt · 1.00× acoustic`;
    $("label-mode-sprint").textContent = `${vSprint.toFixed(1)} kt · ${kAc.toFixed(2)}× passive`;
  }

  function updateGlobalLabels() {
    for (const cfg of Object.values(GLOBAL_SLIDERS)) {
      cfg.label.textContent = cfg.format(cfg.input.value);
    }
    const L = Number(GLOBAL_SLIDERS.array_length_m.input.value);
    const d = Number(GLOBAL_SLIDERS.picket_spacing_km.input.value);
    const eta = Number(GLOBAL_SLIDERS.eta.input.value);
    $("picket-summary-line").textContent = `L=${L.toFixed(0)}m · d=${d.toFixed(1)}km · η=${eta.toFixed(2)}`;
    updateSpeedModeUI();
  }

  /* ---------------- Dropdown Accordions for Each Tracking Archetype ---------------- */
  function buildArchetypeAccordions(schema) {
    const listEl = $("archetype-accordion-list");
    listEl.innerHTML = "";

    for (const [archId, arch] of Object.entries(schema.archetypes)) {
      archetypeValues[archId] = {};
      for (const [pk, spec] of Object.entries(arch.params)) {
        archetypeValues[archId][pk] = spec.value;
      }

      const item = document.createElement("div");
      item.className = "accordion-item";
      item.id = `acc-arch-${archId}`;

      const headerBtn = document.createElement("button");
      headerBtn.type = "button";
      headerBtn.className = "accordion-header";
      headerBtn.id = `acc-btn-${archId}`;
      headerBtn.innerHTML =
        `<div class="acc-title-wrap">` +
        `<span class="acc-dot"></span>` +
        `<div>` +
        `<div class="acc-title">${arch.short_name}${arch.speculative ? '<span class="spec-badge">SPEC</span>' : ""}</div>` +
        `<div class="acc-subtitle mono" id="acc-sub-${archId}">—</div>` +
        `<div class="arch-reason-tag" id="acc-reason-${archId}" hidden></div>` +
        `</div>` +
        `</div>` +
        `<span class="acc-chevron" aria-hidden="true">▸</span>`;

      const body = document.createElement("div");
      body.className = "accordion-body";
      body.id = `acc-body-${archId}`;
      body.hidden = true;

      const desc = document.createElement("p");
      desc.className = "group-desc";
      desc.textContent = arch.summary;
      body.appendChild(desc);

      // Build ONLY this archetype's specific sliders directly inside its dropdown
      for (const [pk, spec] of Object.entries(arch.params)) {
        const row = document.createElement("div");
        row.className = "slider-row";

        const valId = `val-${archId}-${pk}`;
        const inputId = `slider-${archId}-${pk}`;

        row.innerHTML =
          `<div class="slider-header">` +
          `<label for="${inputId}">${spec.label} <span class="asm-mini">${spec.assumption_id}</span></label>` +
          `<span class="slider-value mono" id="${valId}">${formatParamValue(spec.value, spec.unit)}</span>` +
          `</div>` +
          `<input type="range" id="${inputId}" min="${spec.min_val}" max="${spec.max_val}" step="${spec.step}" value="${spec.value}" />`;

        const inputEl = row.querySelector("input");
        const valEl = row.querySelector(`#${valId}`);
        inputEl.addEventListener("input", () => {
          const val = Number(inputEl.value);
          archetypeValues[archId][pk] = val;
          valEl.textContent = formatParamValue(val, spec.unit);
          selectedArchetypeId = archId;
          syncAccordionStates();
          scheduleEvaluation();
        });

        body.appendChild(row);
      }

      if (arch.stage2_note) {
        const note = document.createElement("div");
        note.className = "stage2-note";
        note.textContent = arch.stage2_note;
        body.appendChild(note);
      }

      headerBtn.addEventListener("click", () => {
        if (headerBtn.disabled) return;
        selectedArchetypeId = archId;
        renderer.setSelectedEntity("tracker");
        syncAccordionStates();
        evaluateCurrentInputs();
      });

      item.appendChild(headerBtn);
      item.appendChild(body);
      listEl.appendChild(item);
    }

    syncAccordionStates();
  }

  function syncAccordionStates(feasibilityMap = null) {
    if (!defaultSchema) return;
    for (const [archId, arch] of Object.entries(defaultSchema.archetypes)) {
      const item = $(`acc-arch-${archId}`);
      const btn = $(`acc-btn-${archId}`);
      const body = $(`acc-body-${archId}`);
      const sub = $(`acc-sub-${archId}`);
      const reasonEl = $(`acc-reason-${archId}`);
      if (!item || !btn || !body) continue;

      const isSelected = archId === selectedArchetypeId;
      const feas = feasibilityMap ? feasibilityMap[archId] : null;
      const isFeasible = feas ? feas.feasible : true;

      item.classList.toggle("active-tracker", isSelected);
      item.classList.toggle("open", isSelected);
      item.classList.toggle("infeasible", !isFeasible);
      body.hidden = !isSelected;
      btn.setAttribute("aria-expanded", String(isSelected));

      // Disable infeasible non-selected dropdowns [ASM-010]
      btn.disabled = !isFeasible && !isSelected;
      btn.title = !isFeasible ? feas.reason : `${arch.name} — Click to select & adjust`;

      if (feas) {
        sub.textContent = `R_eff ${feas.r_track_eff_km.toFixed(1)} km · ${arch.sensor_type} · ${arch.assumption_id}`;
        if (!isFeasible) {
          reasonEl.textContent = feas.reason;
          reasonEl.hidden = false;
        } else {
          reasonEl.hidden = true;
        }
      }
    }
  }

  function readPayloadFromUI() {
    const payload = {
      sub_speed_mode: subSpeedMode,
      tracker_archetype: selectedArchetypeId,
    };
    for (const [key, cfg] of Object.entries(GLOBAL_SLIDERS)) {
      payload[key] = cfg.parse(cfg.input.value);
    }

    const activeVals = archetypeValues[selectedArchetypeId] || {};
    if (activeVals.v_sprint_knots !== undefined) payload.tracker_v_sprint_knots = activeVals.v_sprint_knots;
    if (activeVals.v_track_knots !== undefined) payload.tracker_v_track_knots = activeVals.v_track_knots;
    if (activeVals.r_track_km !== undefined) payload.tracker_r_track_km = activeVals.r_track_km;
    if (activeVals.standby_offset_km !== undefined) payload.tracker_standby_offset_km = activeVals.standby_offset_km;
    return payload;
  }

  function applySchemaDefaults(schema) {
    defaultSchema = schema;
    subSpeedMode = "quiet";
    selectedArchetypeId = schema.default_archetype || "usv";

    if (schema.threat && schema.threat.name) {
      $("threat-name").textContent = schema.threat.name;
    }
    for (const [key, cfg] of Object.entries(GLOBAL_SLIDERS)) {
      const spec = schema.sliders[key];
      if (!spec) continue;
      cfg.input.min = String(spec.min_val);
      cfg.input.max = String(spec.max_val);
      cfg.input.step = String(spec.step);
      cfg.input.value = String(spec.value);
    }

    buildArchetypeAccordions(schema);
    updateGlobalLabels();
  }

  function renderOutputs(result) {
    const tr = result.tracking;

    // Header Pills
    $("header-speed-tag").textContent =
      result.sub_speed_mode === "sprint"
        ? `SPRINT · ${result.v_sub_knots.toFixed(1)} kt (${result.acoustic_multiplier.toFixed(2)}×)`
        : `QUIET · ${result.v_sub_knots.toFixed(1)} kt`;

    const hPill = $("header-handoff-pill");
    const hDot = $("header-handoff-dot");
    hPill.className = `layer-pill handoff-pill ${tr.handoff_pass ? "pass" : "fail"}`;
    hDot.className = `pill-dot ${tr.handoff_pass ? "dot-pass" : "dot-fail"}`;
    $("header-handoff-text").textContent = tr.handoff_pass
      ? `PASS (+${(tr.handoff_margin_s / 60).toFixed(1)}m)`
      : tr.handoff_status.replace("FAIL_", "FAIL · ").replace(/_/g, " ");

    // Persistent compact status strip
    const stripH = $("strip-handoff");
    stripH.className = `status-strip-item ${tr.handoff_pass ? "pass" : "fail"}`;
    $("strip-handoff-val").textContent = tr.handoff_pass ? "PASS" : "FAIL";
    $("strip-texp-val").textContent = result.has_coverage_gap
      ? "0m (GAP)"
      : formatHeroTime(result.timeline.t_exp_s);
    $("strip-behind-val").textContent =
      tr.calculated_total_assets > 0 ? `${tr.calculated_total_assets} calc.` : "—";

    // Sync Feasibility & Dropdown Accordions [ASM-010]
    syncAccordionStates(tr.archetype_feasibility);

    // Outputs Tab KPIs & Telemetry (ZERO COST)
    const hCard = $("kpi-handoff-card");
    hCard.className = `hero-kpi kpi-handoff ${tr.handoff_pass ? "pass" : "fail"}`;
    $("out-handoff-status").textContent = tr.handoff_pass ? "PASS" : "FAIL";
    $("out-handoff-sub").textContent = tr.handoff_pass
      ? `Arrives ${formatHeroTime(tr.t_handoff_s)} (${(tr.handoff_margin_s / 60).toFixed(1)}m margin)`
      : tr.handoff_status === "FAIL_INFEASIBLE_SPEED"
      ? `Infeasible at ${result.v_sub_knots.toFixed(1)} kt`
      : tr.handoff_status === "FAIL_NO_BARRIER_CUE"
      ? "No barrier cue (gap)"
      : `Late by ${Math.abs(tr.handoff_margin_s / 60).toFixed(1)}m (> t_exp)`;

    const expCard = $("kpi-exposure-card");
    expCard.classList.toggle("gap-alert", result.has_coverage_gap);
    $("out-t-exp").textContent = result.has_coverage_gap
      ? "0m 00s (GAP)"
      : formatHeroTime(result.timeline.t_exp_s);
    $("out-t-exp-sub").textContent = `${result.timeline.t_exp_min.toFixed(1)} min · Δx_min = ${result.delta_x_min_km.toFixed(1)} km`;

    $("out-sizing-summary").textContent = tr.calculated_sizing_summary;
    $("out-opt-spacing").textContent =
      tr.optimal_lateral_spacing_km > 0 ? `${tr.optimal_lateral_spacing_km.toFixed(1)} km` : "Infeasible";
    $("out-aou-handoff").textContent = result.has_coverage_gap
      ? "Unbounded"
      : `${tr.r_aou_at_handoff_km.toFixed(1)} km`;
    $("out-r-track").textContent = `${tr.r_track_eff_km.toFixed(1)} km (${tr.sensor_type})`;
    $("out-t-handoff").textContent = result.has_coverage_gap ? "—" : formatHeroTime(tr.t_handoff_s);

    const s2Note = $("out-stage2-note");
    if (tr.stage2_note) {
      s2Note.textContent = tr.stage2_note;
      s2Note.hidden = false;
    } else {
      s2Note.hidden = true;
    }

    $("out-r-nom").textContent = `${result.r_nom_km.toFixed(2)} km`;
    $("out-r-eff").textContent = `${result.r_eff_km.toFixed(2)} km`;
    $("out-spacing").textContent = `${result.d_km.toFixed(1)} km (${result.d_over_r_eff.toFixed(2)}×)`;
    $("out-delta-x").textContent = `${result.delta_x_min_km.toFixed(2)} km`;
    $("out-corridor-nodes").textContent = `${result.equivalent_corridor_nodes} nodes (across ${result.inputs.corridor_width_km} km)`;
    const totalArrayKm = result.total_corridor_array_length_m / 1000;
    $("out-total-array").textContent = `${Math.round(result.total_corridor_array_length_m).toLocaleString("en-US")} m (${totalArrayKm.toFixed(2)} km)`;

    // Warnings Stack
    const allWarnings = [...(result.warnings || []), ...(tr.warnings || [])];
    const warnContainer = $("warnings-stack");
    warnContainer.innerHTML = "";
    if (allWarnings.length > 0) {
      warnContainer.hidden = false;
      for (const w of allWarnings) {
        const div = document.createElement("div");
        div.className = `warning-banner warning-${w.severity}`;
        div.innerHTML =
          `<div class="warning-header">` +
          `<span>${w.code.replace(/_/g, " ")}</span>` +
          `<span class="asm-tag">${w.assumption_id}</span>` +
          `</div>` +
          `<div>${w.message}</div>`;
        warnContainer.appendChild(div);
      }
    } else {
      warnContainer.hidden = true;
    }

    // Update timeline and 2D canvas
    const preserveTime = Boolean(renderer.result);
    timeline.setResult(result, preserveTime);
    const subState = timeline.computeSubmarineState();
    renderer.setData(result, subState);
  }

  async function evaluateCurrentInputs() {
    const seq = ++evalRequestSeq;
    const badge = $("engine-sync-badge");
    badge.textContent = "Sync…";

    try {
      const resp = await fetch("/api/evaluate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(readPayloadFromUI()),
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      if (seq !== evalRequestSeq) return;
      badge.textContent = "Python";
      renderOutputs(data);
    } catch (err) {
      if (seq !== evalRequestSeq) return;
      badge.textContent = "Error";
      console.error("Evaluation failed:", err);
    }
  }

  function scheduleEvaluation() {
    updateGlobalLabels();
    if (debounceTimer) window.clearTimeout(debounceTimer);
    debounceTimer = window.setTimeout(evaluateCurrentInputs, 35);
  }

  // Bind global sliders
  for (const cfg of Object.values(GLOBAL_SLIDERS)) {
    cfg.input.addEventListener("input", scheduleEvaluation);
  }

  // Bind Sub Speed Toggle
  $("btn-mode-quiet").addEventListener("click", () => {
    if (subSpeedMode === "quiet") return;
    subSpeedMode = "quiet";
    updateSpeedModeUI();
    evaluateCurrentInputs();
  });
  $("btn-mode-sprint").addEventListener("click", () => {
    if (subSpeedMode === "sprint") return;
    subSpeedMode = "sprint";
    updateSpeedModeUI();
    evaluateCurrentInputs();
  });

  // Floating Canvas Controls
  $("btn-zoom-in").addEventListener("click", () => renderer.zoomBy(1.22));
  $("btn-zoom-out").addEventListener("click", () => renderer.zoomBy(1 / 1.22));
  $("btn-fit-view").addEventListener("click", () => renderer.fitCorridor());
  $("toggle-rnom").addEventListener("change", (e) => renderer.setShowRNom(e.target.checked));
  $("toggle-stage1b-overlay").addEventListener("change", (e) => {
    showStage1bOverlay = e.target.checked;
    renderer.render();
  });

  $("btn-reset-defaults").addEventListener("click", () => {
    if (!defaultSchema) return;
    applySchemaDefaults(defaultSchema);
    evaluateCurrentInputs();
  });

  async function init() {
    try {
      const resp = await fetch("/api/config");
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const payload = await resp.json();
      applySchemaDefaults(payload.schema);
      renderOutputs(payload.initial_result);
    } catch (err) {
      console.error("Bootstrap error:", err);
      $("engine-sync-badge").textContent = "Offline";
    }
  }

  init();
})();
