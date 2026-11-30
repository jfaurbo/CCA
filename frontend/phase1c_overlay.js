/**
 * Phase 1c Deterministic Effectors, Derived Engagement Depth Band, & Loitering Munition Field Overlay.
 *
 * Plugs cleanly into BarrierCanvasRenderer's "phase1c_effector_overlay" layer hook.
 * All engagement band bounds, trajectories, P_eff, and even peer re-spacing coordinates
 * are computed strictly by the Python backend (backend/effector_model.py).
 */

(function (global) {
  "use strict";

  function sampleVehicle(vehicle, tS) {
    const wps = vehicle.waypoints || [];
    if (wps.length === 0) return null;
    if (tS <= wps[0].t_s) return { ...wps[0], trail: [wps[0]] };
    const trail = [wps[0]];
    for (let i = 0; i < wps.length - 1; i++) {
      const w0 = wps[i];
      const w1 = wps[i + 1];
      if (tS <= w1.t_s) {
        const span = Math.max(1e-6, w1.t_s - w0.t_s);
        const frac = Math.max(0, Math.min(1, (tS - w0.t_s) / span));
        const cur = {
          t_s: tS,
          x_km: w0.x_km + frac * (w1.x_km - w0.x_km),
          y_km: w0.y_km + frac * (w1.y_km - w0.y_km),
          state: w0.state,
          bubble_active: w0.bubble_active,
        };
        trail.push(cur);
        return { ...cur, trail };
      }
      trail.push(w1);
    }
    const last = wps[wps.length - 1];
    return { ...last, trail };
  }

  function renderPhase1cOverlay(ctx, renderer) {
    const result = renderer.result;
    const subState = renderer.subState;
    if (!result || !result.effector) return;

    const eff = result.effector;
    const tl = result.timeline;
    const tS = subState ? subState.t_s : tl.t_start_s;

    // 1. Derived Engagement Depth Band anchored at y_handoff [ASM-024]
    if (eff.engagement_band && eff.engagement_band.active) {
      _renderEngagementBand(ctx, renderer, result, eff);
    }

    // 1b. Underwater acoustic comms links between loitering field tiers [ASM-030]
    if (eff.comms_links && eff.comms_links.length > 0) {
      ctx.save();
      for (const lnk of eff.comms_links) {
        if (tS < lnk.t_start_s) continue;
        const active = tS <= lnk.t_end_s;
        const p1 = renderer.worldToScreen(lnk.from_x_km, lnk.from_y_km);
        const p2 = renderer.worldToScreen(lnk.to_x_km, lnk.to_y_km);
        ctx.setLineDash([4, 4]);
        ctx.strokeStyle = active ? "rgba(56, 189, 248, 0.82)" : "rgba(56, 189, 248, 0.24)";
        ctx.lineWidth = active ? 1.8 : 1.0;
        ctx.beginPath();
        ctx.moveTo(p1.x, p1.y);
        ctx.lineTo(p2.x, p2.y);
        ctx.stroke();
        ctx.setLineDash([]);
      }
      ctx.restore();
    }

    // 2. Effector vehicles (Delivery origin + weapon OR tapered loitering munition field + re-spacing peers)
    _renderEffectorVehicles(ctx, renderer, result, eff, tS);

    // 3. Deterministic Neutralization Marker anchored on actual turned/evasive trajectory [ASM-022, ASM-023]
    if (eff.outcome.engaged && tS >= eff.engagement_band.t_neutralized_s) {
      const nx = eff.engagement_band.x_end_km !== undefined ? eff.engagement_band.x_end_km : tl.x_track_km;
      const pNeut = renderer.worldToScreen(nx, eff.engagement_band.y_end_km);
      ctx.save();
      ctx.strokeStyle = "#fb923c";
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.arc(pNeut.x, pNeut.y, 12, 0, Math.PI * 2);
      ctx.stroke();

      ctx.beginPath();
      ctx.moveTo(pNeut.x - 6, pNeut.y - 6);
      ctx.lineTo(pNeut.x + 6, pNeut.y + 6);
      ctx.moveTo(pNeut.x + 6, pNeut.y - 6);
      ctx.lineTo(pNeut.x - 6, pNeut.y + 6);
      ctx.stroke();

      renderer.drawPillOffset(
        ctx,
        pNeut.x,
        pNeut.y,
        "left",
        22,
        `✦ NEUTRALIZED (P_eff ${(eff.outcome.p_eff_effective * 100).toFixed(0)}%)`,
        "rgba(124, 45, 18, 0.92)",
        "#fed7aa",
        "#fb923c",
        true
      );
      ctx.restore();
    }
  }

  function _renderEngagementBand(ctx, renderer, result, eff) {
    const band = eff.engagement_band;
    const yStartPx = renderer.worldToScreen(0, band.y_start_km).y;
    const yEndPx = renderer.worldToScreen(0, band.y_end_km).y;
    const hPx = Math.max(2, yEndPx - yStartPx);

    ctx.save();
    ctx.fillStyle = "rgba(251, 146, 60, 0.085)";
    ctx.fillRect(0, yStartPx, renderer.cssWidth, hPx);

    ctx.setLineDash([6, 4]);
    ctx.strokeStyle = "rgba(251, 146, 60, 0.58)";
    ctx.lineWidth = 1.25;
    ctx.beginPath();
    ctx.moveTo(0, yStartPx);
    ctx.lineTo(renderer.cssWidth, yStartPx);
    ctx.moveTo(0, yEndPx);
    ctx.lineTo(renderer.cssWidth, yEndPx);
    ctx.stroke();
    ctx.setLineDash([]);

    // Right-aligned band annotation
    const labelY = yStartPx + hPx / 2;
    const vEv = result.v_evade_knots ? ` · vs ${Math.round(result.v_evade_knots)} kt evade` : "";
    renderer.drawPillOffset(
      ctx,
      renderer.cssWidth - 10,
      labelY,
      "left",
      2,
      `ENGAGEMENT BAND · ${band.band_depth_km.toFixed(1)} km${vEv}`,
      "rgba(67, 20, 7, 0.88)",
      "#fdba74",
      "rgba(251, 146, 60, 0.55)",
      false
    );
    ctx.restore();
  }

  function _renderEffectorVehicles(ctx, renderer, result, eff, tS) {
    const vehicles = eff.vehicles || [];
    if (vehicles.length === 0) return;

    ctx.save();
    for (const veh of vehicles) {
      const sample = sampleVehicle(veh, tS);
      if (!sample) continue;

      const p = renderer.worldToScreen(sample.x_km, sample.y_km);
      const isExpended = sample.state === "EXPENDED";
      const isRecovering = sample.state === "RECOVERING";
      const isEngaged = sample.state === "ENGAGED";
      const isTransiting = sample.state === "TRANSITING";

      // 1. Accumulated transparent travel path (shows weapon flight, loiter convergence, and peer re-spacing!)
      if (sample.trail.length >= 2) {
        const moved =
          Math.hypot(
            sample.trail[sample.trail.length - 1].x_km - sample.trail[0].x_km,
            sample.trail[sample.trail.length - 1].y_km - sample.trail[0].y_km
          ) > 0.1;

        if (moved) {
          ctx.save();
          ctx.lineCap = "round";
          ctx.lineWidth = veh.kind === "loitering_peer" ? 2.2 : 3.0;
          if (isExpended) {
            ctx.strokeStyle = "rgba(148, 163, 184, 0.24)";
          } else if (isRecovering) {
            ctx.setLineDash([4, 3]);
            ctx.strokeStyle = "rgba(56, 189, 248, 0.58)";
          } else {
            ctx.strokeStyle = "rgba(251, 146, 60, 0.55)";
          }
          ctx.beginPath();
          for (let i = 0; i < sample.trail.length; i++) {
            const pt = renderer.worldToScreen(sample.trail[i].x_km, sample.trail[i].y_km);
            if (i === 0) ctx.moveTo(pt.x, pt.y);
            else ctx.lineTo(pt.x, pt.y);
          }
          ctx.stroke();
          ctx.setLineDash([]);
          ctx.restore();
        }
      }

      // 2. Delivery origin marker + launch standoff ring
      if (veh.kind === "delivery_origin") {
        const rLaunchPx = eff.r_launch_km * renderer.scale;
        if (rLaunchPx > 6) {
          ctx.save();
          ctx.setLineDash([4, 6]);
          ctx.strokeStyle = isRecovering
            ? "rgba(251, 191, 36, 0.45)"
            : "rgba(251, 146, 60, 0.26)";
          ctx.lineWidth = 1.1;
          ctx.beginPath();
          ctx.arc(p.x, p.y, rLaunchPx, 0, Math.PI * 2);
          ctx.stroke();
          ctx.restore();
        }

        // Square launcher origin icon
        ctx.fillStyle = isRecovering ? "#fbbf24" : "#fb923c";
        ctx.strokeStyle = "#061221";
        ctx.lineWidth = 1.4;
        ctx.beginPath();
        ctx.roundRect(p.x - 5.5, p.y - 5.5, 11, 11, 2);
        ctx.fill();
        ctx.stroke();

        renderer.drawPillOffset(
          ctx,
          p.x,
          p.y,
          "left",
          18,
          isRecovering ? "ORIGIN · RECOVERING" : `ORIGIN (${eff.delivery_offset_km.toFixed(0)} km)`,
          isRecovering ? "rgba(69, 26, 3, 0.9)" : "rgba(15, 23, 42, 0.88)",
          isRecovering ? "#fde68a" : "#fdba74",
          isRecovering ? "#fbbf24" : "rgba(251, 146, 60, 0.65)",
          true
        );

        renderer.registerHitTarget({
          type: "effector",
          effectorId: eff.effector_id,
          id: veh.id,
          label: `${eff.effector_name} — Delivery Origin`,
          sublabel: `Offset ${eff.delivery_offset_km.toFixed(0)} km · Envelope ${eff.max_envelope_km.toFixed(1)} km`,
          x: p.x,
          y: p.y,
          r: 16,
          priority: 4,
        });
        continue;
      }

      // 3. Delivered weapon projectile / torpedo
      if (veh.kind === "weapon_effector") {
        if (sample.state === "READY" || isExpended) continue;

        if (sample.bubble_active && veh.r_bubble_km > 0) {
          const rPx = veh.r_bubble_km * renderer.scale;
          ctx.beginPath();
          ctx.arc(p.x, p.y, rPx, 0, Math.PI * 2);
          ctx.fillStyle = "rgba(251, 146, 60, 0.14)";
          ctx.fill();
          ctx.strokeStyle = "rgba(251, 146, 60, 0.85)";
          ctx.lineWidth = 1.6;
          ctx.stroke();
        }

        // Sharp effector dart
        ctx.fillStyle = "#fb923c";
        ctx.strokeStyle = "#ffffff";
        ctx.lineWidth = 1.2;
        ctx.beginPath();
        ctx.moveTo(p.x + 8, p.y);
        ctx.lineTo(p.x - 5, p.y - 4.5);
        ctx.lineTo(p.x - 3, p.y);
        ctx.lineTo(p.x - 5, p.y + 4.5);
        ctx.closePath();
        ctx.fill();
        ctx.stroke();

        renderer.drawPillOffset(
          ctx,
          p.x,
          p.y,
          "left",
          18,
          `${veh.label} · ${isEngaged ? "ENGAGING" : "INBOUND"}`,
          "rgba(124, 45, 18, 0.92)",
          "#fed7aa",
          "#fb923c",
          true
        );

        renderer.registerHitTarget({
          type: "effector",
          effectorId: eff.effector_id,
          id: veh.id,
          label: `${eff.effector_name}`,
          sublabel: `State: ${sample.state} · P_eff=${(eff.outcome.p_eff_effective * 100).toFixed(0)}%`,
          x: p.x,
          y: p.y,
          r: 16,
          priority: 5,
        });
        continue;
      }

      // 4. Loitering Munition Field units (active trigger + even re-spacing peers) [ASM-021, ASM-026]
      if (veh.kind === "loitering_munition" || veh.kind === "loitering_peer") {
        const rPx = veh.r_bubble_km * renderer.scale;
        const isPrimary = veh.kind === "loitering_munition";

        // Activation bubble
        if (!isExpended && rPx >= 3) {
          ctx.beginPath();
          ctx.arc(p.x, p.y, rPx, 0, Math.PI * 2);
          if (isEngaged) {
            ctx.fillStyle = "rgba(244, 63, 94, 0.22)";
            ctx.strokeStyle = "rgba(251, 113, 133, 0.95)";
            ctx.lineWidth = 1.8;
          } else if (isRecovering) {
            ctx.fillStyle = "rgba(56, 189, 248, 0.08)";
            ctx.strokeStyle = "rgba(56, 189, 248, 0.55)";
            ctx.lineWidth = 1.2;
          } else {
            ctx.fillStyle = "rgba(251, 146, 60, 0.035)";
            ctx.strokeStyle = isPrimary
              ? "rgba(251, 146, 60, 0.45)"
              : "rgba(251, 146, 60, 0.16)";
            ctx.lineWidth = 0.9;
          }
          ctx.fill();
          ctx.stroke();
        }

        // Triangle munition marker (or desaturated X when EXPENDED)
        if (isExpended) {
          ctx.strokeStyle = "#64748b";
          ctx.lineWidth = 1.6;
          ctx.beginPath();
          ctx.moveTo(p.x - 4.5, p.y - 4.5);
          ctx.lineTo(p.x + 4.5, p.y + 4.5);
          ctx.moveTo(p.x + 4.5, p.y - 4.5);
          ctx.lineTo(p.x - 4.5, p.y + 4.5);
          ctx.stroke();
        } else {
          ctx.fillStyle = isEngaged
            ? "#fb7185"
            : isRecovering
            ? "#38bdf8"
            : isPrimary
            ? "#fb923c"
            : "rgba(251, 146, 60, 0.58)";
          ctx.strokeStyle = "#061221";
          ctx.lineWidth = 1.1;
          const sz = isPrimary || isRecovering ? 5.2 : 3.6;
          ctx.beginPath();
          ctx.moveTo(p.x, p.y - sz);
          ctx.lineTo(p.x + sz, p.y + sz * 0.85);
          ctx.lineTo(p.x - sz, p.y + sz * 0.85);
          ctx.closePath();
          ctx.fill();
          ctx.stroke();
        }

        if (isPrimary && (isTransiting || isEngaged)) {
          renderer.drawPillOffset(
            ctx,
            p.x,
            p.y,
            "left",
            18,
            `${veh.label} · ${isEngaged ? "ENGAGING" : "CONVERGING"}`,
            "rgba(136, 19, 55, 0.92)",
            "#ffe4e6",
            "#fb7185",
            true
          );
        } else if (veh.kind === "loitering_peer" && isRecovering && veh.id.endsWith("R1")) {
          renderer.drawPillOffset(
            ctx,
            p.x,
            p.y,
            "right",
            16,
            "RE-SPACING (RECOVERING)",
            "rgba(12, 74, 110, 0.9)",
            "#bae6fd",
            "#38bdf8",
            true
          );
        }

        renderer.registerHitTarget({
          type: "effector",
          effectorId: eff.effector_id,
          id: veh.id,
          label: `${veh.label} · Loitering Munition`,
          sublabel: `State: ${sample.state} · R_loiter=${eff.r_loiter_km.toFixed(1)} km`,
          x: p.x,
          y: p.y,
          r: 13,
          priority: isPrimary ? 4 : 2,
        });
      }
    }

    ctx.restore();
  }

  global.Phase1cOverlayRenderer = { renderPhase1cOverlay };
})(window);
