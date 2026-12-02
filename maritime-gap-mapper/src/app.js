/* Maritime Gap & Blockade Mapper — Progressive UI State & Orchestrator */

(function () {
  "use strict";

  const NM_TO_KM = 1.852;

  const PRESETS = {
    nato_vs_russia: {
      id: "nato_vs_russia",
      label: "NATO vs. Russia",
      targets: ["RUS"],
      allies: [],
      blockaders: [
        "USA", "CAN", "GBR", "FRA", "DEU", "ITA", "ESP", "PRT", "NOR", "DNK",
        "GRL", "ISL", "NLD", "BEL", "POL", "EST", "LVA", "LTU", "FIN", "SWE",
        "GRC", "TUR", "ROU", "BGR", "HRV", "ALB", "MNE", "SVN",
      ],
      mrbmTargetKm: 1500,
      mrbmBlockaderKm: 0,
      containmentDomain: "all_domain",
    },
    western_vs_china: {
      id: "western_vs_china",
      label: "Western vs. China",
      targets: ["CHN"],
      allies: [],
      blockaders: ["USA", "JPN", "KOR", "TWN", "PHL", "AUS", "GBR", "CAN", "NZL"],
      mrbmTargetKm: 1500,
      mrbmBlockaderKm: 0,
      containmentDomain: "all_domain",
    },
    western_vs_brics: {
      id: "western_vs_brics",
      label: "Western vs. BRICS",
      targets: ["BRA", "RUS", "IND", "CHN", "ZAF"],
      allies: [],
      blockaders: [
        "USA", "CAN", "GBR", "FRA", "DEU", "ITA", "JPN", "AUS", "KOR",
        "NOR", "ESP", "PRT", "GRL", "ISL", "TUR", "PHL",
      ],
      mrbmTargetKm: 1500,
      mrbmBlockaderKm: 0,
      containmentDomain: "all_domain",
    },
    western_vs_crink: {
      id: "western_vs_crink",
      label: "Western vs. CRINK",
      targets: ["CHN", "RUS", "IRN", "PRK"],
      allies: [],
      blockaders: [
        "USA", "CAN", "GBR", "FRA", "DEU", "ITA", "JPN", "KOR", "AUS",
        "NOR", "TUR", "GRL", "ISL", "PHL", "TWN", "GBR",
      ],
      mrbmTargetKm: 1500,
      mrbmBlockaderKm: 0,
      containmentDomain: "all_domain",
    },
    us_vs_canada: {
      id: "us_vs_canada",
      label: "US vs. Canada",
      targets: ["CAN"],
      allies: [],
      blockaders: ["USA"],
      mrbmTargetKm: 0,
      mrbmBlockaderKm: 1500,
      containmentDomain: "all_domain",
    },
  };

  // Application State
  const state = {
    meta: null,
    roles: new Map(), // iso3 -> 'target' | 'ally' | 'blockader'
    activeBrush: "target",
    presetId: "",
    mrbmTargetKm: 0,
    mrbmBlockaderKm: 1500,
    containmentDomain: "all_domain", // 'all_domain' | 'surface_denial'
    extendMrbmToAllies: false,
    neutralPolicy: "permissive",     // 'permissive' | 'strict_12nm'
    hardenedChokepoints: false,
    includeOverseas: false,
    unit: "nm",                      // 'nm' | 'km'
    projection: "2d",                // '2d' | '3d'
    theme: "light",                  // 'light' | 'dark'
    drawerOpen: true,
    activeTab: "gaps",
    layers: {
      barriers: true,
      missileRings: true,
      countryShading: true,
      distanceLabels: true,
    },
    result: null,
    isSolving: false,
    solveSeq: 0,
  };

  let renderer = null;
  let worker = null;
  let useInlineSolver = false;
  let solveDebounceTimer = null;
  let toastTimer = null;
  let popoverIso = null;

  // Helpers
  const $ = (id) => document.getElementById(id);

  async function decompressBase64Zlib(b64) {
    const binStr = atob(b64);
    const len = binStr.length;
    const bytes = new Uint8Array(len);
    for (let i = 0; i < len; i++) bytes[i] = binStr.charCodeAt(i);
    const ds = new DecompressionStream("deflate");
    const stream = new Blob([bytes]).stream().pipeThrough(ds);
    return await new Response(stream).arrayBuffer();
  }

  function showToast(msg) {
    const el = $("toast");
    el.textContent = msg;
    el.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove("show"), 2300);
  }

  function formatDist(nm, includeUnit = false) {
    const val = state.unit === "km" ? nm * NM_TO_KM : nm;
    const str = val >= 100
      ? Math.round(val).toLocaleString("en-US")
      : val.toFixed(1);
    return includeUnit ? `${str} ${state.unit}` : str;
  }

  function getRoleLists() {
    const targets = [];
    const targetAllies = [];
    const blockaders = [];
    for (const [iso, role] of state.roles.entries()) {
      if (role === "target") targets.push(iso);
      else if (role === "ally") targetAllies.push(iso);
      else if (role === "blockader") blockaders.push(iso);
    }
    return { targets, targetAllies, blockaders };
  }

  function buildScenarioId() {
    const { targets, targetAllies, blockaders } = getRoleLists();
    if (state.presetId) {
      return `${state.presetId}_${state.containmentDomain}_mrbm${state.mrbmTargetKm}`;
    }
    const tTag = targets.length > 0 ? targets.slice(0, 3).join("-") : "none";
    const modeTag = blockaders.length > 0
      ? state.containmentDomain
      : (targetAllies.length > 0 ? "coalition" : "isolationist");
    return `${tTag}_${modeTag}_mrbm${state.mrbmTargetKm}`;
  }

  function getScenarioLabel() {
    if (state.presetId && PRESETS[state.presetId]) return PRESETS[state.presetId].label;
    const { targets, targetAllies, blockaders } = getRoleLists();
    if (targets.length === 0) return "No Target";
    const cMap = new Map(state.meta.countries.map((c) => [c.iso3, c.name]));
    if (targets.length === 1 && targetAllies.length === 0 && blockaders.length === 0) {
      return cMap.get(targets[0]) || targets[0];
    }
    const tStr = targets.length <= 2
      ? targets.map((i) => cMap.get(i) || i).join(" + ")
      : `${targets.length} Targets`;
    if (blockaders.length > 0) {
      const bStr = blockaders.length === 1 ? (cMap.get(blockaders[0]) || blockaders[0]) : `${blockaders.length} Blockaders`;
      return `${bStr} vs. ${tStr}`;
    }
    return tStr;
  }

  function buildExportJSON() {
    const { targets, targetAllies, blockaders } = getRoleLists();
    const res = state.result || {
      totals_nm: {
        naval_total_nm: 0,
        naval_chokepoint_nm: 0,
        naval_open_ocean_cordon_nm: 0,
        land_denied_coverage_nm: 0,
      },
      gaps: [],
    };
    return {
      scenario_id: buildScenarioId(),
      containment_domain: blockaders.length > 0 ? state.containmentDomain : "all_domain",
      targets,
      target_allies: targetAllies,
      blockaders,
      mrbm_target_km: state.mrbmTargetKm,
      mrbm_blockader_km: (blockaders.length > 0 && state.containmentDomain === "surface_denial")
        ? state.mrbmBlockaderKm
        : 0,
      totals_nm: res.totals_nm,
      gaps: res.gaps.map((g) => ({
        gap_id: g.gap_id,
        label: g.label,
        type: g.type,
        length_nm: g.length_nm,
        anchor_a: g.anchor_a,
        anchor_b: g.anchor_b,
        geometry: g.geometry,
      })),
    };
  }

  function triggerSolve(immediate = false) {
    clearTimeout(solveDebounceTimer);
    const run = () => {
      const { targets, targetAllies, blockaders } = getRoleLists();
      const seq = ++state.solveSeq;
      state.isSolving = true;
      $("hero-card").classList.add("hero-card-loading");

      const payload = {
        targets,
        targetAllies,
        blockaders,
        mrbmTargetKm: state.mrbmTargetKm,
        mrbmBlockaderKm: state.mrbmBlockaderKm,
        containmentDomain: blockaders.length > 0 ? state.containmentDomain : "all_domain",
        extendMrbmToAllies: state.extendMrbmToAllies,
        neutralPolicy: state.neutralPolicy,
        hardenedChokepoints: state.hardenedChokepoints,
        includeOverseas: state.includeOverseas,
      };

      if (useInlineSolver) {
        setTimeout(() => {
          const result = window.__MGM_INLINE_SOLVER__.solve(payload);
          onSolveResult(seq, result);
        }, 0);
      } else if (worker) {
        worker.postMessage({ type: "solve", seq, payload });
      }
    };

    if (immediate) run();
    else solveDebounceTimer = setTimeout(run, 55);
  }

  function onSolveResult(seq, result) {
    if (seq !== state.solveSeq) return; // Discard stale superseded solve
    state.isSolving = false;
    state.result = result;
    $("hero-card").classList.remove("hero-card-loading");
    syncUI();
    renderer.updateState(state);
    if (window.__MGM_SOLVE_RESOLVER__) {
      const fn = window.__MGM_SOLVE_RESOLVER__;
      window.__MGM_SOLVE_RESOLVER__ = null;
      fn(result);
    }
  }

  function syncUI() {
    const { targets, targetAllies, blockaders } = getRoleLists();
    const res = state.result;

    // 1. Progressive Disclosure Panels (Hidden until relevant!)
    const hasAllies = targetAllies.length > 0;
    const hasBlockaders = blockaders.length > 0;
    const isSurfaceDenial = hasBlockaders && state.containmentDomain === "surface_denial";

    $("ally-controls-panel").classList.toggle("visible", hasAllies);
    $("blockader-controls-panel").classList.toggle("visible", hasBlockaders);
    $("blockader-range-block").style.display = isSurfaceDenial ? "flex" : "none";

    // Sync containment domain segmented buttons
    $("domain-all").classList.toggle("active", state.containmentDomain === "all_domain");
    $("domain-surface").classList.toggle("active", state.containmentDomain === "surface_denial");

    // Sync neutral policy buttons
    $("policy-permissive").classList.toggle("active", state.neutralPolicy === "permissive");
    $("policy-strict").classList.toggle("active", state.neutralPolicy === "strict_12nm");

    // Sync legend contested zone visibility
    $("legend-contested").style.display = (isSurfaceDenial && state.mrbmTargetKm > 0 && state.mrbmBlockaderKm > 0)
      ? "inline-flex"
      : "none";

    // 2. Hero Telemetry Card
    $("hero-scenario-tag").textContent = getScenarioLabel();
    const emptyEl = $("hero-empty");
    const metricEl = $("hero-metric-row");
    const splitsEl = $("hero-splits");

    if (targets.length === 0) {
      emptyEl.style.display = "block";
      metricEl.style.display = "none";
      splitsEl.style.display = "none";
    } else {
      emptyEl.style.display = "none";
      metricEl.style.display = "flex";

      if (res && res.isLandlocked) {
        $("hero-value").innerHTML = `0<span class="hero-value-unit">${state.unit}</span>`;
        $("hero-status-pill").innerHTML = `<span class="status-pill landlocked">Landlocked · 0 ${state.unit}</span>`;
        splitsEl.style.display = "none";
      } else {
        const totals = res ? res.totals_nm : {
          naval_total_nm: 0,
          naval_chokepoint_nm: 0,
          naval_open_ocean_cordon_nm: 0,
          land_denied_coverage_nm: 0,
        };
        $("hero-value").innerHTML = `${formatDist(totals.naval_total_nm)}<span class="hero-value-unit">${state.unit}</span>`;
        const gapCount = res ? res.gaps.length : 0;
        const msStr = res ? `${res.solveMs} ms` : "";
        $("hero-status-pill").innerHTML = `<span class="status-pill tabular">${gapCount} ${gapCount === 1 ? "gap" : "gaps"}${msStr ? " · " + msStr : ""}</span>`;

        splitsEl.style.display = "flex";
        $("split-choke").textContent = formatDist(totals.naval_chokepoint_nm, true);
        $("split-cordon").textContent = formatDist(totals.naval_open_ocean_cordon_nm, true);

        const showDenied = isSurfaceDenial || totals.land_denied_coverage_nm > 0;
        $("split-denied-wrap").style.display = showDenied ? "flex" : "none";
        $("split-denied").textContent = formatDist(totals.land_denied_coverage_nm, true);
      }
    }

    // 3. Standoff Quick-Pills & Slider Readouts
    $("target-mrbm-readout").textContent = `${state.mrbmTargetKm.toLocaleString()} km`;
    $("target-mrbm-slider").value = state.mrbmTargetKm;
    document.querySelectorAll("#target-mrbm-pills .range-pill").forEach((btn) => {
      btn.classList.toggle("active", Number(btn.dataset.km) === state.mrbmTargetKm);
    });

    $("blockader-mrbm-readout").textContent = `${state.mrbmBlockaderKm.toLocaleString()} km`;
    $("blockader-mrbm-slider").value = state.mrbmBlockaderKm;
    document.querySelectorAll("#blockader-mrbm-pills .range-pill").forEach((btn) => {
      btn.classList.toggle("active", Number(btn.dataset.km) === state.mrbmBlockaderKm);
    });

    // 4. Tab 1 — Gaps Table (Longest to Shortest)
    const gaps = res ? res.gaps : [];
    $("gaps-count-badge").textContent = gaps.length;
    const tbody = $("gaps-tbody");
    if (targets.length === 0) {
      $("gaps-table-wrap").style.display = "none";
      $("gaps-empty-msg").style.display = "block";
      $("gaps-empty-msg").textContent = "Click any country on the map or choose a preset to calculate containment gaps.";
    } else if (res && res.isLandlocked) {
      $("gaps-table-wrap").style.display = "none";
      $("gaps-empty-msg").style.display = "block";
      $("gaps-empty-msg").textContent = "Selected territory is landlocked — 0 nm maritime barrier required.";
    } else if (gaps.length === 0) {
      $("gaps-table-wrap").style.display = "none";
      $("gaps-empty-msg").style.display = "block";
      $("gaps-empty-msg").textContent = isSurfaceDenial
        ? "100% of target maritime exits are denied by Blockader land-based missile coverage (0 nm naval barrier)."
        : "No open maritime gaps detected.";
    } else {
      $("gaps-table-wrap").style.display = "block";
      $("gaps-empty-msg").style.display = "none";
      $("gaps-unit-th").textContent = `Length (${state.unit})`;
      tbody.innerHTML = gaps.map((g) => {
        const isCordon = g.type === "open_ocean_cordon";
        const typeLabel = isCordon ? "Cordon" : "Chokepoint";
        const typeClass = isCordon ? "cordon" : "choke";
        const anchors = `${g.anchor_a.iso3} ↔ ${g.anchor_b.iso3}`;
        const selClass = renderer && renderer.selectedGapId === g.gap_id ? " selected" : "";
        return `<tr class="gap-row${selClass}" data-gap-id="${g.gap_id}">
          <td>
            <div class="gap-name-cell">
              <span>${escapeHtml(g.label)}</span>
              <span class="gap-anchors-sub tabular">${escapeHtml(anchors)}</span>
            </div>
          </td>
          <td><span class="gap-type-pill ${typeClass}">${typeLabel}</span></td>
          <td class="gap-len-cell tabular">${formatDist(g.length_nm)}</td>
        </tr>`;
      }).join("");

      tbody.querySelectorAll(".gap-row").forEach((tr) => {
        tr.addEventListener("click", () => {
          const gid = tr.dataset.gapId;
          const gap = gaps.find((g) => g.gap_id === gid);
          if (!gap) return;
          const targetZoom = gap.length_nm > 1200 ? 1.8 : (gap.length_nm > 300 ? 2.8 : 4.2);
          renderer.flyToLonLat(gap.midpoint[0], gap.midpoint[1], targetZoom, gid);
          tbody.querySelectorAll(".gap-row").forEach((r) => r.classList.toggle("selected", r === tr));
        });
      });
    }

    // 5. Tab 2 — Active Country Roster Chips
    const cMap = new Map(state.meta.countries.map((c) => [c.iso3, c.name]));
    const rosterEl = $("roster-chips");
    if (state.roles.size === 0) {
      rosterEl.innerHTML = `<span class="hint-caption">No countries painted yet.</span>`;
    } else {
      const order = { target: 0, ally: 1, blockader: 2 };
      const entries = Array.from(state.roles.entries()).sort((a, b) => order[a[1]] - order[b[1]]);
      rosterEl.innerHTML = entries.map(([iso, role]) => {
        const nm = cMap.get(iso) || iso;
        return `<span class="country-chip" data-iso="${iso}">
          <span class="role-dot ${role}"></span>
          <span>${escapeHtml(nm)}</span>
          <button type="button" title="Remove" data-remove-iso="${iso}">&times;</button>
        </span>`;
      }).join("");
      rosterEl.querySelectorAll("button[data-remove-iso]").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.roles.delete(btn.dataset.removeIso);
          state.presetId = "";
          $("preset-select").value = "";
          triggerSolve(true);
        });
      });
    }

    // Brush cursor
    $("map-canvas").classList.toggle("brush-active", state.activeBrush !== "target");
  }

  function escapeHtml(s) {
    return String(s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function setCountryRole(iso3, role) {
    state.presetId = "";
    $("preset-select").value = "";
    if (!role || role === "neutral") {
      state.roles.delete(iso3);
    } else {
      state.roles.set(iso3, role);
    }
    triggerSolve(true);
  }

  function handleMapClick(country, ev) {
    hidePopover();
    if (!country) return;
    const iso = country.iso3;

    if (state.activeBrush === "target") {
      if (ev.shiftKey) {
        // Level 2 — Seamless Multi-Country Target Coalition
        state.presetId = "";
        $("preset-select").value = "";
        if (state.roles.get(iso) === "target") state.roles.delete(iso);
        else state.roles.set(iso, "target");
        triggerSolve(true);
      } else {
        // Level 1 — Instant Isolationist (click country -> becomes Target; keep Blockaders/Allies if painted via preset/brush)
        const existingRole = state.roles.get(iso);
        if (existingRole && state.roles.size > 1) {
          // Clicking an already-painted country in a multi-role scenario opens quick role popover
          showPopover(country, ev.clientX, ev.clientY);
          return;
        }
        state.presetId = "";
        $("preset-select").value = "";
        // Replace existing targets with clicked country
        for (const [k, r] of Array.from(state.roles.entries())) {
          if (r === "target") state.roles.delete(k);
        }
        state.roles.set(iso, "target");
        triggerSolve(true);
      }
    } else if (state.activeBrush === "neutral") {
      setCountryRole(iso, "neutral");
    } else {
      // Level 3 — Paint Ally or Blockader directly
      if (state.roles.get(iso) === state.activeBrush) {
        setCountryRole(iso, "neutral");
      } else {
        setCountryRole(iso, state.activeBrush);
      }
    }
  }

  function showPopover(country, x, y) {
    popoverIso = country.iso3;
    const pop = $("role-popover");
    $("popover-name").textContent = country.name;
    $("popover-iso").textContent = country.iso3;
    const cur = state.roles.get(country.iso3) || "neutral";
    pop.querySelectorAll(".popover-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.role === cur);
    });
    const px = Math.min(window.innerWidth - 220, Math.max(12, x + 10));
    const py = Math.min(window.innerHeight - 130, Math.max(60, y + 10));
    pop.style.left = px + "px";
    pop.style.top = py + "px";
    pop.classList.add("open");
  }

  function hidePopover() {
    popoverIso = null;
    $("role-popover").classList.remove("open");
  }

  function loadPreset(presetKey) {
    hidePopover();
    if (!presetKey || presetKey === "clear") {
      state.roles.clear();
      state.presetId = "";
      state.mrbmTargetKm = 0;
      state.mrbmBlockaderKm = 1500;
      state.containmentDomain = "all_domain";
      state.result = null;
      $("preset-select").value = "";
      renderer.selectedGapId = null;
      syncUI();
      renderer.updateState(state);
      return;
    }
    const p = PRESETS[presetKey];
    if (!p) return;
    state.roles.clear();
    const validIsos = new Set(state.meta.countries.map((c) => c.iso3));
    for (const iso of p.targets) if (validIsos.has(iso)) state.roles.set(iso, "target");
    for (const iso of p.allies) if (validIsos.has(iso)) state.roles.set(iso, "ally");
    for (const iso of p.blockaders) if (validIsos.has(iso)) state.roles.set(iso, "blockader");

    state.presetId = p.id;
    state.mrbmTargetKm = p.mrbmTargetKm;
    state.mrbmBlockaderKm = p.mrbmBlockaderKm || 1500;
    state.containmentDomain = p.containmentDomain || "all_domain";
    renderer.selectedGapId = null;
    triggerSolve(true);
  }

  function setupSearch() {
    const input = $("country-search");
    const drop = $("search-dropdown");
    let matches = [];
    let activeIdx = 0;

    const renderDrop = (q) => {
      const term = q.trim().toLowerCase();
      if (!term) {
        drop.classList.remove("open");
        return;
      }
      matches = state.meta.countries
        .filter((c) => c.name.toLowerCase().includes(term) || c.iso3.toLowerCase().includes(term))
        .sort((a, b) => {
          const aStart = a.name.toLowerCase().startsWith(term) || a.iso3.toLowerCase() === term ? 0 : 1;
          const bStart = b.name.toLowerCase().startsWith(term) || b.iso3.toLowerCase() === term ? 0 : 1;
          return aStart - bStart || a.name.localeCompare(b.name);
        })
        .slice(0, 10);

      activeIdx = 0;
      if (matches.length === 0) {
        drop.classList.remove("open");
        return;
      }
      drop.innerHTML = matches.map((c, idx) => {
        const role = state.roles.get(c.iso3) || "neutral";
        return `<div class="search-item${idx === 0 ? " active" : ""}" data-iso="${c.iso3}">
          <span>${escapeHtml(c.name)}</span>
          <span class="search-item-meta tabular">
            ${c.ll ? "Landlocked · " : ""}${c.iso3}
            <span class="role-dot ${role}"></span>
          </span>
        </div>`;
      }).join("");
      drop.classList.add("open");

      drop.querySelectorAll(".search-item").forEach((el) => {
        el.addEventListener("mousedown", (e) => {
          e.preventDefault();
          selectSearchCountry(el.dataset.iso);
        });
      });
    };

    const selectSearchCountry = (iso) => {
      const c = state.meta.countries.find((x) => x.iso3 === iso);
      if (!c) return;
      input.value = "";
      drop.classList.remove("open");
      state.presetId = "";
      $("preset-select").value = "";
      const roleToSet = state.activeBrush === "neutral" ? "target" : state.activeBrush;
      state.roles.set(iso, roleToSet);
      triggerSolve(true);
      renderer.flyToLonLat(c.cen[0], c.cen[1], 2.1);
    };

    input.addEventListener("input", () => renderDrop(input.value));
    input.addEventListener("blur", () => setTimeout(() => drop.classList.remove("open"), 150));
    input.addEventListener("keydown", (e) => {
      if (!drop.classList.contains("open")) return;
      if (e.key === "ArrowDown") {
        e.preventDefault();
        activeIdx = Math.min(matches.length - 1, activeIdx + 1);
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        activeIdx = Math.max(0, activeIdx - 1);
      } else if (e.key === "Enter" && matches[activeIdx]) {
        e.preventDefault();
        selectSearchCountry(matches[activeIdx].iso3);
        return;
      } else if (e.key === "Escape") {
        drop.classList.remove("open");
        return;
      }
      drop.querySelectorAll(".search-item").forEach((el, idx) => {
        el.classList.toggle("active", idx === activeIdx);
      });
    });
  }

  function buildSummaryForSnapshot() {
    const res = state.result;
    const title = getScenarioLabel();
    if (!res || state.roles.size === 0) {
      return { title, heroValueText: "0 nm", subText: "No active target selected" };
    }
    if (res.isLandlocked) {
      return { title, heroValueText: `0 ${state.unit}`, subText: "Landlocked territory — no maritime exits" };
    }
    const t = res.totals_nm;
    const heroValueText = formatDist(t.naval_total_nm, true);
    let subText = `Chokepoints ${formatDist(t.naval_chokepoint_nm, true)} · Cordons ${formatDist(t.naval_open_ocean_cordon_nm, true)}`;
    if (t.land_denied_coverage_nm > 0) {
      subText += ` · Land-Denied ${formatDist(t.land_denied_coverage_nm, true)}`;
    }
    return { title, heroValueText, subText };
  }

  function downloadBlob(blob, filename) {
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function bindControls() {
    setupSearch();

    // Presets
    $("preset-select").addEventListener("change", (e) => loadPreset(e.target.value));

    // Projection 2D / 3D
    $("proj-2d").addEventListener("click", () => {
      state.projection = "2d";
      $("proj-2d").classList.add("active");
      $("proj-3d").classList.remove("active");
      renderer.setMode("2d");
    });
    $("proj-3d").addEventListener("click", () => {
      state.projection = "3d";
      $("proj-3d").classList.add("active");
      $("proj-2d").classList.remove("active");
      renderer.setMode("3d");
    });

    // Light / Dark Theme
    $("theme-toggle").addEventListener("click", () => {
      state.theme = state.theme === "light" ? "dark" : "light";
      document.documentElement.setAttribute("data-theme", state.theme);
      $("icon-sun").style.display = state.theme === "dark" ? "block" : "none";
      $("icon-moon").style.display = state.theme === "light" ? "block" : "none";
      renderer.setTheme(state.theme);
    });

    // Drawer Collapse / Expand
    const setDrawer = (open) => {
      state.drawerOpen = open;
      $("inspector-drawer").classList.toggle("collapsed", !open);
      document.body.classList.toggle("drawer-open", open);
      $("inspector-toggle-fab").style.opacity = open ? "0" : "1";
      $("inspector-toggle-fab").style.pointerEvents = open ? "none" : "auto";
      if (renderer) renderer.render();
    };
    $("drawer-close-btn").addEventListener("click", () => setDrawer(false));
    $("inspector-toggle-fab").addEventListener("click", () => setDrawer(true));
    setDrawer(true);

    // Inspector Tabs
    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const tab = btn.dataset.tab;
        state.activeTab = tab;
        document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b === btn));
        document.querySelectorAll(".tab-pane").forEach((p) => p.classList.toggle("active", p.id === `tab-${tab}`));
      });
    });

    // Unit Toggle (nm / km)
    $("unit-nm").addEventListener("click", () => {
      state.unit = "nm";
      $("unit-nm").classList.add("active");
      $("unit-km").classList.remove("active");
      syncUI();
      renderer.updateState(state);
    });
    $("unit-km").addEventListener("click", () => {
      state.unit = "km";
      $("unit-km").classList.add("active");
      $("unit-nm").classList.remove("active");
      syncUI();
      renderer.updateState(state);
    });

    // Target MRBM Quick-Pills & Expandable Fine-Tune Slider
    $("target-mrbm-readout-btn").addEventListener("click", () => {
      $("target-slider-wrap").classList.toggle("open");
    });
    document.querySelectorAll("#target-mrbm-pills .range-pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.mrbmTargetKm = Number(btn.dataset.km);
        syncUI();
        renderer.updateState(state);
        triggerSolve(true);
      });
    });
    $("target-mrbm-slider").addEventListener("input", (e) => {
      state.mrbmTargetKm = Number(e.target.value);
      syncUI();
      renderer.updateState(state);
      triggerSolve(false);
    });

    // Role Brush Selector
    document.querySelectorAll(".brush-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.activeBrush = btn.dataset.role;
        document.querySelectorAll(".brush-btn").forEach((b) => b.classList.toggle("active", b === btn));
        syncUI();
      });
    });

    // Contextual Role Popover buttons
    document.querySelectorAll("#role-popover .popover-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (popoverIso) setCountryRole(popoverIso, btn.dataset.role);
        hidePopover();
      });
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") hidePopover();
    });

    // Conditional Ally Controls
    $("toggle-extend-mrbm").addEventListener("change", (e) => {
      state.extendMrbmToAllies = e.target.checked;
      renderer.updateState(state);
      triggerSolve(true);
    });
    $("policy-permissive").addEventListener("click", () => {
      state.neutralPolicy = "permissive";
      syncUI();
      triggerSolve(true);
    });
    $("policy-strict").addEventListener("click", () => {
      state.neutralPolicy = "strict_12nm";
      syncUI();
      triggerSolve(true);
    });

    // Conditional Blockader Controls (Containment Domain & Blue Missile Range)
    $("domain-all").addEventListener("click", () => {
      state.containmentDomain = "all_domain";
      syncUI();
      renderer.updateState(state);
      triggerSolve(true);
    });
    $("domain-surface").addEventListener("click", () => {
      state.containmentDomain = "surface_denial";
      syncUI();
      renderer.updateState(state);
      triggerSolve(true);
    });
    document.querySelectorAll("#blockader-mrbm-pills .range-pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.mrbmBlockaderKm = Number(btn.dataset.km);
        syncUI();
        renderer.updateState(state);
        triggerSolve(true);
      });
    });
    $("blockader-mrbm-slider").addEventListener("input", (e) => {
      state.mrbmBlockaderKm = Number(e.target.value);
      syncUI();
      renderer.updateState(state);
      triggerSolve(false);
    });

    // Advanced Rules
    $("toggle-hardened").addEventListener("change", (e) => {
      state.hardenedChokepoints = e.target.checked;
      triggerSolve(true);
    });
    $("toggle-overseas").addEventListener("change", (e) => {
      state.includeOverseas = e.target.checked;
      renderer.updateState(state);
      triggerSolve(true);
    });

    // Layer Visibility Switches
    const bindLayer = (id, key) => {
      $(id).addEventListener("change", (e) => {
        state.layers[key] = e.target.checked;
        renderer.updateState(state);
      });
    };
    bindLayer("layer-barriers", "barriers");
    bindLayer("layer-rings", "missileRings");
    bindLayer("layer-shading", "countryShading");
    bindLayer("layer-labels", "distanceLabels");

    // Map Zoom Controls
    $("zoom-in").addEventListener("click", () => renderer.zoomBy(1.35));
    $("zoom-out").addEventListener("click", () => renderer.zoomBy(1 / 1.35));
    $("zoom-reset").addEventListener("click", () => renderer.resetView());

    // Exports
    $("btn-export-json").addEventListener("click", () => {
      const payload = buildExportJSON();
      const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
      downloadBlob(blob, `${payload.scenario_id}.json`);
      showToast(`Exported ${payload.scenario_id}.json`);
    });

    $("btn-copy-md").addEventListener("click", async () => {
      const data = buildExportJSON();
      const lines = [
        `### Maritime Containment Briefing: ${getScenarioLabel()}`,
        `- **Total Naval Barrier:** ${data.totals_nm.naval_total_nm.toFixed(1)} nm (Chokepoints: ${data.totals_nm.naval_chokepoint_nm.toFixed(1)} nm | Cordons: ${data.totals_nm.naval_open_ocean_cordon_nm.toFixed(1)} nm)`,
        `- **Target MRBM Standoff:** ${data.mrbm_target_km} km | **Domain:** ${data.containment_domain}`,
      ];
      if (data.totals_nm.land_denied_coverage_nm > 0) {
        lines.push(`- **Land-Denied Coverage:** ${data.totals_nm.land_denied_coverage_nm.toFixed(1)} nm (Blockader MRBM: ${data.mrbm_blockader_km} km)`);
      }
      lines.push("", "| Gap | Type | Anchors | Length (nm) |", "| :--- | :--- | :--- | ---: |");
      for (const g of data.gaps) {
        lines.push(`| ${g.label} | ${g.type} | ${g.anchor_a.iso3} - ${g.anchor_b.iso3} | ${g.length_nm.toFixed(1)} |`);
      }
      const text = lines.join("\n");
      try {
        await navigator.clipboard.writeText(text);
        showToast("Copied Markdown briefing table to clipboard");
      } catch {
        downloadBlob(new Blob([text], { type: "text/markdown" }), `${data.scenario_id}_briefing.md`);
        showToast("Downloaded Markdown briefing table");
      }
    });

    $("btn-copy-csv").addEventListener("click", async () => {
      const data = buildExportJSON();
      const rows = ["gap_id,label,type,length_nm,anchor_a_iso3,anchor_b_iso3"];
      for (const g of data.gaps) {
        rows.push(`${g.gap_id},"${g.label.replace(/"/g, '""')}",${g.type},${g.length_nm.toFixed(1)},${g.anchor_a.iso3},${g.anchor_b.iso3}`);
      }
      const csv = rows.join("\n");
      try {
        await navigator.clipboard.writeText(csv);
        showToast("Copied CSV gap table to clipboard");
      } catch {
        downloadBlob(new Blob([csv], { type: "text/csv" }), `${data.scenario_id}_gaps.csv`);
        showToast("Downloaded CSV gap table");
      }
    });

    $("btn-export-png").addEventListener("click", () => {
      const dataUrl = renderer.exportPNG(buildSummaryForSnapshot());
      const a = document.createElement("a");
      a.href = dataUrl;
      a.download = `${buildScenarioId()}.png`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      showToast("Saved high-resolution PNG snapshot");
    });

    $("btn-export-svg").addEventListener("click", () => {
      const svgStr = renderer.exportSVG(buildSummaryForSnapshot());
      downloadBlob(new Blob([svgStr], { type: "image/svg+xml" }), `${buildScenarioId()}.svg`);
      showToast("Saved vector SVG snapshot");
    });
  }

  async function initWorker(graphBuf, meta) {
    const workerSrcEl = $("mgm-worker-src");
    if (workerSrcEl && typeof Worker !== "undefined") {
      try {
        const blob = new Blob([workerSrcEl.textContent], { type: "application/javascript" });
        const url = URL.createObjectURL(blob);
        const w = new Worker(url);
        await new Promise((resolve, reject) => {
          const timeout = setTimeout(() => reject(new Error("Worker init timeout")), 4000);
          w.onmessage = (ev) => {
            if (ev.data && ev.data.type === "ready") {
              clearTimeout(timeout);
              resolve();
            } else if (ev.data && ev.data.type === "result") {
              onSolveResult(ev.data.seq, ev.data.result);
            }
          };
          w.onerror = (err) => { clearTimeout(timeout); reject(err); };
          w.postMessage({ type: "init", graphBuffer: graphBuf, meta });
        });
        worker = w;
        return;
      } catch (err) {
        console.warn("Web Worker unavailable, using inline solver fallback:", err);
      }
    }
    // Fallback: evaluate solver code inline
    if (!window.__MGM_INLINE_SOLVER__ && workerSrcEl) {
      (0, eval)(workerSrcEl.textContent);
    }
    useInlineSolver = true;
    window.__MGM_INLINE_SOLVER__.init(graphBuf, meta);
  }

  async function boot() {
    const metaBuf = await decompressBase64Zlib(window.__MGM_META_B64__);
    const metaStr = new TextDecoder().decode(metaBuf);
    state.meta = JSON.parse(metaStr);

    const graphBuf = await decompressBase64Zlib(window.__MGM_GRAPH_B64__);
    // Free huge base64 strings immediately after unpacking
    window.__MGM_META_B64__ = null;
    window.__MGM_GRAPH_B64__ = null;

    const tooltip = $("map-tooltip");
    renderer = new window.MapRenderer($("map-canvas"), state.meta, {
      onClick: handleMapClick,
      onContextMenu: (country, x, y) => showPopover(country, x, y),
      onHover: (country, x, y) => {
        if (!country) {
          tooltip.style.display = "none";
          return;
        }
        const role = state.roles.get(country.iso3);
        const badge = role ? ` · ${role.toUpperCase()}` : (country.ll ? " · Landlocked" : "");
        tooltip.textContent = `${country.name} (${country.iso3})${badge}`;
        tooltip.style.left = Math.min(window.innerWidth - 180, x + 14) + "px";
        tooltip.style.top = Math.max(10, y - 28) + "px";
        tooltip.style.display = "block";
      },
    });

    await initWorker(graphBuf, state.meta);
    bindControls();
    syncUI();
    renderer.updateState(state);

    // Programmatic API for Simulator Integration & Automated Verification
    window.__MGM_API__ = {
      state,
      loadPreset,
      getExportJSON: buildExportJSON,
      setScenarioAndWait: (opts) => new Promise((resolve) => {
        state.roles.clear();
        state.presetId = "";
        $("preset-select").value = "";
        for (const iso of (opts.targets || [])) state.roles.set(iso, "target");
        for (const iso of (opts.targetAllies || [])) state.roles.set(iso, "ally");
        for (const iso of (opts.blockaders || [])) state.roles.set(iso, "blockader");
        state.mrbmTargetKm = opts.mrbmTargetKm ?? 0;
        state.mrbmBlockaderKm = opts.mrbmBlockaderKm ?? 1500;
        state.containmentDomain = opts.containmentDomain ?? "all_domain";
        state.extendMrbmToAllies = !!opts.extendMrbmToAllies;
        state.neutralPolicy = opts.neutralPolicy ?? "permissive";
        state.hardenedChokepoints = !!opts.hardenedChokepoints;
        state.includeOverseas = !!opts.includeOverseas;
        window.__MGM_SOLVE_RESOLVER__ = resolve;
        syncUI();
        renderer.updateState(state);
        triggerSolve(true);
      }),
      setProjection: (mode) => {
        $(mode === "3d" ? "proj-3d" : "proj-2d").click();
      },
      setTheme: (th) => {
        if (state.theme !== th) $("theme-toggle").click();
      },
      setDrawerOpen: (open) => {
        if (open) $("inspector-toggle-fab").click();
        else $("drawer-close-btn").click();
      },
      setView: (lon, lat, zoom = 2.4) => {
        if (renderer.mode === "3d") {
          renderer.view3d.rotate = [-lon, -lat, 0];
          renderer.view3d.zoom = zoom;
          renderer.render();
        } else {
          renderer.flyToLonLat(lon, lat, zoom);
        }
      },
      isReady: true,
    };
  }

  window.addEventListener("DOMContentLoaded", () => {
    boot().catch((err) => {
      console.error("Maritime Gap Mapper boot error:", err);
      showToast("Initialization error — see console");
    });
  });
})();
