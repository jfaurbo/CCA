/**
 * Stage 1a 2D Planar Water Bounding Box Renderer.
 *
 * Implements a zoomable/pannable HTML5 Canvas with an explicit extensible layer
 * pipeline so Stage 1b downstream tracking overlays can be plugged in behind
 * the passive picket without modifying Stage 1a core layers.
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

      this.result = null;
      this.subState = null;
      this.animPhase = 0;

      // View transform: screen = world * scale + offset
      this.scale = 5; // px per km
      this.baseFitScale = 5;
      this.offsetX = 40;
      this.offsetY = 40;
      this.hasAutoFitted = false;
      this.lastCorridorKey = null;

      // Display toggles
      this.showRNom = true;
      this.showStage1bZone = false;

      // Pointer / pan interaction state
      this.isDragging = false;
      this.dragStartX = 0;
      this.dragStartY = 0;
      this.dragOriginOffsetX = 0;
      this.dragOriginOffsetY = 0;
      this.hoveredNode = null;

      // Extensible ordered layer pipeline (Stage 1b behind-picket overlay sits cleanly above barrier fills and under submarine)
      this.customLayerHooks = new Map();
      this.layers = [
        { id: "water_grid", visible: true, render: (ctx) => this._renderWaterGrid(ctx) },
        { id: "barrier_coverage", visible: true, render: (ctx) => this._renderBarrierCoverage(ctx) },
        { id: "worst_case_chord", visible: true, render: (ctx) => this._renderWorstCaseChord(ctx) },
        { id: "sensor_nodes", visible: true, render: (ctx) => this._renderSensorNodes(ctx) },
        {
          id: "stage1b_tracking_overlay",
          visible: true,
          render: (ctx) => this._renderStage1bPlaceholderLayer(ctx),
        },
        { id: "submarine_track", visible: true, render: (ctx) => this._renderSubmarineTrack(ctx) },
      ];

      this._bindEvents();
      this._resizeCanvas();
    }

    /**
     * Extensibility hook for Stage 1b+ overlay layers (no Stage 1b logic in Stage 1a).
     */
    registerLayerHook(layerId, hookFn) {
      this.customLayerHooks.set(layerId, hookFn);
      this.render();
    }

    setShowRNom(show) {
      this.showRNom = Boolean(show);
      this.render();
    }

    setShowStage1bZone(show) {
      this.showStage1bZone = Boolean(show);
      this.render();
    }

    setData(result, subState) {
      this.result = result;
      this.subState = subState;
      const dBottom = this._effectiveBoxDepthKm(result);
      const corridorKey = result
        ? `${result.inputs.corridor_width_km}x${dBottom.toFixed(1)}`
        : null;
      if (!this.hasAutoFitted || corridorKey !== this.lastCorridorKey) {
        this.lastCorridorKey = corridorKey;
        this.fitCorridor();
        this.hasAutoFitted = true;
      } else {
        this.render();
      }
    }

    _effectiveBoxDepthKm(result) {
      if (!result) return 80;
      const D = result.inputs.transit_depth_km;
      if (result.tracking && typeof result.tracking.y_prosecute_end_km === "number") {
        return Math.max(D, result.tracking.y_prosecute_end_km + 5);
      }
      return D;
    }

    updateSubmarineState(subState, animPhase = 0) {
      this.subState = subState;
      this.animPhase = animPhase;
      this.render();
    }

    fitCorridor() {
      if (!this.result) return;
      const rect = this.viewportEl.getBoundingClientRect();
      if (rect.width <= 0 || rect.height <= 0) return;

      const W = this.result.inputs.corridor_width_km;
      const D = this._effectiveBoxDepthKm(this.result);
      const rEff = this.result.r_eff_km;

      // Include comfortable margins for R_eff circles and axis labels
      const padX = Math.max(12, rEff * 0.45);
      const padY = Math.max(12, rEff * 0.55);
      const worldW = W + padX * 2;
      const worldH = D + padY * 2;

      const usableW = Math.max(120, rect.width - 70);
      const usableH = Math.max(120, rect.height - 76);

      this.scale = Math.min(usableW / worldW, usableH / worldH);
      this.baseFitScale = this.scale;
      this.offsetX = (rect.width - W * this.scale) / 2;
      this.offsetY = (rect.height - D * this.scale) / 2 - 4;

      this._emitZoom();
      this.render();
    }

    zoomBy(factor, anchorX = null, anchorY = null) {
      const rect = this.viewportEl.getBoundingClientRect();
      const cx = anchorX !== null ? anchorX : rect.width / 2;
      const cy = anchorY !== null ? anchorY : rect.height / 2;

      const worldX = (cx - this.offsetX) / this.scale;
      const worldY = (cy - this.offsetY) / this.scale;

      const minScale = Math.max(0.25, this.baseFitScale * 0.25);
      const maxScale = Math.max(60, this.baseFitScale * 18);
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

    _bindEvents() {
      const ro = new ResizeObserver(() => {
        this._resizeCanvas();
        if (this.result && !this.hasAutoFitted) {
          this.fitCorridor();
          this.hasAutoFitted = true;
        } else {
          this.render();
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
        this.dragStartX = e.clientX;
        this.dragStartY = e.clientY;
        this.dragOriginOffsetX = this.offsetX;
        this.dragOriginOffsetY = this.offsetY;
        this.viewportEl.classList.add("dragging");
        this.viewportEl.setPointerCapture(e.pointerId);
      });

      this.viewportEl.addEventListener("pointermove", (e) => {
        const rect = this.viewportEl.getBoundingClientRect();
        const sx = e.clientX - rect.left;
        const sy = e.clientY - rect.top;

        if (this.isDragging) {
          this.offsetX = this.dragOriginOffsetX + (e.clientX - this.dragStartX);
          this.offsetY = this.dragOriginOffsetY + (e.clientY - this.dragStartY);
          this._hideTooltip();
          this.render();
          return;
        }

        this._updateHoverTooltip(sx, sy);
      });

      const stopDrag = () => {
        if (!this.isDragging) return;
        this.isDragging = false;
        this.viewportEl.classList.remove("dragging");
      };

      this.viewportEl.addEventListener("pointerup", stopDrag);
      this.viewportEl.addEventListener("pointercancel", stopDrag);
      this.viewportEl.addEventListener("pointerleave", () => {
        stopDrag();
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

    _updateHoverTooltip(sx, sy) {
      if (!this.result) return;
      let hit = null;
      let bestDist = 14; // px hit radius
      for (const node of this.result.nodes) {
        const p = this.worldToScreen(node.x_km, node.y_km);
        const dist = Math.hypot(sx - p.x, sy - p.y);
        if (dist < bestDist) {
          bestDist = dist;
          hit = node;
        }
      }

      if (hit) {
        this.hoveredNode = hit.index;
        const costM = (this.result.cost_per_node_usd / 1e6).toFixed(2);
        this.tooltipEl.innerHTML =
          `<strong>Passive Node ${hit.label}</strong><br>` +
          `Pos: <span class="mono">(${hit.x_km.toFixed(1)}, ${hit.y_km.toFixed(1)}) km</span><br>` +
          `Aperture L: <span class="mono">${this.result.inputs.array_length_m.toFixed(0)} m</span> · ` +
          `R<sub>eff</sub>: <span class="mono">${this.result.r_eff_km.toFixed(2)} km</span><br>` +
          `Unit Cost: <span class="mono">$${costM}M</span>`;
        this.tooltipEl.style.left = `${Math.min(this.cssWidth - 210, sx + 14)}px`;
        this.tooltipEl.style.top = `${Math.max(8, sy - 12)}px`;
        this.tooltipEl.hidden = false;
        this.render();
      } else if (this.hoveredNode !== null) {
        this.hoveredNode = null;
        this._hideTooltip();
        this.render();
      }
    }

    _hideTooltip() {
      if (!this.tooltipEl.hidden) {
        this.tooltipEl.hidden = true;
      }
    }

    render() {
      const ctx = this.ctx;
      ctx.clearRect(0, 0, this.cssWidth, this.cssHeight);

      // Deep ocean backdrop outside bounding box
      ctx.fillStyle = "#060d17";
      ctx.fillRect(0, 0, this.cssWidth, this.cssHeight);

      if (!this.result) return;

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

    /* ---------------- Layer 1: Planar 2D Water Bounding Box & Grid ---------------- */
    _renderWaterGrid(ctx) {
      const W = this.result.inputs.corridor_width_km;
      const D = this._effectiveBoxDepthKm(this.result);
      const tl = this.worldToScreen(0, 0);
      const br = this.worldToScreen(W, D);
      const boxW = br.x - tl.x;
      const boxH = br.y - tl.y;

      // Water interior fill gradient
      const waterGrad = ctx.createLinearGradient(tl.x, tl.y, tl.x, br.y);
      waterGrad.addColorStop(0, "#0b1c31");
      waterGrad.addColorStop(0.5, "#081526");
      waterGrad.addColorStop(1, "#09182b");
      ctx.fillStyle = waterGrad;
      ctx.fillRect(tl.x, tl.y, boxW, boxH);

      // Choose clean grid spacing in km
      const targetPx = 68;
      const rawStepKm = targetPx / this.scale;
      const niceSteps = [1, 2, 5, 10, 20, 25, 50, 100, 200];
      let stepKm = niceSteps[niceSteps.length - 1];
      for (const s of niceSteps) {
        if (s >= rawStepKm) {
          stepKm = s;
          break;
        }
      }

      // Clip grid inside corridor water box
      ctx.save();
      ctx.beginPath();
      ctx.rect(tl.x, tl.y, boxW, boxH);
      ctx.clip();

      ctx.strokeStyle = "rgba(94, 168, 214, 0.11)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      for (let x = stepKm; x < W; x += stepKm) {
        const sx = this.worldToScreen(x, 0).x;
        ctx.moveTo(sx, tl.y);
        ctx.lineTo(sx, br.y);
      }
      for (let y = stepKm; y < D; y += stepKm) {
        const sy = this.worldToScreen(0, y).y;
        ctx.moveTo(tl.x, sy);
        ctx.lineTo(br.x, sy);
      }
      ctx.stroke();

      // Subtle zone watermark labels
      ctx.font = "600 10px Inter, sans-serif";
      ctx.fillStyle = "rgba(147, 172, 199, 0.36)";
      ctx.textAlign = "left";
      ctx.textBaseline = "top";
      ctx.fillText("UPSTREAM APPROACH · THREAT INGRESS (NORTH)", tl.x + 10, tl.y + 8);

      ctx.textBaseline = "bottom";
      ctx.fillText(
        "DOWNSTREAM PROSECUTION ZONE · STAGE 1b BEHIND-PICKET TRACKING",
        tl.x + 10,
        br.y - 8
      );
      ctx.restore();

      // Corridor boundary walls
      ctx.strokeStyle = "rgba(56, 189, 248, 0.42)";
      ctx.lineWidth = 1.5;
      ctx.strokeRect(tl.x, tl.y, boxW, boxH);

      // Axis ticks (km)
      ctx.font = "500 10px JetBrains Mono, monospace";
      ctx.fillStyle = "rgba(147, 172, 199, 0.72)";
      ctx.textAlign = "center";
      ctx.textBaseline = "bottom";
      for (let x = 0; x <= W + 1e-6; x += stepKm) {
        const sx = this.worldToScreen(x, 0).x;
        ctx.fillText(`${Math.round(x)}`, sx, tl.y - 5);
      }
      ctx.fillText(`W = ${W} km`, (tl.x + br.x) / 2, tl.y - 18);

      ctx.textAlign = "right";
      ctx.textBaseline = "middle";
      for (let y = 0; y <= D + 1e-6; y += stepKm) {
        const sy = this.worldToScreen(0, y).y;
        ctx.fillText(`${Math.round(y)}`, tl.x - 7, sy);
      }

      // Corridor depth label on left
      ctx.save();
      ctx.translate(tl.x - 32, (tl.y + br.y) / 2);
      ctx.rotate(-Math.PI / 2);
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillStyle = "rgba(147, 172, 199, 0.72)";
      ctx.fillText(`D = ${D} km`, 0, 0);
      ctx.restore();
    }

    /* ---------------- Layer 2: Stage 1b Downstream Placeholder Overlay ---------------- */
    _renderStage1bPlaceholderLayer(ctx) {
      if (!this.showStage1bZone) return;
      const W = this.result.inputs.corridor_width_km;
      const D = this.result.inputs.transit_depth_km;
      const yPicket = this.result.timeline.y_picket_km;

      const tl = this.worldToScreen(0, yPicket);
      const br = this.worldToScreen(W, D);

      ctx.fillStyle = "rgba(99, 102, 241, 0.06)";
      ctx.fillRect(tl.x, tl.y, br.x - tl.x, br.y - tl.y);

      ctx.setLineDash([6, 5]);
      ctx.strokeStyle = "rgba(129, 140, 248, 0.45)";
      ctx.lineWidth = 1.25;
      ctx.strokeRect(tl.x + 1, tl.y + 1, br.x - tl.x - 2, br.y - tl.y - 2);
      ctx.setLineDash([]);

      ctx.font = "600 10.5px JetBrains Mono, monospace";
      ctx.fillStyle = "rgba(165, 180, 252, 0.72)";
      ctx.textAlign = "right";
      ctx.textBaseline = "bottom";
      ctx.fillText("[STAGE 1b LAYER · TRACKING ASSETS STANDBY]", br.x - 10, br.y - 8);
    }

    /* ---------------- Layer 3: R_eff Circles, R_nom Reference & Overlap Lenses ---------------- */
    _renderBarrierCoverage(ctx) {
      const nodes = this.result.nodes;
      const rEffPx = this.result.r_eff_km * this.scale;
      const rNomPx = this.result.r_nom_km * this.scale;

      // 3a. Optional outer un-derated R_nom dashed reference rings [ASM-003]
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

      // 3b. Effective R_eff translucent fills [ASM-005]
      for (const node of nodes) {
        const p = this.worldToScreen(node.x_km, node.y_km);
        ctx.beginPath();
        ctx.arc(p.x, p.y, rEffPx, 0, Math.PI * 2);
        ctx.fillStyle = "rgba(34, 211, 238, 0.085)";
        ctx.fill();
      }

      // 3c. Exact shaded overlap lenses between adjacent nodes
      for (const lens of this.result.overlap_lenses) {
        const leftNode = nodes[lens.left_index];
        const rightNode = nodes[lens.right_index];
        if (!leftNode || !rightNode) continue;

        const pLeft = this.worldToScreen(leftNode.x_km, leftNode.y_km);
        const pRight = this.worldToScreen(rightNode.x_km, rightNode.y_km);

        ctx.save();
        ctx.beginPath();
        ctx.arc(pLeft.x, pLeft.y, rEffPx, 0, Math.PI * 2);
        ctx.clip();

        ctx.beginPath();
        ctx.arc(pRight.x, pRight.y, rEffPx, 0, Math.PI * 2);
        ctx.fillStyle = "rgba(16, 185, 129, 0.24)";
        ctx.fill();
        ctx.strokeStyle = "rgba(52, 211, 153, 0.48)";
        ctx.lineWidth = 1.1;
        ctx.stroke();
        ctx.restore();
      }

      // 3d. Crisp R_eff circle outlines
      for (const node of nodes) {
        const p = this.worldToScreen(node.x_km, node.y_km);
        ctx.beginPath();
        ctx.arc(p.x, p.y, rEffPx, 0, Math.PI * 2);
        ctx.strokeStyle =
          this.hoveredNode === node.index
            ? "rgba(125, 211, 252, 0.95)"
            : "rgba(56, 189, 248, 0.58)";
        ctx.lineWidth = this.hoveredNode === node.index ? 2 : 1.3;
        ctx.stroke();
      }

      // 3e. Coverage gap indicator when d >= 2 * R_eff [ASM-006]
      if (this.result.has_coverage_gap && nodes.length >= 2) {
        const tl = this.result.timeline;
        const leftNode = nodes[tl.saddle_left_index];
        const rightNode = nodes[tl.saddle_right_index];
        if (leftNode && rightNode) {
          const gapLeftKm = leftNode.x_km + this.result.r_eff_km;
          const gapRightKm = rightNode.x_km - this.result.r_eff_km;
          const p1 = this.worldToScreen(gapLeftKm, tl.y_picket_km);
          const p2 = this.worldToScreen(gapRightKm, tl.y_picket_km);

          ctx.save();
          ctx.strokeStyle = "#f43f5e";
          ctx.lineWidth = 2.5;
          ctx.setLineDash([5, 4]);
          ctx.beginPath();
          ctx.moveTo(p1.x, p1.y);
          ctx.lineTo(p2.x, p2.y);
          ctx.stroke();
          ctx.setLineDash([]);

          // Gap badge
          const gapKm = Math.max(0, gapRightKm - gapLeftKm);
          const midX = (p1.x + p2.x) / 2;
          this._drawPillLabel(
            ctx,
            midX,
            p1.y - 16,
            `UNMONITORED GAP: ${gapKm.toFixed(1)} km`,
            "rgba(159, 18, 57, 0.92)",
            "#ffe4e6",
            "#fb7185"
          );
          ctx.restore();
        }
      }
    }

    /* ---------------- Layer 4: Worst-Case Crossing Track & Δx_min Chord ---------------- */
    _renderWorstCaseChord(ctx) {
      const tl = this.result.timeline;
      const xTrack = tl.x_track_km;

      // Full vertical transit guide line
      const pTop = this.worldToScreen(xTrack, tl.y_start_km);
      const pBot = this.worldToScreen(xTrack, tl.y_end_km);

      ctx.save();
      ctx.setLineDash([4, 6]);
      ctx.strokeStyle = "rgba(148, 163, 184, 0.35)";
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.moveTo(pTop.x, pTop.y);
      ctx.lineTo(pBot.x, pBot.y);
      ctx.stroke();
      ctx.setLineDash([]);

      // Spacing dimension bracket d between the saddle-bounding nodes
      if (tl.saddle_right_index !== null) {
        const leftNode = this.result.nodes[tl.saddle_left_index];
        const rightNode = this.result.nodes[tl.saddle_right_index];
        if (leftNode && rightNode) {
          const pL = this.worldToScreen(leftNode.x_km, leftNode.y_km);
          const pR = this.worldToScreen(rightNode.x_km, rightNode.y_km);
          const dimY = pL.y + Math.min(this.result.r_eff_km * this.scale + 24, 96);

          ctx.strokeStyle = "rgba(147, 172, 199, 0.42)";
          ctx.lineWidth = 1;
          ctx.beginPath();
          ctx.moveTo(pL.x, pL.y + 8);
          ctx.lineTo(pL.x, dimY + 4);
          ctx.moveTo(pR.x, pR.y + 8);
          ctx.lineTo(pR.x, dimY + 4);
          ctx.moveTo(pL.x, dimY);
          ctx.lineTo(pR.x, dimY);
          ctx.stroke();

          ctx.font = "500 10px JetBrains Mono, monospace";
          ctx.fillStyle = "rgba(203, 213, 225, 0.8)";
          ctx.textAlign = "center";
          ctx.textBaseline = "bottom";
          ctx.fillText(
            `d = ${this.result.d_km.toFixed(1)} km (saddle offset d/2)`,
            (pL.x + pR.x) / 2,
            dimY - 3
          );
        }
      }

      // Highlighted worst-case exposure chord Δx_min [ASM-006]
      if (this.result.delta_x_min_km > 0) {
        const pEntry = this.worldToScreen(xTrack, tl.y_entry_km);
        const pExit = this.worldToScreen(xTrack, tl.y_exit_km);

        // Soft glow under chord
        ctx.strokeStyle = "rgba(251, 191, 36, 0.25)";
        ctx.lineWidth = 7;
        ctx.beginPath();
        ctx.moveTo(pEntry.x, pEntry.y);
        ctx.lineTo(pExit.x, pExit.y);
        ctx.stroke();

        // Crisp chord line
        ctx.strokeStyle = "#fbbf24";
        ctx.lineWidth = 2.4;
        ctx.beginPath();
        ctx.moveTo(pEntry.x, pEntry.y);
        ctx.lineTo(pExit.x, pExit.y);
        ctx.stroke();

        // Entry (t=0) and Exit (t=t_exp) diamond markers
        this._drawDiamond(ctx, pEntry.x, pEntry.y, 4.5, "#fb7185", "#091321");
        this._drawDiamond(ctx, pExit.x, pExit.y, 4.5, "#fbbf24", "#091321");

        // Inline callouts
        ctx.font = "600 10px JetBrains Mono, monospace";
        ctx.textAlign = "left";
        ctx.textBaseline = "middle";
        ctx.fillStyle = "#fda4af";
        ctx.fillText("t = 0 (Entry)", pEntry.x + 9, pEntry.y - 2);
        ctx.fillStyle = "#fde68a";
        ctx.fillText("t = t_exp (Exit)", pExit.x + 9, pExit.y + 2);

        // Place Δx_min callout cleanly above the picket axis so it never overlaps P-xx pins
        this._drawPillLabel(
          ctx,
          pEntry.x - 62,
          pEntry.y - 4,
          `Δx_min ${this.result.delta_x_min_km.toFixed(1)} km`,
          "rgba(15, 23, 42, 0.92)",
          "#fde68a",
          "rgba(251, 191, 36, 0.65)"
        );
      }

      ctx.restore();
    }

    /* ---------------- Layer 5: Passive Sensor Capability Pins ---------------- */
    _renderSensorNodes(ctx) {
      const W = this.result.inputs.corridor_width_km;
      const yPicket = this.result.timeline.y_picket_km;

      // Horizontal picket axis line
      const pLeft = this.worldToScreen(0, yPicket);
      const pRight = this.worldToScreen(W, yPicket);

      ctx.save();
      ctx.setLineDash([6, 6]);
      ctx.strokeStyle = "rgba(56, 189, 248, 0.3)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(pLeft.x, pLeft.y);
      ctx.lineTo(pRight.x, pRight.y);
      ctx.stroke();
      ctx.setLineDash([]);

      // Render homogeneous passive capability pins (diamonds with acoustic ring — NOT hulls/UXVs)
      for (const node of this.result.nodes) {
        const p = this.worldToScreen(node.x_km, node.y_km);
        const isHovered = this.hoveredNode === node.index;
        const r = isHovered ? 7 : 5.5;

        // Outer sensor halo
        ctx.beginPath();
        ctx.arc(p.x, p.y, r + 4, 0, Math.PI * 2);
        ctx.strokeStyle = isHovered
          ? "rgba(125, 211, 252, 0.85)"
          : "rgba(56, 189, 248, 0.35)";
        ctx.lineWidth = 1.2;
        ctx.stroke();

        // Capability pin diamond
        this._drawDiamond(ctx, p.x, p.y, r, "#38bdf8", "#071423");

        // Node label if spacing allows readability
        if (this.result.d_km * this.scale >= 28 || isHovered) {
          ctx.font = "600 9.5px JetBrains Mono, monospace";
          ctx.fillStyle = isHovered ? "#ffffff" : "rgba(186, 230, 253, 0.88)";
          ctx.textAlign = "center";
          ctx.textBaseline = "bottom";
          ctx.fillText(node.label, p.x, p.y - 10);
        }
      }
      ctx.restore();
    }

    /* ---------------- Layer 6: Animated Yasen-M Submarine & Segmented Wake ---------------- */
    _renderSubmarineTrack(ctx) {
      if (!this.subState) return;
      const tl = this.result.timeline;
      const subX = this.subState.x_km;
      const subY = this.subState.y_km;
      const detected = this.subState.detected;

      const pSub = this.worldToScreen(subX, subY);

      ctx.save();

      // 6a. Faded wake trail (tail behind submarine up to wakeLengthKm)
      const wakeLengthKm = Math.max(8, this.result.inputs.transit_depth_km * 0.28);
      const wakeStartKm = Math.max(tl.y_start_km, subY - wakeLengthKm);
      const steps = 28;
      if (subY > wakeStartKm) {
        for (let i = 0; i < steps; i++) {
          const f0 = i / steps;
          const f1 = (i + 1) / steps;
          const y0 = wakeStartKm + (subY - wakeStartKm) * f0;
          const y1 = wakeStartKm + (subY - wakeStartKm) * f1;
          const yMid = (y0 + y1) / 2;

          const segInside =
            this.result.delta_x_min_km > 0 &&
            yMid >= tl.y_entry_km &&
            yMid <= tl.y_exit_km;

          const a0 = this.worldToScreen(subX, y0);
          const a1 = this.worldToScreen(subX, y1);
          const alpha = Math.pow(f1, 1.5) * (segInside ? 0.85 : 0.45);

          ctx.strokeStyle = segInside
            ? `rgba(255, 107, 107, ${alpha.toFixed(3)})`
            : `rgba(148, 184, 218, ${alpha.toFixed(3)})`;
          ctx.lineWidth = segInside ? 3.4 : 2.2;
          ctx.lineCap = "round";
          ctx.beginPath();
          ctx.moveTo(a0.x, a0.y);
          ctx.lineTo(a1.x, a1.y);
          ctx.stroke();
        }
      }

      // 6b. Active acoustic bearing lines from detecting passive node(s) when inside R_eff
      if (detected) {
        const rEff = this.result.r_eff_km;
        for (const node of this.result.nodes) {
          const distKm = Math.hypot(node.x_km - subX, node.y_km - subY);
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

        // Pulsing active detection sonar ring around submarine
        const pulse = (Math.sin(this.animPhase * 4.5) + 1) * 0.5;
        ctx.beginPath();
        ctx.arc(pSub.x, pSub.y, 15 + pulse * 9, 0, Math.PI * 2);
        ctx.strokeStyle = `rgba(255, 92, 92, ${(0.75 - pulse * 0.45).toFixed(3)})`;
        ctx.lineWidth = 2;
        ctx.stroke();
      }

      // 6c. Crisp top-down Yasen-M SSGN vector silhouette pointing South (+y)
      this._drawYasenMIcon(ctx, pSub.x, pSub.y, detected, this.subState.status);

      // 6d. Tactical contact tag cleanly offset from picket row so sensor pins stay unobstructed
      const tr = this.result.tracking || null;
      const trackerLocked = Boolean(
        tr && tr.handoff_pass && this.subState.t_s >= tr.t_handoff_s && subY <= tr.y_prosecute_end_km + 0.5
      );
      const statusTextMap = {
        PRE_ENTRY: "YASEN-M · UNDETECTED",
        DETECTED: "YASEN-M · BARRIER DETECT",
        CONTACT_LOST: "YASEN-M · CONTACT LOST",
        BYPASSED: "YASEN-M · BYPASSED (GAP)",
      };
      const tagText = trackerLocked
        ? "YASEN-M · TRACKER LOCKED"
        : statusTextMap[this.subState.status] || "YASEN-M";
      const bg = trackerLocked
        ? "rgba(6, 78, 59, 0.92)"
        : detected
        ? "rgba(136, 19, 55, 0.92)"
        : this.subState.status === "BYPASSED"
        ? "rgba(127, 29, 29, 0.88)"
        : "rgba(15, 23, 42, 0.88)";
      const fg = trackerLocked ? "#a7f3d0" : detected ? "#ffe4e6" : "#cbd5e1";
      const border = trackerLocked
        ? "#34d399"
        : detected
        ? "#ff5c5c"
        : "rgba(148, 163, 184, 0.45)";

      const pPicketY = this.worldToScreen(subX, tl.y_picket_km).y;
      const nearPicket = Math.abs(pSub.y - pPicketY) < 26;
      const tagX = pSub.x + 96;
      const tagY = nearPicket ? pPicketY - 30 : pSub.y;

      // Subtle leader line from submarine to pill when offset vertically
      if (nearPicket) {
        ctx.strokeStyle = border;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(pSub.x + 12, pSub.y - 6);
        ctx.lineTo(tagX - 78, tagY + 4);
        ctx.stroke();
      }

      this._drawPillLabel(ctx, tagX, tagY, tagText, bg, fg, border);

      ctx.restore();
    }

    _drawYasenMIcon(ctx, cx, cy, detected, status) {
      ctx.save();
      ctx.translate(cx, cy);

      const hullFill = detected
        ? "#ff5c5c"
        : status === "CONTACT_LOST"
        ? "#94a3b8"
        : "#64748b";
      const hullStroke = detected ? "#fff1f2" : "#cbd5e1";

      // Subtle glow when detected
      if (detected) {
        ctx.shadowColor = "rgba(255, 92, 92, 0.85)";
        ctx.shadowBlur = 12;
      }

      // Stern stabilizers (top since heading is downward / South)
      ctx.fillStyle = hullFill;
      ctx.strokeStyle = hullStroke;
      ctx.lineWidth = 1.1;

      ctx.beginPath();
      ctx.moveTo(-6, -12);
      ctx.lineTo(6, -12);
      ctx.lineTo(4.5, -9);
      ctx.lineTo(-4.5, -9);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();

      // Streamlined tear-drop SSGN hull pointing downward (+y)
      ctx.beginPath();
      ctx.moveTo(0, -14); // Stern tip
      ctx.quadraticCurveTo(4.5, -8, 4.2, 2);
      ctx.quadraticCurveTo(4.0, 11, 0, 14.5); // Bow
      ctx.quadraticCurveTo(-4.0, 11, -4.2, 2);
      ctx.quadraticCurveTo(-4.5, -8, 0, -14);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();

      // Forward sail / conning tower
      ctx.shadowBlur = 0;
      ctx.fillStyle = detected ? "#ffe4e6" : "#e2e8f0";
      ctx.beginPath();
      ctx.roundRect(-1.5, 1.5, 3, 5.5, 1.2);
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
      ctx.lineWidth = 1.5;
      ctx.stroke();
      ctx.restore();
    }

    _drawPillLabel(ctx, cx, cy, text, bg, fg, border) {
      ctx.save();
      ctx.font = "600 10px JetBrains Mono, monospace";
      const metrics = ctx.measureText(text);
      const padX = 7;
      const w = metrics.width + padX * 2;
      const h = 19;
      const x = cx - w / 2;
      const y = cy - h / 2;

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
      ctx.fillText(text, cx, cy + 0.5);
      ctx.restore();
    }

    _renderScaleBar(ctx) {
      const targetPx = 90;
      const rawKm = targetPx / this.scale;
      const nice = [1, 2, 5, 10, 20, 25, 50, 100, 200];
      let barKm = nice[nice.length - 1];
      for (const n of nice) {
        if (n >= rawKm) {
          barKm = n;
          break;
        }
      }
      const barPx = barKm * this.scale;
      const x = 18;
      const y = 20;

      ctx.save();
      ctx.strokeStyle = "rgba(203, 213, 225, 0.72)";
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      ctx.moveTo(x, y - 4);
      ctx.lineTo(x, y);
      ctx.lineTo(x + barPx, y);
      ctx.lineTo(x + barPx, y - 4);
      ctx.stroke();

      ctx.font = "600 10px JetBrains Mono, monospace";
      ctx.fillStyle = "rgba(203, 213, 225, 0.85)";
      ctx.textAlign = "center";
      ctx.textBaseline = "top";
      ctx.fillText(`${barKm} km`, x + barPx / 2, y + 4);
      ctx.restore();
    }
  }

  global.BarrierCanvasRenderer = BarrierCanvasRenderer;
})(window);
