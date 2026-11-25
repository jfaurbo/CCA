/**
 * Stage 1b Behind-Picket Tracking Distribution, AOU Growth, & Handoff Canvas Overlay.
 *
 * Plugs cleanly into BarrierCanvasRenderer's "stage1b_tracking_overlay" layer hook.
 * All distribution counts, coordinates, feasibility, and handoff times are computed
 * strictly by the Python backend (backend/tracking_model.py).
 */

(function (global) {
  "use strict";

  function clamp(v, lo, hi) {
    return Math.max(lo, Math.min(hi, v));
  }

  function renderStage1bOverlay(ctx, renderer) {
    const result = renderer.result;
    const subState = renderer.subState;
    if (!result || !result.tracking) return;

    const tr = result.tracking;
    const tl = result.timeline;
    const W = result.inputs.corridor_width_km;
    const tS = subState ? subState.t_s : tl.t_start_s;
    const hasCue = !result.has_coverage_gap && result.delta_x_min_km > 0;

    // 1. Behind-picket prosecution depth zone [y_picket .. y_prosecute_end]
    _renderProsecutionZone(ctx, renderer, W, tr);

    // 2. Automated behind-picket distribution & archetype-specific animated visuals
    if (tr.mode === "uuv_relay_field") {
      _renderUuvRelayField(ctx, renderer, result, tr, tS, hasCue);
    } else {
      _renderStationedResponder(ctx, renderer, result, tr, tS, hasCue);
    }

    // 3. Expanding / Locked AOU Ring r_AOU(t) = r_0 + v_sub * t [ASM-011]
    _renderAouAndHandoff(ctx, renderer, result, tr, tS, hasCue);
  }

  function _renderProsecutionZone(ctx, renderer, W, tr) {
    const pTopLeft = renderer.worldToScreen(0, tr.y_prosecute_start_km);
    const pBotRight = renderer.worldToScreen(W, tr.y_prosecute_end_km);
    const zW = pBotRight.x - pTopLeft.x;
    const zH = pBotRight.y - pTopLeft.y;

    ctx.save();
    ctx.fillStyle = "rgba(99, 102, 241, 0.055)";
    ctx.fillRect(pTopLeft.x, pTopLeft.y, zW, zH);

    // Prosecution boundary line at y_picket + D_prosecute
    ctx.setLineDash([7, 5]);
    ctx.strokeStyle = "rgba(129, 140, 248, 0.55)";
    ctx.lineWidth = 1.4;
    ctx.beginPath();
    ctx.moveTo(pTopLeft.x, pBotRight.y);
    ctx.lineTo(pBotRight.x, pBotRight.y);
    ctx.stroke();
    ctx.setLineDash([]);

    ctx.font = "600 10px JetBrains Mono, monospace";
    ctx.fillStyle = "rgba(165, 180, 252, 0.82)";
    ctx.textAlign = "right";
    ctx.textBaseline = "bottom";
    ctx.fillText(
      `D_prosecute = ${tr.d_prosecute_km.toFixed(0)} km · ${tr.archetype_name.toUpperCase()}`,
      pBotRight.x - 10,
      pBotRight.y - 5
    );
    ctx.restore();
  }

  /* ---------------- UUV Relay Field / Comm-Surface [ASM-014] ---------------- */
  function _renderUuvRelayField(ctx, renderer, result, tr, tS, hasCue) {
    const rPx = tr.r_track_eff_km * renderer.scale;

    // Index active column relay events by asset_id
    const relayById = new Map();
    for (const ev of tr.relay_events) {
      relayById.set(ev.asset_id, ev);
    }

    ctx.save();

    // 1. Background calculated-density UUV field nodes
    for (const stn of tr.stations) {
      const p = renderer.worldToScreen(stn.x_km, stn.y_km);
      const isTrackCol = stn.is_responder;

      if (!isTrackCol) {
        // Subtle field coverage bubble
        if (rPx >= 4) {
          ctx.beginPath();
          ctx.arc(p.x, p.y, rPx, 0, Math.PI * 2);
          ctx.fillStyle = "rgba(45, 212, 191, 0.03)";
          ctx.fill();
          ctx.strokeStyle = "rgba(45, 212, 191, 0.14)";
          ctx.lineWidth = 0.8;
          ctx.stroke();
        }
        // Compact UUV field node marker
        ctx.fillStyle = "rgba(94, 234, 212, 0.45)";
        ctx.beginPath();
        ctx.arc(p.x, p.y, 2.5, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    // 2. Relay chain connectors along submarine track column
    if (tr.relay_events.length >= 2) {
      ctx.setLineDash([3, 4]);
      ctx.strokeStyle = "rgba(45, 212, 191, 0.45)";
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      for (let i = 0; i < tr.relay_events.length; i++) {
        const p = renderer.worldToScreen(tr.relay_events[i].x_km, tr.relay_events[i].y_km);
        if (i === 0) ctx.moveTo(p.x, p.y);
        else ctx.lineTo(p.x, p.y);
      }
      ctx.stroke();
      ctx.setLineDash([]);
    }

    // 3. Active column UUV nodes: STANDBY -> TRACKING -> COMM_SURFACE (pop-up!)
    const subY = result.timeline.y_entry_km + result.timeline.v_km_s * tS;
    const pSub = renderer.worldToScreen(result.timeline.x_track_km, subY);

    for (const ev of tr.relay_events) {
      const p = renderer.worldToScreen(ev.x_km, ev.y_km);
      const isTracking =
        hasCue && tr.feasible && tS >= ev.t_acquire_s && tS <= ev.t_release_s;
      const isSurfacing =
        hasCue &&
        tr.feasible &&
        ev.t_surface_end_s !== null &&
        tS > ev.t_release_s &&
        tS <= ev.t_surface_end_s;
      const isDone =
        hasCue &&
        tr.feasible &&
        ev.t_surface_end_s !== null &&
        tS > ev.t_surface_end_s;

      // Relay cell bubble
      ctx.beginPath();
      ctx.arc(p.x, p.y, rPx, 0, Math.PI * 2);
      if (isTracking) {
        ctx.fillStyle = "rgba(16, 185, 129, 0.20)";
        ctx.strokeStyle = "rgba(52, 211, 153, 0.92)";
        ctx.lineWidth = 1.8;
      } else if (isSurfacing) {
        ctx.fillStyle = "rgba(56, 189, 248, 0.10)";
        ctx.strokeStyle = "rgba(125, 211, 252, 0.55)";
        ctx.lineWidth = 1.1;
      } else {
        ctx.fillStyle = "rgba(45, 212, 191, 0.06)";
        ctx.strokeStyle = "rgba(45, 212, 191, 0.34)";
        ctx.lineWidth = 1;
      }
      ctx.fill();
      ctx.stroke();

      // Acoustic tracking vector when actively relaying contact
      if (isTracking) {
        ctx.save();
        ctx.setLineDash([4, 3]);
        ctx.strokeStyle = "rgba(52, 211, 153, 0.85)";
        ctx.lineWidth = 1.6;
        ctx.beginPath();
        ctx.moveTo(p.x, p.y);
        ctx.lineTo(pSub.x, pSub.y);
        ctx.stroke();
        ctx.restore();
      }

      // Pop-up Comm-Surface expanding RF/Satcom ripples after finishing track leg
      if (isSurfacing) {
        const surfFrac = clamp(
          (tS - ev.t_release_s) / Math.max(1, ev.t_surface_end_s - ev.t_release_s),
          0,
          1
        );
        const pulse = (renderer.animPhase * 1.4 + ev.tier_index * 0.3) % 1;
        ctx.beginPath();
        ctx.arc(p.x, p.y, 7 + pulse * 14, 0, Math.PI * 2);
        ctx.strokeStyle = `rgba(125, 211, 252, ${(0.85 * (1 - pulse)).toFixed(3)})`;
        ctx.lineWidth = 1.6;
        ctx.stroke();

        renderer._drawPillLabel(
          ctx,
          p.x - 62,
          p.y,
          `▲ SURF/COMMS ${Math.round(surfFrac * 100)}%`,
          "rgba(12, 74, 110, 0.92)",
          "#bae6fd",
          "#38bdf8"
        );
      }

      // UUV core icon
      ctx.fillStyle = isTracking
        ? "#34d399"
        : isSurfacing
        ? "#7dd3fc"
        : isDone
        ? "#475569"
        : "#2dd4bf";
      ctx.strokeStyle = "#061221";
      ctx.lineWidth = 1.3;
      ctx.beginPath();
      ctx.arc(p.x, p.y, isTracking || isSurfacing ? 5 : 3.8, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();

      if (isTracking) {
        renderer._drawPillLabel(
          ctx,
          p.x - 56,
          p.y,
          `RELAY T${ev.tier_index + 1} TRACK`,
          "rgba(6, 78, 59, 0.92)",
          "#a7f3d0",
          "#34d399"
        );
      }
    }

    // Field density annotation badge in bottom-left of prosecution zone
    const pZoneBL = renderer.worldToScreen(0, tr.y_prosecute_end_km);
    renderer._drawPillLabel(
      ctx,
      pZoneBL.x + 115,
      pZoneBL.y - 16,
      `UUV FIELD: ${tr.lateral_columns}×${tr.relay_tiers} (${tr.total_tracking_assets} UUVs · ${tr.field_density_per_1000km2.toFixed(1)}/1k km²)`,
      "rgba(15, 23, 42, 0.90)",
      "#99f6e4",
      "rgba(45, 212, 191, 0.5)"
    );

    ctx.restore();
  }

  /* -------- Stationed / Dispatched Archetypes (MPA, Helo, USV, Crewed/SSK, Rocket) -------- */
  function _renderStationedResponder(ctx, renderer, result, tr, tS, hasCue) {
    const tl = result.timeline;
    const W = result.inputs.corridor_width_km;
    const rTrackPx = tr.r_track_eff_km * renderer.scale;

    ctx.save();

    // 1. Render behind-picket standby patrol line & automated lateral station markers
    const isStandoff = tr.mode === "air_sonobuoy" || tr.mode === "rocket_sensor";
    const visualLaunchY = isStandoff
      ? Math.min(tr.launch_y_km, tr.y_prosecute_end_km + 12)
      : tr.launch_y_km;

    if (!isStandoff && tr.stations.length > 0) {
      const yLine = tr.stations[0].y_km;
      const pL = renderer.worldToScreen(0, yLine);
      const pR = renderer.worldToScreen(W, yLine);
      ctx.setLineDash([4, 6]);
      ctx.strokeStyle = "rgba(165, 180, 252, 0.25)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(pL.x, pL.y);
      ctx.lineTo(pR.x, pR.y);
      ctx.stroke();
      ctx.setLineDash([]);
    }

    for (const stn of tr.stations) {
      const sy = isStandoff ? visualLaunchY : stn.y_km;
      const p = renderer.worldToScreen(stn.x_km, sy);

      // Standby non-responding stations stay on patrol line
      if (!stn.is_responder || !hasCue || tS < tr.t_cue_s) {
        _drawTrackerMarker(ctx, p.x, p.y, tr.mode, stn.is_responder, false);
        ctx.font = "500 9.5px JetBrains Mono, monospace";
        ctx.fillStyle = stn.is_responder
          ? "rgba(199, 210, 254, 0.9)"
          : "rgba(148, 163, 184, 0.65)";
        ctx.textAlign = "center";
        ctx.textBaseline = "top";
        ctx.fillText(
          isStandoff ? `${stn.id} (${tr.standby_offset_km.toFixed(0)} km)` : stn.id,
          p.x,
          p.y + 9
        );
      } else {
        // Faint origin ghost where responding station launched from
        ctx.strokeStyle = "rgba(165, 180, 252, 0.35)";
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.arc(p.x, p.y, 4, 0, Math.PI * 2);
        ctx.stroke();
      }
    }

    // 2. Render intercept dashed vector from responder origin to handoff point
    const pOrigin = renderer.worldToScreen(tr.launch_x_km, visualLaunchY);
    const pHandoff = renderer.worldToScreen(tr.handoff_x_km, tr.handoff_y_km);
    if (hasCue) {
      ctx.setLineDash([5, 4]);
      ctx.strokeStyle = tr.handoff_pass
        ? "rgba(52, 211, 153, 0.55)"
        : "rgba(251, 113, 133, 0.55)";
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.moveTo(pOrigin.x, pOrigin.y);
      ctx.lineTo(pHandoff.x, pHandoff.y);
      ctx.stroke();
      ctx.setLineDash([]);
    }

    // 3. Render deployed static/dipping bubbles (Sonobuoys, Rocket Splashes, Helo Dips)
    if (hasCue && tr.relay_events.length > 0) {
      for (const ev of tr.relay_events) {
        // Rocket in-flight streak between t_launch and t_acquire
        if (ev.kind === "rocket_splash" && tS >= ev.t_launch_s && tS < ev.t_acquire_s) {
          const frac = clamp(
            (tS - ev.t_launch_s) / Math.max(1e-3, ev.t_acquire_s - ev.t_launch_s),
            0,
            1
          );
          const rx = tr.launch_x_km + frac * (ev.x_km - tr.launch_x_km);
          const ry = visualLaunchY + frac * (ev.y_km - visualLaunchY);
          const pRkt = renderer.worldToScreen(rx, ry);

          ctx.strokeStyle = "rgba(251, 146, 60, 0.9)";
          ctx.lineWidth = 2.4;
          ctx.beginPath();
          ctx.moveTo(pOrigin.x, pOrigin.y);
          ctx.lineTo(pRkt.x, pRkt.y);
          ctx.stroke();

          _drawTrackerMarker(ctx, pRkt.x, pRkt.y, "rocket_sensor", true, true);
        }

        // Deployed bubble once t >= t_acquire_s
        if (tS >= ev.t_acquire_s && (tr.handoff_pass || ev.tier_index === 0)) {
          const pEv = renderer.worldToScreen(ev.x_km, ev.y_km);
          const isActiveNow = tS <= ev.t_release_s;

          ctx.beginPath();
          ctx.arc(pEv.x, pEv.y, rTrackPx, 0, Math.PI * 2);
          if (ev.kind === "helo_dip") {
            ctx.fillStyle = isActiveNow
              ? "rgba(168, 85, 247, 0.18)"
              : "rgba(168, 85, 247, 0.05)";
            ctx.strokeStyle = isActiveNow
              ? "rgba(192, 132, 252, 0.9)"
              : "rgba(192, 132, 252, 0.28)";
          } else if (ev.kind === "rocket_splash") {
            ctx.fillStyle = isActiveNow
              ? "rgba(251, 146, 60, 0.18)"
              : "rgba(251, 146, 60, 0.05)";
            ctx.strokeStyle = isActiveNow
              ? "rgba(251, 146, 60, 0.92)"
              : "rgba(251, 146, 60, 0.30)";
          } else {
            ctx.fillStyle = isActiveNow
              ? "rgba(16, 185, 129, 0.16)"
              : "rgba(16, 185, 129, 0.05)";
            ctx.strokeStyle = isActiveNow
              ? "rgba(52, 211, 153, 0.88)"
              : "rgba(52, 211, 153, 0.28)";
          }
          ctx.lineWidth = isActiveNow ? 1.8 : 1.0;
          ctx.fill();
          ctx.stroke();

          // Active dipping sonar ping ripple
          if (ev.kind === "helo_dip" && isActiveNow) {
            const ping = (renderer.animPhase * 1.2) % 1;
            ctx.beginPath();
            ctx.arc(pEv.x, pEv.y, rTrackPx * ping, 0, Math.PI * 2);
            ctx.strokeStyle = `rgba(216, 180, 254, ${(0.7 * (1 - ping)).toFixed(3)})`;
            ctx.lineWidth = 1.5;
            ctx.stroke();
          }

          ctx.fillStyle = isActiveNow ? "#f8fafc" : "rgba(148, 163, 184, 0.7)";
          ctx.beginPath();
          ctx.arc(pEv.x, pEv.y, 3.2, 0, Math.PI * 2);
          ctx.fill();

          if (isActiveNow) {
            ctx.font = "600 9px JetBrains Mono, monospace";
            ctx.fillStyle = "#e2e8f0";
            ctx.textAlign = "right";
            ctx.textBaseline = "middle";
            ctx.fillText(ev.asset_id, pEv.x - 8, pEv.y);
          }
        }
      }
    }

    // 4. Animated responding mobile asset (USV, Crewed/SSK, Helo, MPA)
    if (hasCue && tS >= tr.t_cue_s && tr.mode !== "rocket_sensor") {
      let tx = tr.launch_x_km;
      let ty = visualLaunchY;
      let activeBubble = false;
      let statusLabel = "";

      if (tS < tr.t_arrive_s) {
        const frac = clamp((tS - tr.t_cue_s) / Math.max(1e-3, tr.t_arrive_s - tr.t_cue_s), 0, 1);
        tx = tr.launch_x_km + frac * (tr.handoff_x_km - tr.launch_x_km);
        ty = visualLaunchY + frac * (tr.handoff_y_km - visualLaunchY);
        statusLabel = `TRANSITING (${tr.v_sprint_knots.toFixed(0)} kt)`;
      } else if (tr.handoff_pass) {
        const subY = tl.y_entry_km + tl.v_km_s * tS;
        tx = tl.x_track_km;
        ty = Math.min(tr.y_prosecute_end_km, subY);
        activeBubble = tr.mode === "mobile_pacer";
        statusLabel =
          tr.mode === "mobile_pacer"
            ? `PACING (${result.v_sub_knots.toFixed(1)} kt)`
            : tr.mode === "helo_dipping"
            ? "DIPPING TRACK"
            : "SEEDING BUOYS";
      } else {
        // Failed intercept (too slow or arrived after t_exp)
        tx = tr.handoff_x_km;
        ty = tr.handoff_y_km;
        statusLabel = tr.feasible ? "LATE ARRIVAL" : "OUTRUN (INFEASIBLE)";
      }

      const pTrk = renderer.worldToScreen(tx, ty);

      // Moving sonar tracking bubble for mobile pacers (USV, Crewed/SSK)
      if (activeBubble) {
        ctx.beginPath();
        ctx.arc(pTrk.x, pTrk.y, rTrackPx, 0, Math.PI * 2);
        ctx.fillStyle = "rgba(16, 185, 129, 0.14)";
        ctx.fill();
        ctx.strokeStyle = "rgba(52, 211, 153, 0.88)";
        ctx.lineWidth = 1.8;
        ctx.stroke();
      }

      _drawTrackerMarker(ctx, pTrk.x, pTrk.y, tr.mode, true, tr.handoff_pass && tS >= tr.t_arrive_s);

      // Clean tracker status pill on the left side of the track (avoids submarine pill on the right)
      const isGood = tr.handoff_pass || tS < tr.t_arrive_s;
      renderer._drawPillLabel(
        ctx,
        pTrk.x - 86,
        pTrk.y + (tr.mode === "mobile_pacer" && tS >= tr.t_arrive_s ? 14 : 0),
        `${tr.responder_station_id || "TRACKER"} · ${statusLabel}`,
        isGood ? "rgba(6, 78, 59, 0.92)" : "rgba(136, 19, 55, 0.92)",
        isGood ? "#a7f3d0" : "#ffe4e6",
        isGood ? "#34d399" : "#fb7185"
      );
    }

    ctx.restore();
  }

  /* ---------------- AOU Ring & Handoff Marker [ASM-011, ASM-012] ---------------- */
  function _renderAouAndHandoff(ctx, renderer, result, tr, tS, hasCue) {
    if (!hasCue || tS < 0) return;

    const tl = result.timeline;
    const pDatum = renderer.worldToScreen(tl.x_track_km, tl.y_entry_km);

    const aouLocked = tr.handoff_pass && tS >= tr.t_handoff_s;
    const aouKm = aouLocked
      ? tr.r_aou_at_handoff_km
      : tr.r0_aou_km + tl.v_km_s * tS;
    const aouPx = aouKm * renderer.scale;

    ctx.save();

    // Expanding or frozen AOU circle centered on initial t=0 cue datum
    ctx.beginPath();
    ctx.arc(pDatum.x, pDatum.y, aouPx, 0, Math.PI * 2);

    if (aouLocked) {
      // Frozen reference ring once tracker takes handoff
      ctx.setLineDash([4, 5]);
      ctx.strokeStyle = "rgba(52, 211, 153, 0.42)";
      ctx.lineWidth = 1.2;
      ctx.stroke();
      ctx.setLineDash([]);
    } else {
      const failedNow = !tr.handoff_pass && tS > tl.t_exp_s;
      ctx.fillStyle = failedNow
        ? "rgba(244, 63, 94, 0.08)"
        : "rgba(251, 191, 36, 0.08)";
      ctx.fill();
      ctx.setLineDash([6, 4]);
      ctx.strokeStyle = failedNow
        ? "rgba(251, 113, 133, 0.88)"
        : "rgba(251, 191, 36, 0.85)";
      ctx.lineWidth = 1.7;
      ctx.stroke();
      ctx.setLineDash([]);

      // Inline AOU radius label on the northern rim of the expanding circle
      renderer._drawPillLabel(
        ctx,
        pDatum.x,
        pDatum.y - aouPx - 12,
        failedNow
          ? `AOU UNBOUNDED · r = ${aouKm.toFixed(1)} km`
          : `r_AOU(t) = ${aouKm.toFixed(1)} km`,
        failedNow ? "rgba(136, 19, 55, 0.92)" : "rgba(69, 26, 3, 0.92)",
        failedNow ? "#ffe4e6" : "#fde68a",
        failedNow ? "#fb7185" : "#f59e0b"
      );
    }

    // Handoff point callout marker when PASS & reached (or previewed on track)
    if (tr.handoff_pass && tS >= tr.t_handoff_s) {
      const pH = renderer.worldToScreen(tr.handoff_x_km, tr.handoff_y_km);
      renderer._drawDiamond(ctx, pH.x, pH.y, 5.5, "#10b981", "#052e16");
      ctx.font = "600 9.5px JetBrains Mono, monospace";
      ctx.fillStyle = "#6ee7b7";
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      ctx.fillText(
        `✓ HANDOFF (r_AOU ${tr.r_aou_at_handoff_km.toFixed(1)} km)`,
        pH.x + 10,
        pH.y
      );
    }

    ctx.restore();
  }

  function _drawTrackerMarker(ctx, cx, cy, mode, isResponder, isLocked) {
    ctx.save();
    ctx.translate(cx, cy);
    const fill = isLocked
      ? "#34d399"
      : isResponder
      ? "#818cf8"
      : "#64748b";
    const stroke = "#061221";

    ctx.fillStyle = fill;
    ctx.strokeStyle = stroke;
    ctx.lineWidth = 1.4;

    if (mode === "air_sonobuoy") {
      // Swept-wing MPA chevron
      ctx.beginPath();
      ctx.moveTo(0, -8);
      ctx.lineTo(8, 5);
      ctx.lineTo(0, 2);
      ctx.lineTo(-8, 5);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    } else if (mode === "helo_dipping") {
      // Rotor cross + fuselage dot
      ctx.strokeStyle = fill;
      ctx.lineWidth = 1.8;
      ctx.beginPath();
      ctx.moveTo(-7, -7);
      ctx.lineTo(7, 7);
      ctx.moveTo(7, -7);
      ctx.lineTo(-7, 7);
      ctx.stroke();
      ctx.fillStyle = "#f8fafc";
      ctx.beginPath();
      ctx.arc(0, 0, 3.2, 0, Math.PI * 2);
      ctx.fill();
    } else if (mode === "rocket_sensor") {
      // Rocket dart icon
      ctx.fillStyle = "#fb923c";
      ctx.beginPath();
      ctx.moveTo(0, -9);
      ctx.lineTo(4.5, 4);
      ctx.lineTo(0, 1.5);
      ctx.lineTo(-4.5, 4);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    } else {
      // Surface / USV / SSK hexagonal capability pin
      ctx.beginPath();
      for (let i = 0; i < 6; i++) {
        const ang = (Math.PI / 3) * i - Math.PI / 6;
        const x = Math.cos(ang) * 6.5;
        const y = Math.sin(ang) * 6.5;
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    }

    ctx.restore();
  }

  global.Stage1bOverlayRenderer = { renderStage1bOverlay };
})(window);
