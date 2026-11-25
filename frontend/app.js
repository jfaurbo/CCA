/**
 * Stage 1a + Stage 1b Application Orchestrator.
 *
 * Strictly delegates all physics, geometry, feasibility, behind-picket distribution,
 * AOU growth, handoff pass/fail, and costing math to the Python FastAPI backend.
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
    array_length_m: {
      input: $("slider-array-length"),
      label: $("val-array-length"),
      format: (v) => `${Number(v).toFixed(0)} m`,
      parse: (v) => Number(v),
    },
    node_count: {
      input: $("slider-node-count"),
      label: $("val-node-count"),
      format: (v) => `${Number(v).toFixed(0)} ${Number(v) === 1 ? "node" : "nodes"}`,
      parse: (v) => Math.round(Number(v)),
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
    c_fixed_usd: {
      input: $("slider-c-fixed"),
      label: $("val-c-fixed"),
      format: (v) => `$${(Number(v) / 1e6).toFixed(2)}M`,
      parse: (v) => Number(v),
    },
    c_per_meter_usd: {
      input: $("slider-c-per-meter"),
      label: $("val-c-per-meter"),
      format: (v) => `$${Math.round(Number(v)).toLocaleString("en-US")}/m`,
      parse: (v) => Number(v),
    },
    d_prosecute_km: {
      input: $("slider-d-prosecute"),
      label: $("val-d-prosecute"),
      format: (v) => `${Number(v).toFixed(0)} km`,
      parse: (v) => Number(v),
    },
    r0_aou_km: {
      input: $("slider-r0-aou"),
      label: $("val-r0-aou"),
      format: (v) => `${Number(v).toFixed(1)} km`,
      parse: (v) => Number(v),
    },
  };

  const ARCH_SLIDERS = {
    v_sprint_knots: {
      row: $("row-trk-vsprint"),
      input: $("slider-trk-vsprint"),
      labelEl: $("lbl-trk-vsprint"),
      valueEl: $("val-trk-vsprint"),
      format: (v) => `${Number(v).toFixed(0)} kt`,
      parse: (v) => Number(v),
    },
    v_track_knots: {
      row: $("row-trk-vtrack"),
      input: $("slider-trk-vtrack"),
      labelEl: $("lbl-trk-vtrack"),
      valueEl: $("val-trk-vtrack"),
      format: (v) => `${Number(v).toFixed(1)} kt`,
      parse: (v) => Number(v),
    },
    r_track_km: {
      row: $("row-trk-rtrack"),
      input: $("slider-trk-rtrack"),
      labelEl: $("lbl-trk-rtrack"),
      valueEl: $("val-trk-rtrack"),
      format: (v) => `${Number(v).toFixed(1)} km`,
      parse: (v) => Number(v),
    },
    n_station: {
      row: $("row-trk-nstation"),
      input: $("slider-trk-nstation"),
      labelEl: $("lbl-trk-nstation"),
      valueEl: $("val-trk-nstation"),
      format: (v, unit) => `${Math.round(Number(v))} ${unit || ""}`.trim(),
      parse: (v) => Math.round(Number(v)),
    },
    standby_offset_km: {
      row: $("row-trk-standby"),
      input: $("slider-trk-standby"),
      labelEl: $("lbl-trk-standby"),
      valueEl: $("val-trk-standby"),
      format: (v) => `${Number(v).toFixed(0)} km`,
      parse: (v) => Number(v),
    },
  };

  let defaultSchema = null;
  let subSpeedMode = "quiet";
  let selectedArchetypeId = "usv";
  let archetypeOverrides = {}; // Per-archetype user-tuned slider values
  let showStage1bOverlay = true;
  let evalRequestSeq = 0;
  let debounceTimer = null;

  // Initialize Canvas Renderer and register Stage 1b Overlay Hook
  const renderer = new window.BarrierCanvasRenderer(
    $("barrier-canvas"),
    $("canvas-viewport"),
    $("canvas-tooltip"),
    {
      onZoomChange: (pct) => {
        $("zoom-readout").textContent = `${pct}%`;
      },
    }
  );

  renderer.registerLayerHook("stage1b_tracking_overlay", (ctx, r) => {
    if (showStage1bOverlay && window.Stage1bOverlayRenderer) {
      window.Stage1bOverlayRenderer.renderStage1bOverlay(ctx, r);
    }
  });

  // Initialize Timeline Controller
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

  function formatUsdCompact(usd) {
    if (usd >= 1e9) return `$${(usd / 1e9).toFixed(2)}B`;
    if (usd >= 1e6) return `$${(usd / 1e6).toFixed(2)}M`;
    if (usd >= 1e3) return `$${(usd / 1e3).toFixed(1)}k`;
    return `$${usd.toFixed(0)}`;
  }

  function formatHeroTime(seconds) {
    if (seconds <= 0) return "0m 00s";
    const h = Math.floor(seconds / 3600);
    const m = Math.floor((seconds % 3600) / 60);
    const s = Math.round(seconds % 60);
    if (h > 0) return `${h}h ${String(m).padStart(2, "0")}m`;
    return `${m}m ${String(s).padStart(2, "0")}s`;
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

  function configureArchetypeSliders(archId) {
    if (!defaultSchema || !defaultSchema.archetypes[archId]) return;
    const arch = defaultSchema.archetypes[archId];
    const saved = archetypeOverrides[archId] || {};

    $("archetype-summary").textContent = arch.summary;

    for (const [paramKey, cfg] of Object.entries(ARCH_SLIDERS)) {
      const spec = arch.params[paramKey];
      if (!spec) {
        cfg.row.hidden = true;
        continue;
      }
      cfg.row.hidden = false;
      cfg.input.min = String(spec.min_val);
      cfg.input.max = String(spec.max_val);
      cfg.input.step = String(spec.step);
      const val = saved[paramKey] !== undefined ? saved[paramKey] : spec.value;
      cfg.input.value = String(val);
      cfg.labelEl.innerHTML = `${spec.label} <span class="asm-mini">${spec.assumption_id}</span>`;
      cfg.valueEl.textContent = cfg.format(val, spec.unit);
    }
  }

  function renderArchetypeCards(feasibilityMap) {
    if (!defaultSchema) return;
    const grid = $("archetype-grid");
    grid.innerHTML = "";

    for (const [archId, arch] of Object.entries(defaultSchema.archetypes)) {
      const feas = feasibilityMap ? feasibilityMap[archId] : null;
      const isSelected = archId === selectedArchetypeId;
      const isFeasible = feas ? feas.feasible : true;

      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "archetype-card";
      if (isSelected) btn.classList.add("selected");
      if (!isFeasible) btn.classList.add("infeasible");

      // Grey out and disable infeasible non-selected options [ASM-010]
      if (!isFeasible && !isSelected) {
        btn.disabled = true;
      }

      btn.title = !isFeasible
        ? feas.reason
        : `${arch.name} (${arch.assumption_id}) — ${feas ? feas.reason : "Feasible"}`;

      const specBadge = arch.speculative
        ? `<span class="spec-badge" title="Experimental / speculative high-cost [ASM-015]">SPEC</span>`
        : "";
      const reasonHtml = !isFeasible
        ? `<div class="arch-reason-tag">${feas.reason}</div>`
        : `<div class="arch-meta">R_eff ${feas ? feas.r_track_eff_km.toFixed(1) : arch.params.r_track_km.value.toFixed(1)} km · ${arch.assumption_id}</div>`;

      btn.innerHTML =
        `<div class="arch-card-top">` +
        `<span class="arch-name">${arch.short_name}</span>` +
        specBadge +
        `</div>` +
        reasonHtml;

      btn.addEventListener("click", () => {
        if (!isFeasible && !isSelected) return;
        selectedArchetypeId = archId;
        configureArchetypeSliders(archId);
        evaluateCurrentInputs();
      });

      grid.appendChild(btn);
    }
  }

  function updateAllSliderLabels() {
    for (const cfg of Object.values(GLOBAL_SLIDERS)) {
      cfg.label.textContent = cfg.format(cfg.input.value);
    }
    if (defaultSchema && defaultSchema.archetypes[selectedArchetypeId]) {
      const arch = defaultSchema.archetypes[selectedArchetypeId];
      for (const [key, cfg] of Object.entries(ARCH_SLIDERS)) {
        const spec = arch.params[key];
        if (!spec) continue;
        cfg.valueEl.textContent = cfg.format(cfg.input.value, spec.unit);
      }
    }
    updateSpeedModeUI();
  }

  function readPayloadFromUI() {
    const payload = {
      sub_speed_mode: subSpeedMode,
      tracker_archetype: selectedArchetypeId,
    };
    for (const [key, cfg] of Object.entries(GLOBAL_SLIDERS)) {
      payload[key] = cfg.parse(cfg.input.value);
    }

    // Active archetype slider overrides
    payload.tracker_v_sprint_knots = ARCH_SLIDERS.v_sprint_knots.parse(
      ARCH_SLIDERS.v_sprint_knots.input.value
    );
    payload.tracker_v_track_knots = ARCH_SLIDERS.v_track_knots.parse(
      ARCH_SLIDERS.v_track_knots.input.value
    );
    payload.tracker_r_track_km = ARCH_SLIDERS.r_track_km.parse(
      ARCH_SLIDERS.r_track_km.input.value
    );
    payload.tracker_n_station = ARCH_SLIDERS.n_station.parse(
      ARCH_SLIDERS.n_station.input.value
    );
    payload.tracker_standby_offset_km = ARCH_SLIDERS.standby_offset_km.parse(
      ARCH_SLIDERS.standby_offset_km.input.value
    );
    return payload;
  }

  function applySchemaDefaults(schema) {
    defaultSchema = schema;
    subSpeedMode = "quiet";
    selectedArchetypeId = schema.default_archetype || "usv";
    archetypeOverrides = {};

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

    configureArchetypeSliders(selectedArchetypeId);
    updateAllSliderLabels();
  }

  function renderOutputs(result) {
    const tr = result.tracking;

    // Header Threat Speed & Handoff Pills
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

    // Render dynamically greyed archetype cards [ASM-010]
    renderArchetypeCards(tr.archetype_feasibility);

    // Hero KPI 1: Handoff Status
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

    // Hero KPI 2: Min Transit Exposure
    const expCard = $("kpi-exposure-card");
    expCard.classList.toggle("gap-alert", result.has_coverage_gap);
    $("out-t-exp").textContent = result.has_coverage_gap
      ? "0m 00s (GAP)"
      : formatHeroTime(result.timeline.t_exp_s);
    $("out-t-exp-sub").textContent = `${result.timeline.t_exp_min.toFixed(1)} min · Δx_min = ${result.delta_x_min_km.toFixed(1)} km`;

    // Hero KPI 3: Barrier Cost (Stage 1a)
    $("out-total-cost").textContent = formatUsdCompact(result.total_barrier_cost_usd);
    $("out-node-cost").textContent = `${formatUsdCompact(result.cost_per_node_usd)}/node`;

    // Hero KPI 4: Behind-Picket Tracking Layer (Stage 1b)
    $("out-tracking-cost").textContent = formatUsdCompact(tr.tracking_cost_usd);
    $("out-tracking-dist").textContent = tr.tracking_cost_breakdown;

    // Telemetry Cells
    $("out-r-nom").textContent = `${result.r_nom_km.toFixed(2)} km`;
    $("out-r-eff").textContent = `${result.r_eff_km.toFixed(2)} km`;
    $("out-spacing").textContent = `${result.d_km.toFixed(1)} km (${result.d_over_r_eff.toFixed(2)}×)`;
    $("out-aou-handoff").textContent = result.has_coverage_gap
      ? "Unbounded"
      : `${tr.r_aou_at_handoff_km.toFixed(1)} km`;
    $("out-r-track").textContent = `${tr.r_track_eff_km.toFixed(1)} km (${tr.sensor_type})`;

    if (tr.mode === "uuv_relay_field") {
      $("out-field-density").textContent = `${tr.lateral_columns}×${tr.relay_tiers} (${tr.field_density_per_1000km2.toFixed(1)}/1k km²)`;
    } else if (tr.expendable_rounds_or_buoys > 0) {
      $("out-field-density").textContent = `${tr.lateral_columns} stn · ${tr.expendable_rounds_or_buoys} exp.`;
    } else {
      $("out-field-density").textContent = `${tr.lateral_columns} stn · ${tr.relay_tiers} tier(s)`;
    }

    const totalArrayKm = result.total_array_length_m / 1000;
    $("out-total-array").textContent = `${Math.round(result.total_array_length_m).toLocaleString("en-US")} m (${totalArrayKm.toFixed(2)} km)`;
    $("out-effective-n").textContent = result.min_spacing_clamped
      ? `${result.effective_n} (clamped)`
      : `${result.effective_n} / ${result.max_allowed_n} max`;

    // Combined Stage 1a + Stage 1b warnings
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
    badge.textContent = "Computing…";

    try {
      const resp = await fetch("/api/evaluate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(readPayloadFromUI()),
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      if (seq !== evalRequestSeq) return;
      badge.textContent = "Python Engine";
      renderOutputs(data);
    } catch (err) {
      if (seq !== evalRequestSeq) return;
      badge.textContent = "Sync Error";
      console.error("Evaluation failed:", err);
    }
  }

  function scheduleEvaluation() {
    updateAllSliderLabels();
    if (debounceTimer) window.clearTimeout(debounceTimer);
    debounceTimer = window.setTimeout(evaluateCurrentInputs, 35);
  }

  // Bind global slider events
  for (const cfg of Object.values(GLOBAL_SLIDERS)) {
    cfg.input.addEventListener("input", scheduleEvaluation);
  }

  // Bind per-archetype slider events (persist per archetype)
  for (const [paramKey, cfg] of Object.entries(ARCH_SLIDERS)) {
    cfg.input.addEventListener("input", () => {
      if (!archetypeOverrides[selectedArchetypeId]) {
        archetypeOverrides[selectedArchetypeId] = {};
      }
      archetypeOverrides[selectedArchetypeId][paramKey] = cfg.parse(cfg.input.value);
      scheduleEvaluation();
    });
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

  // Bind Canvas Toolbar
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

  // Bootstrap from Python backend
  async function init() {
    try {
      const resp = await fetch("/api/config");
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const payload = await resp.json();
      applySchemaDefaults(payload.schema);
      renderOutputs(payload.initial_result);
    } catch (err) {
      console.error("Bootstrap error:", err);
      $("engine-sync-badge").textContent = "Backend Offline";
    }
  }

  init();
})();
