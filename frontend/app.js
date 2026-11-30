/**
 * Stage 1b.v2 + Phase 1c Application Orchestrator.
 *
 * - 4 right-panel tabs (Threat, Capabilities, Outputs, Setup).
 * - Clickable canvas elements jump directly to matching tab & dropdown.
 * - Tracking (6 archetypes) and Effector (4 archetypes) dropdown accordions show ONLY their own controls.
 * - All physics, feasibility, handoff, derived engagement band, P_eff, and even re-spacing live in Python.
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
    heading_uncertainty_deg: {
      input: $("slider-heading-uncertainty"),
      label: $("val-heading-uncertainty"),
      format: (v) => `±${Number(v).toFixed(0)}°`,
      parse: (v) => Number(v),
    },
    sub_exit_heading_deg: {
      input: $("slider-sub-exit-heading"),
      label: $("val-sub-exit-heading"),
      format: (v) => {
        const n = Number(v);
        return `${n > 0 ? "+" : ""}${n.toFixed(0)}°`;
      },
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
    t_recover_min: {
      input: $("slider-t-recover"),
      label: $("val-t-recover"),
      format: (v) => `${Number(v).toFixed(1)} min`,
      parse: (v) => Number(v),
    },
  };

  let defaultSchema = null;
  let subSpeedMode = "quiet";
  let selectedArchetypeId = "usv";
  let selectedEffectorId = "torpedo";
  let picketOpen = false;
  let archetypeValues = {};
  let effectorValues = {};
  let showStage1bOverlay = true;
  let showPhase1cOverlay = true;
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
    $("accordion-picket").classList.toggle("open", picketOpen);
    $("body-picket").hidden = !picketOpen;
    $("btn-toggle-picket").setAttribute("aria-expanded", String(picketOpen));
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
          pulseElement(document.getElementById(`acc-arch-${selectedArchetypeId}`));
        } else if (hit.type === "effector") {
          activateTab("capabilities");
          pulseElement(document.getElementById(`acc-eff-${selectedEffectorId}`));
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

  renderer.registerLayerHook("phase1c_effector_overlay", (ctx, r) => {
    if (showPhase1cOverlay && window.Phase1cOverlayRenderer) {
      window.Phase1cOverlayRenderer.renderPhase1cOverlay(ctx, r);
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
      postExitWindowFill: $("post-exit-window-fill"),
      postExitLabel: $("post-exit-label"),
      markerEntry: $("marker-entry"),
      markerExit: $("marker-exit"),
      markerExitLabel: $("marker-exit-label"),
      markerHandoff: $("marker-handoff"),
      markerHandoffLabel: $("marker-handoff-label"),
      markerNeutralized: $("marker-neutralized"),
      markerNeutralizedLabel: $("marker-neutralized-label"),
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

  function formatParamValue(val, unit, key = "") {
    const n = Number(val);
    if (key === "p_eff") return `${Math.round(n * 100)}%`;
    if (unit === "kt") return `${n >= 100 ? n.toFixed(0) : n.toFixed(1)} kt`;
    if (unit === "km") return `${n.toFixed(1)} km`;
    if (unit === "min") return `${n.toFixed(1)} min`;
    return `${n} ${unit || ""}`.trim();
  }

  function previewCavitationMult(vKnots) {
    if (vKnots <= 13.0) return 1.0;
    return Math.min(2.2, Math.max(1.0, Math.pow(vKnots / 13.0, 0.85)));
  }

  function updateSpeedModeUI() {
    $("btn-mode-quiet").classList.toggle("active", subSpeedMode === "quiet");
    $("btn-mode-sprint").classList.toggle("active", subSpeedMode === "sprint");

    $("row-v-quiet").hidden = subSpeedMode !== "quiet";
    // Sprint/evade speed slider remains visible in both modes since sub evades straight at v_evade on lock [ASM-009]
    $("row-v-sprint-sub").hidden = false;

    const vQuiet = Number(GLOBAL_SLIDERS.v_quiet_knots.input.value);
    const vSprint = Number(GLOBAL_SLIDERS.v_sprint_sub_knots.input.value);
    const kQuiet = previewCavitationMult(vQuiet);
    const kSprint = previewCavitationMult(vSprint);
    $("label-mode-quiet").textContent = `${vQuiet.toFixed(1)} kt · ${kQuiet.toFixed(2)}× passive`;
    $("label-mode-sprint").textContent = `${vSprint.toFixed(1)} kt · ${kSprint.toFixed(2)}× passive`;

    const activeV = subSpeedMode === "sprint" ? vSprint : vQuiet;
    const activeK = previewCavitationMult(activeV);
    const cavEl = $("cavitation-readout");
    if (cavEl) {
      cavEl.textContent =
        activeV <= 13.0
          ? `Cavitation k(${activeV.toFixed(1)} kt) = 1.00× (quiet floor ≤ 13 kt · ASM-009)`
          : `Cavitation k(${activeV.toFixed(1)} kt) = ${activeK.toFixed(2)}× (> 13 kt passive boost · ASM-009)`;
    }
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

  /* ---------------- Dropdown Accordions: Tracking Archetypes ---------------- */
  function buildArchetypeAccordions(schema) {
    const listEl = $("archetype-accordion-list");
    listEl.innerHTML = "";
    archetypeValues = {};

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

      for (const [pk, spec] of Object.entries(arch.params)) {
        const row = document.createElement("div");
        row.className = "slider-row";
        const valId = `val-${archId}-${pk}`;
        const inputId = `slider-${archId}-${pk}`;
        row.innerHTML =
          `<div class="slider-header">` +
          `<label for="${inputId}">${spec.label} <span class="asm-mini">${spec.assumption_id}</span></label>` +
          `<span class="slider-value mono" id="${valId}">${formatParamValue(spec.value, spec.unit, pk)}</span>` +
          `</div>` +
          `<input type="range" id="${inputId}" min="${spec.min_val}" max="${spec.max_val}" step="${spec.step}" value="${spec.value}" />`;

        const inputEl = row.querySelector("input");
        const valEl = row.querySelector(`#${valId}`);
        inputEl.addEventListener("input", () => {
          const val = Number(inputEl.value);
          archetypeValues[archId][pk] = val;
          valEl.textContent = formatParamValue(val, spec.unit, pk);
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

  /* ---------------- Dropdown Accordions: Phase 1c Effectors ---------------- */
  function buildEffectorAccordions(schema) {
    const listEl = $("effector-accordion-list");
    listEl.innerHTML = "";
    effectorValues = {};

    for (const [effId, eff] of Object.entries(schema.effectors)) {
      effectorValues[effId] = {};
      for (const [pk, spec] of Object.entries(eff.params)) {
        effectorValues[effId][pk] = spec.value;
      }

      const item = document.createElement("div");
      item.className = "accordion-item effector-accordion";
      item.id = `acc-eff-${effId}`;

      const headerBtn = document.createElement("button");
      headerBtn.type = "button";
      headerBtn.className = "accordion-header";
      headerBtn.id = `acc-eff-btn-${effId}`;
      headerBtn.innerHTML =
        `<div class="acc-title-wrap">` +
        `<span class="acc-dot dot-effector"></span>` +
        `<div>` +
        `<div class="acc-title">${eff.short_name}</div>` +
        `<div class="acc-subtitle mono" id="acc-eff-sub-${effId}">${eff.assumption_id}</div>` +
        `<div class="arch-reason-tag" id="acc-eff-reason-${effId}" hidden></div>` +
        `</div>` +
        `</div>` +
        `<span class="acc-chevron" aria-hidden="true">▸</span>`;

      const body = document.createElement("div");
      body.className = "accordion-body";
      body.id = `acc-eff-body-${effId}`;
      body.hidden = true;

      const desc = document.createElement("p");
      desc.className = "group-desc";
      desc.textContent = eff.summary;
      body.appendChild(desc);

      for (const [pk, spec] of Object.entries(eff.params)) {
        const row = document.createElement("div");
        row.className = "slider-row";
        const valId = `val-eff-${effId}-${pk}`;
        const inputId = `slider-eff-${effId}-${pk}`;
        row.innerHTML =
          `<div class="slider-header">` +
          `<label for="${inputId}">${spec.label} <span class="asm-mini">${spec.assumption_id}</span></label>` +
          `<span class="slider-value mono" id="${valId}">${formatParamValue(spec.value, spec.unit, pk)}</span>` +
          `</div>` +
          `<input type="range" id="${inputId}" min="${spec.min_val}" max="${spec.max_val}" step="${spec.step}" value="${spec.value}" />`;

        const inputEl = row.querySelector("input");
        const valEl = row.querySelector(`#${valId}`);
        inputEl.addEventListener("input", () => {
          const val = Number(inputEl.value);
          effectorValues[effId][pk] = val;
          valEl.textContent = formatParamValue(val, spec.unit, pk);
          selectedEffectorId = effId;
          syncEffectorStates();
          scheduleEvaluation();
        });
        body.appendChild(row);
      }

      headerBtn.addEventListener("click", () => {
        selectedEffectorId = effId;
        renderer.setSelectedEntity("effector");
        syncEffectorStates();
        evaluateCurrentInputs();
      });

      item.appendChild(headerBtn);
      item.appendChild(body);
      listEl.appendChild(item);
    }
    syncEffectorStates();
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

  function syncEffectorStates(effFeasMap = null) {
    if (!defaultSchema) return;
    for (const [effId, eff] of Object.entries(defaultSchema.effectors)) {
      const item = $(`acc-eff-${effId}`);
      const btn = $(`acc-eff-btn-${effId}`);
      const body = $(`acc-eff-body-${effId}`);
      const sub = $(`acc-eff-sub-${effId}`);
      const reasonEl = $(`acc-eff-reason-${effId}`);
      if (!item || !btn || !body) continue;

      const isSelected = effId === selectedEffectorId;
      const feas = effFeasMap ? effFeasMap[effId] : null;
      const isFeasible = feas ? feas.feasible : true;

      item.classList.toggle("active-effector", isSelected);
      item.classList.toggle("open", isSelected);
      item.classList.toggle("infeasible", !isFeasible);
      body.hidden = !isSelected;
      btn.setAttribute("aria-expanded", String(isSelected));

      const vals = effectorValues[effId] || {};
      sub.textContent =
        eff.mode === "loitering_field"
          ? `R_loiter ${(vals.r_loiter_km || 3.5).toFixed(1)} km · P_eff ${Math.round((vals.p_eff || 0.5) * 100)}% · ${eff.assumption_id}`
          : `Offset ${(vals.delivery_offset_km || 0).toFixed(0)} km · P_eff ${Math.round((vals.p_eff || 0.5) * 100)}% · ${eff.assumption_id}`;

      if (feas && !isFeasible) {
        reasonEl.textContent = feas.reason;
        reasonEl.hidden = false;
      } else {
        reasonEl.hidden = true;
      }
    }
  }

  function readPayloadFromUI() {
    const payload = {
      sub_speed_mode: subSpeedMode,
      tracker_archetype: selectedArchetypeId,
      effector_archetype: selectedEffectorId,
    };
    for (const [key, cfg] of Object.entries(GLOBAL_SLIDERS)) {
      payload[key] = cfg.parse(cfg.input.value);
    }

    const activeTrk = archetypeValues[selectedArchetypeId] || {};
    if (activeTrk.v_sprint_knots !== undefined) payload.tracker_v_sprint_knots = activeTrk.v_sprint_knots;
    if (activeTrk.v_track_knots !== undefined) payload.tracker_v_track_knots = activeTrk.v_track_knots;
    if (activeTrk.r_track_km !== undefined) payload.tracker_r_track_km = activeTrk.r_track_km;
    if (activeTrk.r_comms_km !== undefined) payload.tracker_r_comms_km = activeTrk.r_comms_km;
    if (activeTrk.standby_offset_km !== undefined) payload.tracker_standby_offset_km = activeTrk.standby_offset_km;

    const activeEff = effectorValues[selectedEffectorId] || {};
    if (activeEff.delivery_offset_km !== undefined) payload.effector_delivery_offset_km = activeEff.delivery_offset_km;
    if (activeEff.r_launch_km !== undefined) payload.effector_r_launch_km = activeEff.r_launch_km;
    if (activeEff.r_engage_km !== undefined) payload.effector_r_engage_km = activeEff.r_engage_km;
    if (activeEff.v_weapon_knots !== undefined) payload.effector_v_weapon_knots = activeEff.v_weapon_knots;
    if (activeEff.t_kill_min !== undefined) payload.effector_t_kill_min = activeEff.t_kill_min;
    if (activeEff.p_eff !== undefined) payload.effector_p_eff = activeEff.p_eff;
    if (activeEff.r_loiter_km !== undefined) payload.effector_r_loiter_km = activeEff.r_loiter_km;
    if (activeEff.v_loiter_knots !== undefined) payload.effector_v_loiter_knots = activeEff.v_loiter_knots;
    if (activeEff.r_comms_km !== undefined) payload.effector_r_comms_km = activeEff.r_comms_km;

    return payload;
  }

  function applySchemaDefaults(schema) {
    defaultSchema = schema;
    subSpeedMode = "quiet";
    selectedArchetypeId = schema.default_archetype || "usv";
    selectedEffectorId = schema.default_effector || "torpedo";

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
    buildEffectorAccordions(schema);
    updateGlobalLabels();
  }

  function renderOutputs(result) {
    const tr = result.tracking;
    const eff = result.effector;

    // Header Pills
    const psi = result.timeline.sub_exit_heading_deg || 0;
    const psiStr = psi === 0 ? "" : ` · ψ ${psi > 0 ? "+" : ""}${psi.toFixed(0)}°`;
    $("header-speed-tag").textContent =
      result.sub_speed_mode === "sprint"
        ? `SPRINT · ${result.v_sub_knots.toFixed(1)} kt (${result.acoustic_multiplier.toFixed(2)}×)${psiStr}`
        : `QUIET · ${result.v_sub_knots.toFixed(1)} kt (${result.acoustic_multiplier.toFixed(2)}×)${psiStr}`;

    const hPill = $("header-handoff-pill");
    const hDot = $("header-handoff-dot");
    hPill.className = `layer-pill handoff-pill ${tr.handoff_pass ? "pass" : "fail"}`;
    hDot.className = `pill-dot ${tr.handoff_pass ? "dot-pass" : "dot-fail"}`;
    $("header-handoff-text").textContent = tr.handoff_pass
      ? tr.post_exit_reacq
        ? `PASS · POST-EXIT (+${(tr.handoff_margin_s / 60).toFixed(1)}m)`
        : `PASS (+${(tr.handoff_margin_s / 60).toFixed(1)}m)`
      : tr.handoff_status.replace("FAIL_", "FAIL · ").replace(/_/g, " ");

    const oPill = $("header-outcome-pill");
    const oDot = $("header-outcome-dot");
    oPill.className = `layer-pill outcome-pill ${eff.outcome.engaged ? "engaged" : "failed"}`;
    oDot.className = `pill-dot ${eff.outcome.engaged ? "dot-engaged" : "dot-fail"}`;
    $("header-outcome-text").textContent = eff.outcome.engaged
      ? `NEUTRALIZED (+${(eff.engagement_band.t_neutralized_s / 60).toFixed(1)}m)`
      : eff.outcome.status.replace(/_/g, " ");

    // Persistent Status Strip
    $("strip-handoff").className = `status-strip-item ${tr.handoff_pass ? "pass" : "fail"}`;
    $("strip-handoff-val").textContent = tr.handoff_pass
      ? tr.post_exit_reacq
        ? "PASS (POST)"
        : "PASS"
      : "FAIL";
    $("strip-outcome").className = `status-strip-item ${eff.outcome.engaged ? "engaged" : "fail"}`;
    $("strip-outcome-val").textContent = eff.outcome.engaged ? "NEUTRALIZED" : "NO KILL";
    $("strip-texp-val").textContent = result.has_coverage_gap
      ? "0m (GAP)"
      : formatHeroTime(result.timeline.t_exp_s);

    // Sync Feasibility Accordions
    syncAccordionStates(tr.archetype_feasibility);
    syncEffectorStates(eff.effector_feasibility);

    // Outputs Tab — Hero KPIs
    const hCard = $("kpi-handoff-card");
    hCard.className = `hero-kpi kpi-handoff ${tr.handoff_pass ? "pass" : "fail"}`;
    $("out-handoff-status").textContent = tr.handoff_pass
      ? tr.post_exit_reacq
        ? "PASS (RE-ACQ)"
        : "PASS"
      : "FAIL";
    $("out-handoff-sub").textContent = tr.handoff_pass
      ? `t_h ${formatHeroTime(tr.t_handoff_s)} ≤ t_max ${formatHeroTime(tr.t_max_handoff_s)}`
      : tr.handoff_status.replace("FAIL_", "").replace(/_/g, " ");

    const oCard = $("kpi-outcome-card");
    oCard.className = `hero-kpi kpi-outcome ${eff.outcome.engaged ? "engaged" : "fail"}`;
    $("out-effector-status").textContent = eff.outcome.engaged ? "NEUTRALIZED" : "FAILED";
    $("out-effector-sub").textContent = eff.outcome.engaged
      ? `t_neut +${(eff.engagement_band.t_neutralized_s / 60).toFixed(1)}m · vs ${result.v_evade_knots.toFixed(0)} kt evade`
      : eff.outcome.status.replace(/_/g, " ");

    // Phase 1c.1 Derived Band, Dwell & P_eff Telemetry
    $("out-band-depth").textContent = eff.engagement_band.active
      ? `${eff.engagement_band.band_depth_km.toFixed(2)} km`
      : "—";
    $("out-dwell-metric").textContent = `${(eff.outcome.t_in_zone_s / 60).toFixed(1)}m / ${(eff.t_kill_s / 60).toFixed(1)}m (${eff.outcome.dwell_pass ? "OK" : "SHORT"})`;
    $("out-band-bounds").textContent = eff.engagement_band.active
      ? `${eff.engagement_band.y_start_km.toFixed(1)} → ${eff.engagement_band.y_end_km.toFixed(1)} km`
      : "Inactive";
    $("out-p-eff").textContent = `${(eff.outcome.p_eff_effective * 100).toFixed(1)}%${
      eff.outcome.aou_basket_factor < 0.99
        ? ` (nom ${(eff.outcome.p_eff_nominal * 100).toFixed(0)}%)`
        : ""
    }`;
    $("out-expected-shots").textContent = eff.outcome.expected_shots
      ? `${eff.outcome.expected_shots.toFixed(2)} (N₉₀: ${eff.outcome.shots_for_90pct})`
      : "—";
    $("out-effector-env").textContent =
      eff.mode === "loitering_field"
        ? eff.loiter_sizing_summary
        : `${eff.launch_distance_km.toFixed(1)} / ${eff.max_envelope_km.toFixed(1)} km`;

    // Even Re-Spacing metric
    if (eff.loiter_initial_spacing_km && eff.loiter_respaced_spacing_km) {
      $("out-respace-metric").textContent = `${eff.loiter_initial_spacing_km.toFixed(1)} → ${eff.loiter_respaced_spacing_km.toFixed(1)} km`;
    } else if (tr.uuv_initial_spacing_km && tr.uuv_respaced_spacing_km) {
      $("out-respace-metric").textContent = `${tr.uuv_initial_spacing_km.toFixed(1)} → ${tr.uuv_respaced_spacing_km.toFixed(1)} km`;
    } else {
      $("out-respace-metric").textContent = `N/A (t_rec ${(eff.t_recover_s / 60).toFixed(0)}m)`;
    }

    // Behind-Picket Tracking Telemetry
    $("out-sizing-summary").textContent = tr.calculated_sizing_summary;
    $("out-opt-spacing").textContent =
      tr.optimal_lateral_spacing_km > 0 ? `${tr.optimal_lateral_spacing_km.toFixed(1)} km` : "Infeasible";
    $("out-aou-handoff").textContent = result.has_coverage_gap
      ? "Unbounded"
      : `${tr.r_aou_at_handoff_km.toFixed(1)} km`;
    $("out-r-track").textContent = `${tr.r_track_eff_km.toFixed(1)} km (${tr.sensor_type})`;
    $("out-t-handoff").textContent = result.has_coverage_gap
      ? "—"
      : `${formatHeroTime(tr.t_handoff_s)} / ${formatHeroTime(tr.t_max_handoff_s)}`;

    const commsEl = $("out-comms-status");
    if (commsEl) {
      if (tr.uuv_comms_linked !== null) {
        commsEl.textContent = tr.uuv_comms_linked
          ? `UUV LINKED (R ${tr.r_comms_km.toFixed(0)} km)`
          : `UUV SURF/±${result.inputs.heading_uncertainty_deg.toFixed(0)}°`;
      } else if (eff.loiter_comms_linked !== null) {
        commsEl.textContent = eff.loiter_comms_linked
          ? `LOIT LINKED (R ${eff.r_comms_km.toFixed(0)} km)`
          : `LOIT UNCOUPLED (±${result.inputs.heading_uncertainty_deg.toFixed(0)}°)`;
      } else {
        commsEl.textContent = `Direct C2 (ψ ${psi > 0 ? "+" : ""}${psi.toFixed(0)}°)`;
      }
    }

    const s2Note = $("out-stage2-note");
    if (tr.stage2_note) {
      s2Note.textContent = tr.stage2_note;
      s2Note.hidden = false;
    } else {
      s2Note.hidden = true;
    }

    // Passive Barrier Telemetry
    $("out-t-exp").textContent = result.has_coverage_gap
      ? "0m (GAP)"
      : formatHeroTime(result.timeline.t_exp_s);
    $("out-delta-x").textContent = `${result.delta_x_min_km.toFixed(2)} km`;
    $("out-r-eff").textContent = `${result.r_nom_km.toFixed(1)} / ${result.r_eff_km.toFixed(1)} km`;
    $("out-spacing").textContent = `${result.d_km.toFixed(1)} km (${result.d_over_r_eff.toFixed(2)}×)`;
    $("out-corridor-nodes").textContent = `${result.equivalent_corridor_nodes} nodes (W=${result.inputs.corridor_width_km} km)`;
    const totalArrayKm = result.total_corridor_array_length_m / 1000;
    $("out-total-array").textContent = `${Math.round(result.total_corridor_array_length_m).toLocaleString("en-US")} m (${totalArrayKm.toFixed(2)} km)`;

    // Combined Warnings Stack
    const allWarnings = [...(result.warnings || []), ...(tr.warnings || []), ...(eff.warnings || [])];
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

    // Sync Timeline & Canvas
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

  for (const cfg of Object.values(GLOBAL_SLIDERS)) {
    cfg.input.addEventListener("input", scheduleEvaluation);
  }

  // [ASM-030] One-click random post-exit heading sampler within [-Δψ, +Δψ]
  const btnRandHeading = $("btn-randomize-heading");
  if (btnRandHeading) {
    btnRandHeading.addEventListener("click", () => {
      const delta = Math.max(0, Number(GLOBAL_SLIDERS.heading_uncertainty_deg.input.value));
      const sampled = delta > 0 ? Math.round((Math.random() * 2 - 1) * delta) : 0;
      GLOBAL_SLIDERS.sub_exit_heading_deg.input.value = String(sampled);
      updateGlobalLabels();
      evaluateCurrentInputs();
    });
  }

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

  $("btn-zoom-in").addEventListener("click", () => renderer.zoomBy(1.22));
  $("btn-zoom-out").addEventListener("click", () => renderer.zoomBy(1 / 1.22));
  $("btn-fit-view").addEventListener("click", () => renderer.fitCorridor());
  $("toggle-rnom").addEventListener("change", (e) => renderer.setShowRNom(e.target.checked));
  $("toggle-stage1b-overlay").addEventListener("change", (e) => {
    showStage1bOverlay = e.target.checked;
    renderer.render();
  });
  $("toggle-phase1c-overlay").addEventListener("change", (e) => {
    showPhase1cOverlay = e.target.checked;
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
