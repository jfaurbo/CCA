/**
 * Stage 1b Canonical 2-Sensor Water Bounding Box & Interactive Canvas Renderer.
 *
 * Features:
 * - Auto-fills available viewport and auto-fits tightly on load, resize, and geometry updates.
 * - Interactive hit-testing on every rendered element (picket sensors, submarine, trackers, AOU)
 *   so clicking any asset opens and highlights its matching controls in the side panel.
 * - Width-aware offset nameplates guaranteed never to cover moving vehicle icons.
 */

(function (global) {
  "use strict";

  class BarrierCanvasRenderer {
    constructor(canvas, viewportEl, tooltipEl, callbacks = {}) {
      this.canvas = canvas;
      this.ctx = canvas.getContext("2d");
      this.viewportEl = viewportEl;
      this.tooltipEl = tooltipEl;
      this.onZoomChange = callbacks.onZoomChange || (() => {});
      this.onElementClick = callbacks.onElementClick || (() => {});

      this.result = null;
      this.subState = null;
      this.animPhase = 0;
      this.selectedEntity = null; // e.g. "picket", "threat", "tracker"

      // View transform: screen = world * scale + offset
      this.scale = 6; // px per km
      this.baseFitScale = 6;
      this.offsetX = 400;
      this.offsetY = 40;
      this.hasAutoFitted = false;
      this.lastBoundsKey = null;

      // Display toggles
      this.showRNom = true;

      // Pointer / pan / click hit-testing state
      this.isDragging = false;
      this.dragMoved = false;
      this.dragStartX = 0;
      this.dragStartY = 0;
      this.dragOriginOffsetX = 0;
      this.dragOriginOffsetY = 0;
      this.hoveredTarget = null;
      this.hitTargets = []; // Rebuilt every render pass: { type, id, label, sublabel, x, y, r, priority }

      this.customLayerHooks = new Map();
      this.layers = [
        { id: "water_grid", visible: true, render: (ctx) => this._renderWaterGrid(ctx) },
        { id: "barrier_coverage", visible: true, render: (ctx) => this._renderBarrierCoverage(ctx) },
        { id: "worst_case_chord", visible: true, render: (ctx) => this._renderWorstCaseChord(ctx) },
        { id: "sensor_nodes", visible: true, render: (ctx) => this._renderSensorNodes(ctx) },
        { id: "stage1b_tracking_overlay", visible: true, render: () => {} },
        { id: "phase1c_effector_overlay", visible: true, render: () => {} },
        { id: "submarine_track", visible: true, render: (ctx) => this._renderSubmarineTrack(ctx) },
      ];

      this._bindEvents();
      this._resizeCanvas();
    }

    registerLayerHook(layerId, hookFn) {
      this.customLayerHooks.set(layerId, hookFn);
      this.render();
    }

    registerHitTarget(target) {
      this.hitTargets.push(target);
    }

    setSelectedEntity(entityType) {
      this.selectedEntity = entityType;
      this.render();
    }

    setShowRNom(show) {
      this.showRNom = Boolean(show);
      this.render();
    }

    setData(result, subState) {
      this.result = result;
      this.subState = subState;
      const b = this._computeWorldBounds(result);
      const boundsKey = `${b.minX.toFixed(0)}:${b.maxX.toFixed(0)}:${b.minY.toFixed(0)}:${b.maxY.toFixed(0)}`;
      if (!this.hasAutoFitted || boundsKey !== this.lastBoundsKey) {
        this.lastBoundsKey = boundsKey;
        this.fitCorridor();
        this.hasAutoFitted = true;
      } else {
        this.render();
      }
    }

    updateSubmarineState(subState, animPhase = 0) {
      this.subState = subState;
      this.animPhase = animPhase;
      this.render();
    }

    _computeWorldBounds(result) {
      if (!result) return { minX: -40, maxX: 40, minY: 0, maxY: 95 };
      const d = result.d_km;
      const rEff = result.r_eff_km;
      const D = result.inputs.transit_depth_km;
      const tl = result.timeline;

      let halfX = Math.max(d / 2 + rEff * 1.15, 28);
      let minY = Math.min(0, tl.y_start_km);
      let maxY = Math.max(D, tl.y_end_km);

      const allSources = [result.tracking, result.effector];
      for (const src of allSources) {
        if (!src) continue;
        for (const v of src.vehicles || []) {
          for (const wp of v.waypoints || []) {
            halfX = Math.max(halfX, Math.abs(wp.x_km) + Math.max(8, (v.r_bubble_km || 0) * 0.6));
            maxY = Math.max(maxY, wp.y_km + 6);
            minY = Math.min(minY, wp.y_km - 6);
          }
        }
        for (const fn of src.field_nodes || []) {
          halfX = Math.max(halfX, Math.abs(fn.x_km) + 6);
          maxY = Math.max(maxY, fn.y_km + 6);
        }
      }

      for (const pt of result.sub_trajectory || []) {
        halfX = Math.max(halfX, Math.abs(pt.x_km) + 12);
        maxY = Math.max(maxY, pt.y_km + 6);
        minY = Math.min(minY, pt.y_km - 6);
      }

      // Keep bounds tight and well-proportioned so map expands to fill screen
      halfX = Math.min(halfX, 110);
      return {
        minX: -halfX,
        maxX: halfX,
        minY,
        maxY,
      };
    }

    fitCorridor() {
      if (!this.result) return;
      const rect = this.viewportEl.getBoundingClientRect();
      if (rect.width <= 0 || rect.height <= 0) return;

      const b = this._computeWorldBounds(this.result);
      const worldW = Math.max(20, b.maxX - b.minX);
      const worldH = Math.max(20, b.maxY - b.minY);

      const padLeft = 44;
      const padRight = 26;
      const padTop = 34;
      const padBottom = 38;
      const usableW = Math.max(120, rect.width - padLeft - padRight);
      const usableH = Math.max(120, rect.height - padTop - padBottom);

      this.scale = Math.min(usableW / worldW, usableH / worldH);
      this.baseFitScale = this.scale;

      const midX = (b.minX + b.maxX) / 2;
      const midY = (b.minY + b.maxY) / 2;
      this.offsetX = padLeft + usableW / 2 - midX * this.scale;
      this.offsetY = padTop + usableH / 2 - midY * this.scale;

      this._emitZoom();
      this.render();
    }

    zoomBy(factor, anchorX = null, anchorY = null) {
      const rect = this.viewportEl.getBoundingClientRect();
      const cx = anchorX !== null ? anchorX : rect.width / 2;
      const cy = anchorY !== null ? anchorY : rect.height / 2;

      const worldX = (cx - this.offsetX) / this.scale;
      const worldY = (cy - this.offsetY) / this.scale;

      const minScale = Math.max(0.4, this.baseFitScale * 0.35);
      const maxScale = Math.max(60, this.baseFitScale * 14);
      const nextScale = Math.max(minScale, Math.min(maxScale, this.scale * factor));

      this.scale = nextScale;
      this.offsetX = cx - worldX * this.scale;
      this.offsetY = cy - worldY * this.scale;

      this._emitZoom();
      this.render();
    }

    worldToScreen(wx, wy) {
      return {
        x: wx * this.scale + this.offsetX,
        y: wy * this.scale + this.offsetY,
      };
    }

    screenToWorld(sx, sy) {
      return {
        x: (sx - this.offsetX) / this.scale,
        y: (sy - this.offsetY) / this.scale,
      };
    }

    _emitZoom() {
      const pct = this.baseFitScale > 0 ? Math.round((this.scale / this.baseFitScale) * 100) : 100;
      this.onZoomChange(pct);
    }

    _findHitTarget(sx, sy) {
      let best = null;
      let bestScore = Infinity;
      for (const t of this.hitTargets) {
        const dist = Math.hypot(sx - t.x, sy - t.y);
        if (dist <= t.r) {
          // Prefer higher priority targets (e.g. moving vehicle over background)
          const score = dist - (t.priority || 0) * 100;
          if (score < bestScore) {
            bestScore = score;
            best = t;
          }
        }
      }
      return best;
    }

    _bindEvents() {
      const ro = new ResizeObserver(() => {
        this._resizeCanvas();
        if (this.result) {
          this.fitCorridor();
          this.hasAutoFitted = true;
        }
      });
      ro.observe(this.viewportEl);

      this.viewportEl.addEventListener(
        "wheel",
        (e) => {
          e.preventDefault();
          const rect = this.viewportEl.getBoundingClientRect();
          const factor = e.deltaY < 0 ? 1.14 : 1 / 1.14;
          this.zoomBy(factor, e.clientX - rect.left, e.clientY - rect.top);
        },
        { passive: false }
      );

      this.viewportEl.addEventListener("pointerdown", (e) => {
        if (e.button !== 0) return;
        this.isDragging = true;
        this.dragMoved = false;
        this.dragStartX = e.clientX;
        this.dragStartY = e.clientY;
        this.dragOriginOffsetX = this.offsetX;
        this.dragOriginOffsetY = this.offsetY;
        this.viewportEl.setPointerCapture(e.pointerId);
      });

      this.viewportEl.addEventListener("pointermove", (e) => {
        const rect = this.viewportEl.getBoundingClientRect();
        const sx = e.clientX - rect.left;
        const sy = e.clientY - rect.top;

        if (this.isDragging) {
          const dx = e.clientX - this.dragStartX;
          const dy = e.clientY - this.dragStartY;
          if (Math.hypot(dx, dy) > 4) {
            this.dragMoved = true;
            this.viewportEl.classList.add("dragging");
            this.offsetX = this.dragOriginOffsetX + dx;
            this.offsetY = this.dragOriginOffsetY + dy;
            this._hideTooltip();
            this.render();
          }
          return;
        }

        const hit = this._findHitTarget(sx, sy);
        if (hit) {
          this.hoveredTarget = hit;
          this.viewportEl.style.cursor = "pointer";
          this.tooltipEl.innerHTML =
            `<strong>${hit.label}</strong>` +
            (hit.sublabel ? `<br><span class="mono">${hit.sublabel}</span>` : "") +
            `<br><span class="tooltip-action">Click to configure</span>`;
          this.tooltipEl.style.left = `${Math.min(this.cssWidth - 220, sx + 14)}px`;
          this.tooltipEl.style.top = `${Math.max(8, sy - 14)}px`;
          this.tooltipEl.hidden = false;
        } else {
          this.hoveredTarget = null;
          this.viewportEl.style.cursor = "grab";
          this._hideTooltip();
        }
      });

      const handlePointerUp = (e) => {
        if (!this.isDragging) return;
        const wasDrag = this.dragMoved;
        this.isDragging = false;
        this.dragMoved = false;
        this.viewportEl.classList.remove("dragging");

        if (!wasDrag && e.type === "pointerup") {
          const rect = this.viewportEl.getBoundingClientRect();
          const sx = e.clientX - rect.left;
          const sy = e.clientY - rect.top;
          const hit = this._findHitTarget(sx, sy);
          if (hit) {
            this.selectedEntity = hit.type;
            this.onElementClick(hit);
          } else {
            this.selectedEntity = "setup";
            this.onElementClick({ type: "setup", id: "corridor", label: "Corridor Setup" });
          }
          this.render();
        }
      };

      this.viewportEl.addEventListener("pointerup", handlePointerUp);
      this.viewportEl.addEventListener("pointercancel", handlePointerUp);
      this.viewportEl.addEventListener("pointerleave", () => {
        this.isDragging = false;
        this.viewportEl.classList.remove("dragging");
        this._hideTooltip();
      });

      this.viewportEl.addEventListener("dblclick", () => {
        this.fitCorridor();
      });
    }

    _resizeCanvas() {
      const rect = this.viewportEl.getBoundingClientRect();
      const dpr = window.devicePixelRatio || 1;
      this.cssWidth = Math.max(1, rect.width);
      this.cssHeight = Math.max(1, rect.height);
      this.canvas.width = Math.round(this.cssWidth * dpr);
      this.canvas.height = Math.round(this.cssHeight * dpr);
      this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }

    _hideTooltip() {
      if (!this.tooltipEl.hidden) this.tooltipEl.hidden = true;
    }

    render() {
      const ctx = this.ctx;
      ctx.clearRect(0, 0, this.cssWidth, this.cssHeight);
      ctx.fillStyle = "#060d17";
      ctx.fillRect(0, 0, this.cssWidth, this.cssHeight);

      if (!this.result) return;
      this.hitTargets = [];

      for (const layer of this.layers) {
        if (!layer.visible) continue;
        ctx.save();
        layer.render(ctx);
        const customHook = this.customLayerHooks.get(layer.id);
        if (typeof customHook === "function") {
          customHook(ctx, this);
        }
        ctx.restore();
      }

      this._renderScaleBar(ctx);
    }

    /* ---------------- Layer 1: Full-Viewport Edge-to-Edge Water Grid ---------------- */
    _renderWaterGrid(ctx) {
      const D = this.result.inputs.transit_depth_km;
      const wMin = this.screenToWorld(0, 0);
      const wMax = this.screenToWorld(this.cssWidth, this.cssHeight);
      const yTopPx = this.worldToScreen(0, 0).y;
      const yBotPx = this.worldToScreen(0, D).y;

      // Full-bleed ocean gradient filling 100% of the canvas viewport
      const waterGrad = ctx.createLinearGradient(0, 0, 0, this.cssHeight);
      waterGrad.addColorStop(0, "#0b1c31");
      waterGrad.addColorStop(0.38, "#081628");
      waterGrad.addColorStop(1, "#09182b");
      ctx.fillStyle = waterGrad;
      ctx.fillRect(0, 0, this.cssWidth, this.cssHeight);

      const targetPx = 74;
      const rawStepKm = targetPx / this.scale;
      const niceSteps = [2, 5, 10, 20, 25, 50, 100];
      let stepKm = niceSteps[niceSteps.length - 1];
      for (const s of niceSteps) {
        if (s >= rawStepKm) {
          stepKm = s;
          break;
        }
      }

      // Full-viewport tactical km gridlines
      ctx.strokeStyle = "rgba(94, 168, 214, 0.105)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      const startX = Math.floor(wMin.x / stepKm) * stepKm;
      for (let x = startX; x <= wMax.x + stepKm; x += stepKm) {
        const sx = this.worldToScreen(x, 0).x;
        ctx.moveTo(sx, 0);
        ctx.lineTo(sx, this.cssHeight);
      }
      const startY = Math.floor(wMin.y / stepKm) * stepKm;
      for (let y = startY; y <= wMax.y + stepKm; y += stepKm) {
        const sy = this.worldToScreen(0, y).y;
        ctx.moveTo(0, sy);
        ctx.lineTo(this.cssWidth, sy);
      }
      ctx.stroke();

      // Subtle horizon boundaries for y = 0 (start) and y = D (simulation horizon)
      ctx.save();
      ctx.strokeStyle =
        this.selectedEntity === "setup"
          ? "rgba(56, 189, 248, 0.65)"
          : "rgba(56, 189, 248, 0.28)";
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.moveTo(0, yTopPx);
      ctx.lineTo(this.cssWidth, yTopPx);
      ctx.moveTo(0, yBotPx);
      ctx.lineTo(this.cssWidth, yBotPx);
      ctx.stroke();

      // Zone labels anchored cleanly inside viewport edges
      ctx.font = "600 9.5px Inter, sans-serif";
      ctx.fillStyle = "rgba(147, 172, 199, 0.42)";
      ctx.textAlign = "left";
      ctx.textBaseline = "top";
      ctx.fillText("UPSTREAM APPROACH · CANONICAL 2-SENSOR PICKET CELL", 14, Math.max(46, yTopPx + 7));

      ctx.textBaseline = "bottom";
      ctx.fillText("BEHIND-PICKET TRACKING & HANDOFF ZONE", 14, Math.min(this.cssHeight - 44, yBotPx - 6));
      ctx.restore();

      // Top & left viewport edge coordinate rulers (km)
      ctx.font = "500 9.5px JetBrains Mono, monospace";
      ctx.fillStyle = "rgba(147, 172, 199, 0.62)";
      ctx.textAlign = "center";
      ctx.textBaseline = "top";
      for (let x = startX; x <= wMax.x; x += stepKm) {
        const sx = this.worldToScreen(x, 0).x;
        if (sx < 115 || sx > this.cssWidth - 260) continue; // Keep clear of scale bar & floating toolbar
        const lbl = x === 0 ? "0 km" : `${x > 0 ? "+" : ""}${Math.round(x)}`;
        ctx.fillText(lbl, sx, 6);
      }

      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      for (let y = Math.max(0, startY); y <= Math.min(D, wMax.y); y += stepKm) {
        const sy = this.worldToScreen(0, y).y;
        if (sy < 44 || sy > this.cssHeight - 42) continue;
        ctx.fillText(`${Math.round(y)}`, 8, sy);
      }
    }

    /* ---------------- Layer 2: Canonical 2-Sensor R_eff, R_nom & Overlap Lens ---------------- */
    _renderBarrierCoverage(ctx) {
      const nodes = this.result.nodes;
      const rEffPx = this.result.r_eff_km * this.scale;
      const rNomPx = this.result.r_nom_km * this.scale;

      if (this.showRNom && Math.abs(rNomPx - rEffPx) > 1.0) {
        ctx.save();
        ctx.setLineDash([4, 5]);
        ctx.strokeStyle = "rgba(148, 163, 184, 0.24)";
        ctx.lineWidth = 1;
        for (const node of nodes) {
          const p = this.worldToScreen(node.x_km, node.y_km);
          ctx.beginPath();
          ctx.arc(p.x, p.y, rNomPx, 0, Math.PI * 2);
          ctx.stroke();
        }
        ctx.restore();
      }

      for (const node of nodes) {
        const p = this.worldToScreen(node.x_km, node.y_km);
        ctx.beginPath();
        ctx.arc(p.x, p.y, rEffPx, 0, Math.PI * 2);
        ctx.fillStyle = "rgba(34, 211, 238, 0.085)";
        ctx.fill();
      }

      // Exact shaded overlap lens between P-01 and P-02
      for (const lens of this.result.overlap_lenses) {
        const pLeft = this.worldToScreen(nodes[lens.left_index].x_km, nodes[lens.left_index].y_km);
        const pRight = this.worldToScreen(nodes[lens.right_index].x_km, nodes[lens.right_index].y_km);

        ctx.save();
        ctx.beginPath();
        ctx.arc(pLeft.x, pLeft.y, rEffPx, 0, Math.PI * 2);
        ctx.clip();

        ctx.beginPath();
        ctx.arc(pRight.x, pRight.y, rEffPx, 0, Math.PI * 2);
        ctx.fillStyle = "rgba(16, 185, 129, 0.23)";
        ctx.fill();
        ctx.strokeStyle = "rgba(52, 211, 153, 0.48)";
        ctx.lineWidth = 1.1;
        ctx.stroke();
        ctx.restore();
      }

      for (const node of nodes) {
        const p = this.worldToScreen(node.x_km, node.y_km);
        const isSel = this.selectedEntity === "picket";
        ctx.beginPath();
        ctx.arc(p.x, p.y, rEffPx, 0, Math.PI * 2);
        ctx.strokeStyle = isSel ? "rgba(125, 211, 252, 0.92)" : "rgba(56, 189, 248, 0.56)";
        ctx.lineWidth = isSel ? 2.0 : 1.3;
        ctx.stroke();
      }

      if (this.result.has_coverage_gap && nodes.length >= 2) {
        const p1 = this.worldToScreen(nodes[0].x_km + this.result.r_eff_km, nodes[0].y_km);
        const p2 = this.worldToScreen(nodes[1].x_km - this.result.r_eff_km, nodes[1].y_km);
        ctx.save();
        ctx.strokeStyle = "#f43f5e";
        ctx.lineWidth = 2.5;
        ctx.setLineDash([5, 4]);
        ctx.beginPath();
        ctx.moveTo(p1.x, p1.y);
        ctx.lineTo(p2.x, p2.y);
        ctx.stroke();
        ctx.setLineDash([]);
        const gapKm = Math.max(0, this.result.d_km - 2 * this.result.r_eff_km);
        this.drawPillCentered(
          ctx,
          (p1.x + p2.x) / 2,
          p1.y - 16,
          `COVERAGE GAP: ${gapKm.toFixed(1)} km`,
          "rgba(159, 18, 57, 0.92)",
          "#ffe4e6",
          "#fb7185"
        );
        ctx.restore();
      }
    }

    /* ---------------- Layer 3: Worst-Case Saddle Crossing Chord Δx_min & Heading Cone ---------------- */
    _renderWorstCaseChord(ctx) {
      const tl = this.result.timeline;
      const pTop = this.worldToScreen(tl.x_track_km, tl.y_start_km);
      const pExitRef = this.worldToScreen(tl.x_track_km, tl.y_exit_km);

      ctx.save();
      ctx.setLineDash([4, 6]);
      ctx.strokeStyle = "rgba(148, 163, 184, 0.30)";
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.moveTo(pTop.x, pTop.y);
      ctx.lineTo(pExitRef.x, pExitRef.y);
      ctx.stroke();

      // [ASM-030] Subtle post-exit heading uncertainty cone (±Δψ) & actual post-exit ray (ψ)
      const dyPost = Math.max(8, tl.y_end_km - tl.y_exit_km);
      const deltaDeg = tl.heading_uncertainty_deg || 0;
      if (deltaDeg > 0.5) {
        const rad = (deltaDeg * Math.PI) / 180;
        const dxCone = dyPost * Math.tan(rad);
        const pConeL = this.worldToScreen(tl.x_track_km - dxCone, tl.y_end_km);
        const pConeR = this.worldToScreen(tl.x_track_km + dxCone, tl.y_end_km);

        ctx.save();
        ctx.fillStyle = "rgba(148, 163, 184, 0.045)";
        ctx.beginPath();
        ctx.moveTo(pExitRef.x, pExitRef.y);
        ctx.lineTo(pConeL.x, pConeL.y);
        ctx.lineTo(pConeR.x, pConeR.y);
        ctx.closePath();
        ctx.fill();

        ctx.setLineDash([3, 6]);
        ctx.strokeStyle = "rgba(148, 163, 184, 0.22)";
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(pExitRef.x, pExitRef.y);
        ctx.lineTo(pConeL.x, pConeL.y);
        ctx.moveTo(pExitRef.x, pExitRef.y);
        ctx.lineTo(pConeR.x, pConeR.y);
        ctx.stroke();
        ctx.restore();
      }

      const psiRad = ((tl.sub_exit_heading_deg || 0) * Math.PI) / 180;
      const pRayEnd = this.worldToScreen(
        tl.x_track_km + dyPost * Math.tan(psiRad),
        tl.y_end_km
      );
      ctx.beginPath();
      ctx.moveTo(pExitRef.x, pExitRef.y);
      ctx.lineTo(pRayEnd.x, pRayEnd.y);
      ctx.stroke();
      ctx.setLineDash([]);

      // Spacing dimension bracket d between P-01 and P-02
      const pL = this.worldToScreen(this.result.nodes[0].x_km, this.result.nodes[0].y_km);
      const pR = this.worldToScreen(this.result.nodes[1].x_km, this.result.nodes[1].y_km);
      const dimY = pL.y - Math.min(this.result.r_eff_km * this.scale + 18, 86);
      ctx.strokeStyle = "rgba(147, 172, 199, 0.35)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(pL.x, pL.y - 10);
      ctx.lineTo(pL.x, dimY - 3);
      ctx.moveTo(pR.x, pR.y - 10);
      ctx.lineTo(pR.x, dimY - 3);
      ctx.moveTo(pL.x, dimY);
      ctx.lineTo(pR.x, dimY);
      ctx.stroke();

      ctx.font = "500 9.5px JetBrains Mono, monospace";
      ctx.fillStyle = "rgba(203, 213, 225, 0.78)";
      ctx.textAlign = "center";
      ctx.textBaseline = "bottom";
      ctx.fillText(`d = ${this.result.d_km.toFixed(1)} km`, (pL.x + pR.x) / 2, dimY - 3);

      if (this.result.delta_x_min_km > 0) {
        const pEntry = this.worldToScreen(tl.x_track_km, tl.y_entry_km);
        const pExit = this.worldToScreen(tl.x_track_km, tl.y_exit_km);

        ctx.strokeStyle = "rgba(251, 191, 36, 0.24)";
        ctx.lineWidth = 7;
        ctx.beginPath();
        ctx.moveTo(pEntry.x, pEntry.y);
        ctx.lineTo(pExit.x, pExit.y);
        ctx.stroke();

        ctx.strokeStyle = "#fbbf24";
        ctx.lineWidth = 2.4;
        ctx.beginPath();
        ctx.moveTo(pEntry.x, pEntry.y);
        ctx.lineTo(pExit.x, pExit.y);
        ctx.stroke();

        this._drawDiamond(ctx, pEntry.x, pEntry.y, 4.5, "#fb7185", "#091321");
        this._drawDiamond(ctx, pExit.x, pExit.y, 4.5, "#fbbf24", "#091321");

        ctx.font = "600 9.5px JetBrains Mono, monospace";
        ctx.textAlign = "left";
        ctx.textBaseline = "middle";
        ctx.fillStyle = "#fda4af";
        ctx.fillText("t = 0", pEntry.x + 10, pEntry.y);
        ctx.fillStyle = "#fde68a";
        ctx.fillText("t = t_exp", pExit.x + 10, pExit.y);

        // Offset Δx_min pill cleanly to the left of entry point (never overlapping P-01)
        this.drawPillOffset(
          ctx,
          pEntry.x,
          pEntry.y,
          "left",
          16,
          `Δx_min ${this.result.delta_x_min_km.toFixed(1)} km`,
          "rgba(15, 23, 42, 0.92)",
          "#fde68a",
          "rgba(251, 191, 36, 0.65)",
          false
        );
      }

      ctx.restore();
    }

    /* ---------------- Layer 4: Canonical 2 Passive Sensor Pins (Clickable) ---------------- */
    _renderSensorNodes(ctx) {
      const b = this._computeWorldBounds(this.result);
      const yPicket = this.result.timeline.y_picket_km;
      const pLeft = this.worldToScreen(b.minX, yPicket);
      const pRight = this.worldToScreen(b.maxX, yPicket);

      ctx.save();
      ctx.setLineDash([6, 6]);
      ctx.strokeStyle = "rgba(56, 189, 248, 0.28)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(pLeft.x, pLeft.y);
      ctx.lineTo(pRight.x, pRight.y);
      ctx.stroke();
      ctx.setLineDash([]);

      for (const node of this.result.nodes) {
        const p = this.worldToScreen(node.x_km, node.y_km);
        const isSel = this.selectedEntity === "picket";
        const r = isSel ? 7 : 6;

        ctx.beginPath();
        ctx.arc(p.x, p.y, r + 4.5, 0, Math.PI * 2);
        ctx.strokeStyle = isSel ? "rgba(125, 211, 252, 0.92)" : "rgba(56, 189, 248, 0.42)";
        ctx.lineWidth = isSel ? 1.8 : 1.2;
        ctx.stroke();

        this._drawDiamond(ctx, p.x, p.y, r, "#38bdf8", "#071423");

        ctx.font = "600 10px JetBrains Mono, monospace";
        ctx.fillStyle = isSel ? "#ffffff" : "rgba(186, 230, 253, 0.9)";
        ctx.textAlign = "center";
        ctx.textBaseline = "bottom";
        ctx.fillText(node.label, p.x, p.y - 11);

        this.registerHitTarget({
          type: "picket",
          id: node.label,
          label: `Passive Picket Node ${node.label}`,
          sublabel: `L=${this.result.inputs.array_length_m}m · R_eff=${this.result.r_eff_km.toFixed(1)}km · d=${this.result.d_km.toFixed(1)}km`,
          x: p.x,
          y: p.y,
          r: 18,
          priority: 3,
        });
      }
      ctx.restore();
    }

    /* ---------------- Layer 6: Animated Yasen-M Submarine, Angled Travel Path & Offset Nameplate ---------------- */
    _renderSubmarineTrack(ctx) {
      if (!this.subState) return;
      const tl = this.result.timeline;
      const tr = this.result.tracking || null;
      const eff = this.result.effector || null;
      const detected = this.subState.detected;
      const neutralized = Boolean(
        eff &&
          eff.outcome &&
          eff.outcome.engaged &&
          eff.engagement_band &&
          this.subState.t_s >= eff.engagement_band.t_neutralized_s
      );
      const effectiveT = neutralized ? eff.engagement_band.t_neutralized_s : this.subState.t_s;
      const effectiveSubX = neutralized ? eff.engagement_band.x_end_km : this.subState.x_km;
      const effectiveSubY = neutralized ? eff.engagement_band.y_end_km : this.subState.y_km;
      const headingDeg = effectiveT > tl.t_exp_s ? (tl.sub_exit_heading_deg || 0) : 0;
      const acquiringNow = Boolean(
        !neutralized &&
          tr &&
          tr.handoff_pass &&
          this.subState.t_s >= tr.t_contact_s &&
          this.subState.t_s < tr.t_handoff_s
      );
      const trackerLocked = Boolean(
        !neutralized &&
          tr &&
          tr.handoff_pass &&
          this.subState.t_s >= tr.t_handoff_s &&
          effectiveSubY <= tr.y_horizon_end_km + 0.5
      );
      const interrogatingNow = Boolean(
        trackerLocked && this.subState.t_s < tr.t_engage_auth_s
      );
      const evadingNow = Boolean(!neutralized && this.subState.evading);

      const pSub = this.worldToScreen(effectiveSubX, effectiveSubY);

      ctx.save();

      // 6a. Piecewise transparent travel path following backend sub_trajectory (bends cleanly at t_exp by ψ!)
      const traj = this.result.sub_trajectory || [];
      if (traj.length >= 2 && effectiveT > traj[0].t_s) {
        ctx.strokeStyle = "rgba(148, 184, 218, 0.28)";
        ctx.lineWidth = 4;
        ctx.lineCap = "round";
        ctx.lineJoin = "round";
        ctx.beginPath();
        const p0 = this.worldToScreen(traj[0].x_km, traj[0].y_km);
        ctx.moveTo(p0.x, p0.y);
        for (let i = 1; i < traj.length; i++) {
          if (traj[i].t_s <= effectiveT) {
            const pt = this.worldToScreen(traj[i].x_km, traj[i].y_km);
            ctx.lineTo(pt.x, pt.y);
          } else {
            ctx.lineTo(pSub.x, pSub.y);
            break;
          }
        }
        ctx.stroke();

        // Highlight active barrier-detected chord portion already traversed (straight South x=0)
        if (this.result.delta_x_min_km > 0 && effectiveT > 0) {
          const detEndY = Math.min(effectiveSubY, tl.y_exit_km);
          if (detEndY > tl.y_entry_km) {
            const pA = this.worldToScreen(tl.x_track_km, tl.y_entry_km);
            const pB = this.worldToScreen(tl.x_track_km, detEndY);
            ctx.strokeStyle =
              detected && !neutralized
                ? "rgba(255, 107, 107, 0.52)"
                : "rgba(148, 163, 184, 0.34)";
            ctx.lineWidth = 4.5;
            ctx.beginPath();
            ctx.moveTo(pA.x, pA.y);
            ctx.lineTo(pB.x, pB.y);
            ctx.stroke();
          }
        }
      }

      // 6b. Active acoustic bearing lines from P-01 / P-02 while inside R_eff
      if (detected && !neutralized) {
        const rEff = this.result.r_eff_km;
        for (const node of this.result.nodes) {
          const distKm = Math.hypot(node.x_km - effectiveSubX, node.y_km - effectiveSubY);
          if (distKm <= rEff + 1e-4) {
            const pNode = this.worldToScreen(node.x_km, node.y_km);
            ctx.save();
            ctx.setLineDash([4, 4]);
            ctx.strokeStyle = "rgba(255, 107, 107, 0.72)";
            ctx.lineWidth = 1.4;
            ctx.beginPath();
            ctx.moveTo(pNode.x, pNode.y);
            ctx.lineTo(pSub.x, pSub.y);
            ctx.stroke();
            ctx.restore();
          }
        }

        const pulse = (Math.sin(this.animPhase * 4.5) + 1) * 0.5;
        ctx.beginPath();
        ctx.arc(pSub.x, pSub.y, 15 + pulse * 8, 0, Math.PI * 2);
        ctx.strokeStyle = `rgba(255, 92, 92, ${(0.72 - pulse * 0.42).toFixed(3)})`;
        ctx.lineWidth = 1.8;
        ctx.stroke();
      }

      // Selection ring if user clicked the submarine
      if (this.selectedEntity === "threat") {
        ctx.beginPath();
        ctx.arc(pSub.x, pSub.y, 19, 0, Math.PI * 2);
        ctx.strokeStyle = "rgba(251, 191, 36, 0.85)";
        ctx.lineWidth = 1.5;
        ctx.stroke();
      }

      // 6c. Crisp top-down Yasen-M silhouette rotated along post-exit heading ψ
      this._drawYasenMIcon(
        ctx,
        pSub.x,
        pSub.y,
        detected && !neutralized,
        trackerLocked,
        neutralized ? "CONTACT_LOST" : this.subState.status,
        headingDeg
      );

      // 6d. Strictly offset nameplate (left edge >= 24px right of submarine center — NEVER covers icon!)
      const statusTextMap = {
        PRE_ENTRY: "YASEN-M · UNDETECTED",
        DETECTED: "YASEN-M · BARRIER DETECT",
        CONTACT_LOST: "YASEN-M · POST-EXIT",
        BYPASSED: "YASEN-M · BYPASSED (GAP)",
      };
      const tagText = neutralized
        ? "YASEN-M · NEUTRALIZED"
        : evadingNow
        ? `YASEN-M · EVADING ${Math.round(this.subState.speed_knots || this.result.v_evade_knots)} KT`
        : interrogatingNow
        ? "YASEN-M · TRACKED (INTERROGATING)"
        : trackerLocked
        ? `YASEN-M · TRACKED (${Math.round(this.subState.speed_knots || this.result.v_sub_knots)} KT)`
        : acquiringNow
        ? "YASEN-M · SONAR OVERLAP (ACQUIRING)"
        : statusTextMap[this.subState.status] || "YASEN-M";
      const bg = neutralized
        ? "rgba(67, 20, 7, 0.90)"
        : evadingNow
        ? "rgba(124, 45, 18, 0.92)"
        : trackerLocked
        ? "rgba(6, 78, 59, 0.92)"
        : acquiringNow
        ? "rgba(69, 26, 3, 0.92)"
        : detected
        ? "rgba(136, 19, 55, 0.92)"
        : this.subState.status === "BYPASSED"
        ? "rgba(127, 29, 29, 0.88)"
        : "rgba(15, 23, 42, 0.88)";
      const fg = neutralized || evadingNow
        ? "#fed7aa"
        : trackerLocked
        ? "#a7f3d0"
        : acquiringNow
        ? "#fde68a"
        : detected
        ? "#ffe4e6"
        : "#cbd5e1";
      const border = neutralized || evadingNow
        ? "#fb923c"
        : trackerLocked
        ? "#34d399"
        : acquiringNow
        ? "#fbbf24"
        : detected
        ? "#ff5c5c"
        : "rgba(148, 163, 184, 0.45)";

      const pPicketY = this.worldToScreen(effectiveSubX, tl.y_picket_km).y;
      const nearPicket = Math.abs(pSub.y - pPicketY) < 22;
      const pillY = nearPicket ? pSub.y - 22 : pSub.y;

      this.drawPillOffset(ctx, pSub.x, pillY, "right", 24, tagText, bg, fg, border, true, pSub.x + 8, pSub.y);

      const psiLabel = tl.sub_exit_heading_deg ? ` · ψ ${tl.sub_exit_heading_deg > 0 ? "+" : ""}${tl.sub_exit_heading_deg}°` : "";
      this.registerHitTarget({
        type: "threat",
        id: "yasen_m",
        label: "Yasen-M (Project 885M SSGN)",
        sublabel: `${this.result.sub_speed_mode.toUpperCase()} · ${this.result.v_sub_knots.toFixed(1)} kt (evade ${this.result.v_evade_knots.toFixed(0)} kt)${psiLabel}`,
        x: pSub.x,
        y: pSub.y,
        r: 20,
        priority: 5,
      });

      ctx.restore();
    }

    _drawYasenMIcon(ctx, cx, cy, detected, trackerLocked, status, headingDeg = 0) {
      ctx.save();
      ctx.translate(cx, cy);
      // Screen +x is East, +y is South; bow points to (0, +14), so rotate by -headingRad for (+sin ψ, +cos ψ)
      if (headingDeg) {
        ctx.rotate((-headingDeg * Math.PI) / 180);
      }

      const hullFill = trackerLocked
        ? "#34d399"
        : detected
        ? "#ff5c5c"
        : status === "CONTACT_LOST"
        ? "#64748b"
        : "#7b8da6";
      const hullStroke = trackerLocked || detected ? "#ffffff" : "#cbd5e1";

      if (detected || trackerLocked) {
        ctx.shadowColor = trackerLocked ? "rgba(52, 211, 153, 0.75)" : "rgba(255, 92, 92, 0.8)";
        ctx.shadowBlur = 10;
      }

      ctx.fillStyle = hullFill;
      ctx.strokeStyle = hullStroke;
      ctx.lineWidth = 1.1;

      ctx.beginPath();
      ctx.moveTo(-5.5, -11.5);
      ctx.lineTo(5.5, -11.5);
      ctx.lineTo(4.2, -8.5);
      ctx.lineTo(-4.2, -8.5);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();

      ctx.beginPath();
      ctx.moveTo(0, -13.5);
      ctx.quadraticCurveTo(4.2, -7.5, 4.0, 2);
      ctx.quadraticCurveTo(3.8, 10.5, 0, 14);
      ctx.quadraticCurveTo(-3.8, 10.5, -4.0, 2);
      ctx.quadraticCurveTo(-4.2, -7.5, 0, -13.5);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();

      ctx.shadowBlur = 0;
      ctx.fillStyle = "#f8fafc";
      ctx.beginPath();
      ctx.roundRect(-1.4, 1.5, 2.8, 5.2, 1.1);
      ctx.fill();
      ctx.restore();
    }

    _drawDiamond(ctx, cx, cy, r, fill, stroke) {
      ctx.save();
      ctx.beginPath();
      ctx.moveTo(cx, cy - r);
      ctx.lineTo(cx + r, cy);
      ctx.lineTo(cx, cy + r);
      ctx.lineTo(cx - r, cy);
      ctx.closePath();
      ctx.fillStyle = fill;
      ctx.fill();
      ctx.strokeStyle = stroke;
      ctx.lineWidth = 1.4;
      ctx.stroke();
      ctx.restore();
    }

    /**
     * Draw a pill strictly offset from an icon center so it NEVER overlaps the vehicle icon.
     */
    drawPillOffset(ctx, anchorX, pillY, side, gapPx, text, bg, fg, border, drawLeader = true, leaderFromX = null, leaderFromY = null) {
      ctx.save();
      ctx.font = "600 9.5px JetBrains Mono, monospace";
      const metrics = ctx.measureText(text);
      const padX = 7;
      const w = metrics.width + padX * 2;
      const h = 18;
      const cx = side === "right" ? anchorX + gapPx + w / 2 : anchorX - gapPx - w / 2;
      const x = cx - w / 2;
      const y = pillY - h / 2;

      if (drawLeader) {
        const fx = leaderFromX !== null ? leaderFromX : anchorX + (side === "right" ? 8 : -8);
        const fy = leaderFromY !== null ? leaderFromY : pillY;
        const tx = side === "right" ? x : x + w;
        ctx.strokeStyle = border;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(fx, fy);
        ctx.lineTo(tx, pillY);
        ctx.stroke();
      }

      ctx.fillStyle = bg;
      ctx.strokeStyle = border;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.roundRect(x, y, w, h, 4);
      ctx.fill();
      ctx.stroke();

      ctx.fillStyle = fg;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(text, cx, pillY + 0.5);
      ctx.restore();
    }

    drawPillCentered(ctx, cx, cy, text, bg, fg, border) {
      ctx.save();
      ctx.font = "600 9.5px JetBrains Mono, monospace";
      const metrics = ctx.measureText(text);
      const padX = 7;
      const w = metrics.width + padX * 2;
      const h = 18;
      ctx.fillStyle = bg;
      ctx.strokeStyle = border;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.roundRect(cx - w / 2, cy - h / 2, w, h, 4);
      ctx.fill();
      ctx.stroke();

      ctx.fillStyle = fg;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(text, cx, cy + 0.5);
      ctx.restore();
    }

    _renderScaleBar(ctx) {
      const targetPx = 85;
      const rawKm = targetPx / this.scale;
      const nice = [1, 2, 5, 10, 20, 25, 50, 100];
      let barKm = nice[nice.length - 1];
      for (const n of nice) {
        if (n >= rawKm) {
          barKm = n;
          break;
        }
      }
      const barPx = barKm * this.scale;
      const x = 16;
      const y = 18;

      ctx.save();
      ctx.strokeStyle = "rgba(203, 213, 225, 0.72)";
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.moveTo(x, y - 4);
      ctx.lineTo(x, y);
      ctx.lineTo(x + barPx, y);
      ctx.lineTo(x + barPx, y - 4);
      ctx.stroke();

      ctx.font = "600 9.5px JetBrains Mono, monospace";
      ctx.fillStyle = "rgba(203, 213, 225, 0.85)";
      ctx.textAlign = "center";
      ctx.textBaseline = "top";
      ctx.fillText(`${barKm} km`, x + barPx / 2, y + 4);
      ctx.restore();
    }
  }

  global.BarrierCanvasRenderer = BarrierCanvasRenderer;
})(window);
