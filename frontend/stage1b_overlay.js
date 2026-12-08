/**
 * Stage 1b / Phase 1c.2 Behind-Picket Tracking Overlay Renderer.
 *
 * Features:
 * - Pre-acquisition sonar search bubbles visible on tracking units prior to acquiring the threat [ASM-031].
 * - Distinct visual transitions: SEARCHING (pre-overlap) -> ACQUIRING (amber countdown on 2D overlap)
 *   -> TRACKING / INTERROGATING (locked emerald/cyan).
 * - Symmetric Loiter Areas of Operation (LOITER AOO-L / LOITER AOO-R) showing pickets covered per station
 *   and two-unit Left/Right pincer response [ASM-032].
 * - Platform-agnostic icons & labels (Fixed Wing, Rotary Wing, Surface, Crewed Surface, Sub-Surface Slow/Fast, Rocket).
 */

(function (global) {
  "use strict";

  const PALETTES = [
    {
      // Slot 0: Emerald / Teal (Primary responder, ROT-A, odd tiers)
      stroke: "rgba(52, 211, 153, 0.92)",
      fill: "rgba(16, 185, 129, 0.14)",
      searchStroke: "rgba(45, 212, 191, 0.46)",
      searchFill: "rgba(45, 212, 191, 0.055)",
      path: "rgba(52, 211, 153, 0.38)",
      icon: "#34d399",
      pillBg: "rgba(6, 78, 59, 0.92)",
      pillFg: "#a7f3d0",
    },
    {
      // Slot 1: Sky / Cyan-Blue (Opposite pincer responder, ROT-B, even tiers)
      stroke: "rgba(56, 189, 248, 0.92)",
      fill: "rgba(14, 165, 233, 0.14)",
      searchStroke: "rgba(56, 189, 248, 0.44)",
      searchFill: "rgba(56, 189, 248, 0.05)",
      path: "rgba(56, 189, 248, 0.36)",
      icon: "#38bdf8",
      pillBg: "rgba(12, 74, 110, 0.92)",
      pillFg: "#bae6fd",
    },
  ];

  const ACQUIRE_PAL = {
    stroke: "rgba(251, 191, 36, 0.95)",
    fill: "rgba(245, 158, 11, 0.16)",
    pillBg: "rgba(69, 26, 3, 0.94)",
    pillFg: "#fde68a",
  };

  const DESAT = {
    stroke: "rgba(148, 163, 184, 0.42)",
    fill: "rgba(148, 163, 184, 0.04)",
    path: "rgba(148, 163, 184, 0.22)",
    icon: "#64748b",
    pillBg: "rgba(15, 23, 42, 0.82)",
    pillFg: "#94a3b8",
  };

  function sampleVehicle(vehicle, tS) {
    const wps = vehicle.waypoints || [];
    if (wps.length === 0) return null;
    if (tS <= wps[0].t_s) {
      return { ...wps[0], trail: [wps[0]] };
    }
    const trail = [wps[0]];
    for (let i = 0; i < wps.length - 1; i++) {
      const w0 = wps[i];
      const w1 = wps[i + 1];
      if (tS < w1.t_s) {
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

  function renderStage1bOverlay(ctx, renderer) {
    const result = renderer.result;
    const subState = renderer.subState;
    if (!result || !result.tracking) return;

    const tr = result.tracking;
    const tl = result.timeline;
    const tS = subState ? subState.t_s : tl.t_start_s;
    const hasCue = !result.has_coverage_gap && result.delta_x_min_km > 0;

    // 1. Loiter Areas of Operation (LOITER AOO-L / LOITER AOO-R)
    _renderFieldNodes(ctx, renderer, tr);

    // 1b. Underwater acoustic comms relay links between Sub-Surface (Slow) tiers [ASM-030]
    _renderCommsLinks(ctx, renderer, tr.comms_links, tS, hasCue);

    // 2. Dropped/splashed static sensors (Sonobuoys & Rocket sensors — show search bubble before contact!)
    _renderSensorDrops(ctx, renderer, tr, tS, hasCue);

    // 3. Post-Exit Expanding / Locked AOU Ring & Handoff / Interrogation markers
    _renderAouAndHandoff(ctx, renderer, result, tr, tS, hasCue);

    // 4. All animated behind-picket vehicles with pre-acquisition search bubbles & lead paths
    _renderAnimatedVehicles(ctx, renderer, result, tr, tS, hasCue);
  }

  function _renderCommsLinks(ctx, renderer, links, tS, hasCue) {
    if (!hasCue || !links || links.length === 0) return;
    ctx.save();
    for (const lnk of links) {
      if (tS < lnk.t_start_s) continue;
      const active = tS <= lnk.t_end_s;
      const p1 = renderer.worldToScreen(lnk.from_x_km, lnk.from_y_km);
      const p2 = renderer.worldToScreen(lnk.to_x_km, lnk.to_y_km);
      ctx.setLineDash([5, 4]);
      ctx.strokeStyle = active
        ? "rgba(56, 189, 248, 0.85)"
        : "rgba(56, 189, 248, 0.28)";
      ctx.lineWidth = active ? 2.0 : 1.1;
      ctx.beginPath();
      ctx.moveTo(p1.x, p1.y);
      ctx.lineTo(p2.x, p2.y);
      ctx.stroke();
      ctx.setLineDash([]);

      if (active) {
        const pulse = (renderer.animPhase * 1.4) % 1;
        const mx = p1.x + (p2.x - p1.x) * pulse;
        const my = p1.y + (p2.y - p1.y) * pulse;
        ctx.fillStyle = "#7dd3fc";
        ctx.beginPath();
        ctx.arc(mx, my, 3.2, 0, Math.PI * 2);
        ctx.fill();
      }
    }
    ctx.restore();
  }

  function _renderFieldNodes(ctx, renderer, tr) {
    if (!tr.field_nodes || tr.field_nodes.length === 0) return;
    ctx.save();

    for (const node of tr.field_nodes) {
      const p = renderer.worldToScreen(node.x_km, node.y_km);
      const rAooPx = Math.max(14, (node.r_bubble_km || 3.5) * renderer.scale);

      // Dashed Loiter Area of Operation (AOO) box/circle showing patrol coverage [ASM-032]
      ctx.save();
      ctx.setLineDash([4, 4]);
      ctx.strokeStyle = node.is_responder
        ? "rgba(45, 212, 191, 0.42)"
        : "rgba(148, 163, 184, 0.28)";
      ctx.fillStyle = node.is_responder
        ? "rgba(45, 212, 191, 0.035)"
        : "rgba(148, 163, 184, 0.02)";
      ctx.lineWidth = 1.1;
      ctx.beginPath();
      ctx.roundRect(p.x - rAooPx, p.y - rAooPx * 0.62, rAooPx * 2, rAooPx * 1.24, 8);
      ctx.fill();
      ctx.stroke();
      ctx.restore();

      ctx.font = "600 8.5px JetBrains Mono, monospace";
      ctx.fillStyle = node.is_responder
        ? "rgba(153, 246, 228, 0.72)"
        : "rgba(148, 163, 184, 0.55)";
      ctx.textAlign = "center";
      ctx.textBaseline = "top";
      ctx.fillText(node.label || node.id, p.x, p.y + rAooPx * 0.62 + 4);

      renderer.registerHitTarget({
        type: "tracker",
        archetypeId: tr.archetype_id,
        id: node.id,
        label: node.label || "Tracking Loiter Area (AOO)",
        sublabel: `Station spacing ${tr.station_spacing_km.toFixed(1)} km · ${tr.pickets_per_station.toFixed(1)} pickets/stn`,
        x: p.x,
        y: p.y,
        r: 18,
        priority: 1,
      });
    }
    ctx.restore();
  }

  function _renderSensorDrops(ctx, renderer, tr, tS, hasCue) {
    if (!hasCue || !tr.sensor_drops || tr.sensor_drops.length === 0) return;
    const subX = renderer.subState ? renderer.subState.x_km : 0;
    const subY = renderer.subState ? renderer.subState.y_km : 0;
    const pSub = renderer.worldToScreen(subX, subY);

    ctx.save();
    for (const drop of tr.sensor_drops) {
      if (tS < drop.t_deploy_s) continue;
      const p = renderer.worldToScreen(drop.x_km, drop.y_km);
      const rPx = drop.r_bubble_km * renderer.scale;

      const isPreContact = tS < drop.t_contact_s;
      const isAcquiring = tS >= drop.t_contact_s && tS < drop.t_acquire_end_s;
      const isLocked = tS >= drop.t_acquire_end_s && tS <= drop.t_release_s;
      const isActive = isPreContact || isAcquiring || isLocked;

      ctx.beginPath();
      ctx.arc(p.x, p.y, rPx, 0, Math.PI * 2);
      if (isAcquiring) {
        ctx.fillStyle = ACQUIRE_PAL.fill;
        ctx.strokeStyle = ACQUIRE_PAL.stroke;
        ctx.lineWidth = 2.0;
      } else if (isLocked) {
        const isRocket = drop.kind === "rocket_splash";
        ctx.fillStyle = isRocket ? "rgba(251, 146, 60, 0.16)" : "rgba(16, 185, 129, 0.15)";
        ctx.strokeStyle = isRocket ? "rgba(251, 146, 60, 0.92)" : "rgba(52, 211, 153, 0.90)";
        ctx.lineWidth = 1.8;
      } else if (isPreContact) {
        // Deployed ahead of submarine: shows active search bubble prior to contact! [ASM-031]
        ctx.fillStyle = "rgba(45, 212, 191, 0.065)";
        ctx.setLineDash([5, 4]);
        ctx.strokeStyle = "rgba(45, 212, 191, 0.62)";
        ctx.lineWidth = 1.3;
      } else {
        ctx.fillStyle = DESAT.fill;
        ctx.strokeStyle = DESAT.stroke;
        ctx.lineWidth = 0.9;
      }
      ctx.fill();
      ctx.stroke();
      ctx.setLineDash([]);

      if (isAcquiring || isLocked) {
        ctx.save();
        ctx.setLineDash([3, 4]);
        ctx.strokeStyle = isAcquiring ? ACQUIRE_PAL.stroke : "rgba(52, 211, 153, 0.85)";
        ctx.lineWidth = 1.3;
        ctx.beginPath();
        ctx.moveTo(p.x, p.y);
        ctx.lineTo(pSub.x, pSub.y);
        ctx.stroke();
        ctx.restore();
      }

      ctx.fillStyle = isActive ? "#f8fafc" : "#64748b";
      ctx.beginPath();
      ctx.arc(p.x, p.y, isActive ? 3.5 : 2.5, 0, Math.PI * 2);
      ctx.fill();

      if (isActive) {
        const remAcq = Math.max(0, (drop.t_acquire_end_s - tS) / 60).toFixed(1);
        const stateTag = isPreContact
          ? `${drop.asset_id} · SEARCH`
          : isAcquiring
          ? `${drop.asset_id} · ACQUIRING (${remAcq}m)`
          : `${drop.asset_id} · TRACKING`;
        renderer.drawPillOffset(
          ctx,
          p.x,
          p.y,
          "left",
          16,
          stateTag,
          isAcquiring ? ACQUIRE_PAL.pillBg : "rgba(15, 23, 42, 0.9)",
          isAcquiring ? ACQUIRE_PAL.pillFg : drop.kind === "rocket_splash" ? "#fdba74" : "#a7f3d0",
          isAcquiring ? ACQUIRE_PAL.stroke : drop.kind === "rocket_splash" ? "#fb923c" : "#34d399",
          true
        );
      }

      renderer.registerHitTarget({
        type: "tracker",
        archetypeId: tr.archetype_id,
        id: drop.asset_id,
        label: `${drop.asset_id} (${tr.archetype_name})`,
        sublabel: `R_track = ${drop.r_bubble_km.toFixed(1)} km`,
        x: p.x,
        y: p.y,
        r: 14,
        priority: 3,
      });
    }
    ctx.restore();
  }

  function _renderAnimatedVehicles(ctx, renderer, result, tr, tS, hasCue) {
    if (!tr.vehicles || tr.vehicles.length === 0) return;

    const tl = result.timeline;
    const subX = renderer.subState ? renderer.subState.x_km : tl.x_track_km;
    const subY = renderer.subState ? renderer.subState.y_km : tl.y_entry_km + tl.v_km_s * tS;
    const pSub = renderer.worldToScreen(subX, subY);

    ctx.save();
    let showedRespacePill = false;

    for (const veh of tr.vehicles) {
      const sample = sampleVehicle(veh, tS);
      if (!sample) continue;

      const isDisengaged = sample.state === "DISENGAGED";
      const isStandby = sample.state === "STANDBY" || sample.state === "READY";
      const isSearching = sample.state === "SEARCHING";
      const isAcquiring = sample.state === "ACQUIRING";
      const isRecovering = sample.state === "RECOVERING";
      const isCommSurface = sample.state === "COMM_SURFACE";
      const isDipping = sample.state === "DIPPING";
      const isEngaged = sample.state === "ENGAGED" || isDipping;
      const isTransiting = sample.state === "TRANSITING";

      // Rockets only draw while flying
      if (veh.kind === "rocket" && isStandby) continue;

      // Sub-Surface (Slow) peer units showing search bubbles & executing even re-spacing [ASM-021, ASM-031]
      if (veh.kind === "uuv_peer") {
        const pPeer = renderer.worldToScreen(sample.x_km, sample.y_km);
        const rPx = veh.r_bubble_km * renderer.scale;
        if (sample.trail.length >= 2) {
          const moved = Math.abs(sample.x_km - sample.trail[0].x_km) > 0.1;
          if (moved) {
            ctx.save();
            ctx.setLineDash([3, 3]);
            ctx.strokeStyle = isRecovering
              ? "rgba(56, 189, 248, 0.58)"
              : "rgba(94, 234, 212, 0.25)";
            ctx.lineWidth = 1.8;
            ctx.beginPath();
            for (let i = 0; i < sample.trail.length; i++) {
              const pt = renderer.worldToScreen(sample.trail[i].x_km, sample.trail[i].y_km);
              if (i === 0) ctx.moveTo(pt.x, pt.y);
              else ctx.lineTo(pt.x, pt.y);
            }
            ctx.stroke();
            ctx.restore();
          }
        }
        if (rPx >= 4) {
          ctx.beginPath();
          ctx.arc(pPeer.x, pPeer.y, rPx, 0, Math.PI * 2);
          ctx.fillStyle = isRecovering ? "rgba(56, 189, 248, 0.06)" : "rgba(45, 212, 191, 0.032)";
          ctx.fill();
          ctx.setLineDash([4, 4]);
          ctx.strokeStyle = isRecovering ? "rgba(56, 189, 248, 0.48)" : "rgba(45, 212, 191, 0.22)";
          ctx.lineWidth = isRecovering ? 1.1 : 0.9;
          ctx.stroke();
          ctx.setLineDash([]);
        }
        ctx.fillStyle = isRecovering ? "#38bdf8" : "rgba(94, 234, 212, 0.58)";
        ctx.beginPath();
        ctx.arc(pPeer.x, pPeer.y, isRecovering ? 3.6 : 2.9, 0, Math.PI * 2);
        ctx.fill();

        if (isRecovering && !showedRespacePill && veh.id.endsWith("R1")) {
          showedRespacePill = true;
          renderer.drawPillOffset(
            ctx,
            pPeer.x,
            pPeer.y,
            "right",
            14,
            "RE-SPACING",
            "rgba(12, 74, 110, 0.88)",
            "#bae6fd",
            "#38bdf8",
            true
          );
        }

        renderer.registerHitTarget({
          type: "tracker",
          archetypeId: tr.archetype_id,
          id: veh.id,
          label: `Sub-Surface Peer ${veh.label}`,
          sublabel: `Sonar Bubble ${veh.r_bubble_km.toFixed(1)} km · Even Re-Spacing [ASM-021]`,
          x: pPeer.x,
          y: pPeer.y,
          r: 12,
          priority: 1,
        });
        continue;
      }

      const basePal = PALETTES[veh.color_slot % PALETTES.length];
      const pal = isDisengaged ? DESAT : basePal;

      // 1. Accumulated transparent travel path over time
      if (sample.trail.length >= 2) {
        ctx.save();
        ctx.lineCap = "round";
        ctx.lineJoin = "round";
        ctx.lineWidth = isDisengaged ? 2.2 : 3.2;
        ctx.strokeStyle =
          veh.kind === "rocket"
            ? isDisengaged
              ? "rgba(148, 163, 184, 0.22)"
              : "rgba(251, 146, 60, 0.55)"
            : isDisengaged
            ? DESAT.path
            : basePal.path;
        ctx.beginPath();
        for (let i = 0; i < sample.trail.length; i++) {
          const pt = renderer.worldToScreen(sample.trail[i].x_km, sample.trail[i].y_km);
          if (i === 0) ctx.moveTo(pt.x, pt.y);
          else ctx.lineTo(pt.x, pt.y);
        }
        ctx.stroke();
        ctx.restore();

        const pOrigin = renderer.worldToScreen(sample.trail[0].x_km, sample.trail[0].y_km);
        ctx.strokeStyle = "rgba(148, 163, 184, 0.35)";
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.arc(pOrigin.x, pOrigin.y, 3.2, 0, Math.PI * 2);
        ctx.stroke();
      }

      if (veh.kind === "rocket" && isDisengaged) continue;

      const pVeh = renderer.worldToScreen(sample.x_km, sample.y_km);

      // 2. Sonar Search / Acquisition / Tracking Bubble [ASM-031]
      //    - Visible PRIOR to acquiring (SEARCHING / TRANSITING) so user sees active sonar range!
      //    - Rotary Wing on standby/flight shows subtle dotted planned sonar range ring until dipped!
      if (veh.r_bubble_km > 0 && !isDisengaged) {
        const rPx = veh.r_bubble_km * renderer.scale;
        if (sample.bubble_active) {
          ctx.save();
          ctx.beginPath();
          ctx.arc(pVeh.x, pVeh.y, rPx, 0, Math.PI * 2);

          if (isAcquiring) {
            ctx.fillStyle = ACQUIRE_PAL.fill;
            ctx.fill();
            ctx.strokeStyle = ACQUIRE_PAL.stroke;
            ctx.lineWidth = 2.1;
            ctx.stroke();

            // Pulsing amber acquisition ring
            const pulse = (renderer.animPhase * 1.4) % 1;
            ctx.beginPath();
            ctx.arc(pVeh.x, pVeh.y, rPx * (0.35 + 0.65 * pulse), 0, Math.PI * 2);
            ctx.strokeStyle = `rgba(251, 191, 36, ${(0.75 * (1 - pulse)).toFixed(3)})`;
            ctx.lineWidth = 1.5;
            ctx.stroke();
          } else if (isEngaged) {
            ctx.fillStyle = pal.fill;
            ctx.fill();
            ctx.strokeStyle = pal.stroke;
            ctx.lineWidth = isDipping ? 2.2 : 1.8;
            ctx.stroke();

            if (isDipping) {
              const ping = (renderer.animPhase * 1.15 + veh.color_slot * 0.4) % 1;
              ctx.beginPath();
              ctx.arc(pVeh.x, pVeh.y, rPx * ping, 0, Math.PI * 2);
              ctx.strokeStyle =
                veh.color_slot === 0
                  ? `rgba(52, 211, 153, ${(0.72 * (1 - ping)).toFixed(3)})`
                  : `rgba(56, 189, 248, ${(0.72 * (1 - ping)).toFixed(3)})`;
              ctx.lineWidth = 1.6;
              ctx.stroke();
            }
          } else {
            // Pre-acquisition active sonar search bubble (SEARCHING or TRANSITING)!
            ctx.fillStyle = basePal.searchFill;
            ctx.fill();
            ctx.setLineDash([5, 4]);
            ctx.strokeStyle = basePal.searchStroke;
            ctx.lineWidth = 1.3;
            ctx.stroke();
          }
          ctx.restore();

          // Acoustic contact line to submarine during ACQUIRING and ENGAGED
          if ((isAcquiring || isEngaged) && hasCue && tr.feasible) {
            ctx.save();
            ctx.setLineDash([3, 4]);
            ctx.strokeStyle = isAcquiring ? ACQUIRE_PAL.stroke : pal.stroke;
            ctx.lineWidth = 1.4;
            ctx.beginPath();
            ctx.moveTo(pVeh.x, pVeh.y);
            ctx.lineTo(pSub.x, pSub.y);
            ctx.stroke();
            ctx.restore();
          }
        } else if (veh.kind === "helo" && isStandby && veh.id === "ROT-A") {
          // Subtle planned dipping sonar footprint preview while rotary-wing waits on loiter station
          ctx.save();
          ctx.setLineDash([2, 5]);
          ctx.strokeStyle = "rgba(45, 212, 191, 0.24)";
          ctx.lineWidth = 1.0;
          ctx.beginPath();
          ctx.arc(pVeh.x, pVeh.y, rPx, 0, Math.PI * 2);
          ctx.stroke();
          ctx.restore();
        }
      }

      // 3. Sub-Surface (Slow) Pop-up Comm-Surface RF/satcom uplink ripple
      if (isCommSurface && hasCue) {
        const pulse = (renderer.animPhase * 1.3 + veh.color_slot * 0.35) % 1;
        ctx.beginPath();
        ctx.arc(pVeh.x, pVeh.y, 7 + pulse * 13, 0, Math.PI * 2);
        ctx.strokeStyle = `rgba(125, 211, 252, ${(0.85 * (1 - pulse)).toFixed(3)})`;
        ctx.lineWidth = 1.6;
        ctx.stroke();
      }

      // 4. Vehicle icon
      const isHighlighted = isEngaged || isAcquiring || isCommSurface;
      const iconFill = isCommSurface
        ? "#7dd3fc"
        : isAcquiring
        ? "#fbbf24"
        : isDisengaged
        ? DESAT.icon
        : isStandby
        ? "#94a3b8"
        : veh.kind === "rocket"
        ? "#fb923c"
        : basePal.icon;

      if (renderer.selectedEntity === "tracker" && !isDisengaged) {
        ctx.beginPath();
        ctx.arc(pVeh.x, pVeh.y, 13, 0, Math.PI * 2);
        ctx.strokeStyle = "rgba(56, 189, 248, 0.7)";
        ctx.lineWidth = 1.4;
        ctx.stroke();
      }

      _drawVehicleIcon(ctx, pVeh.x, pVeh.y, veh.kind, iconFill, isHighlighted);

      // 5. Offset Nameplate
      let tagText = null;
      let pillBg = isAcquiring ? ACQUIRE_PAL.pillBg : pal.pillBg;
      let pillFg = isAcquiring ? ACQUIRE_PAL.pillFg : pal.pillFg;
      let pillBorder = isAcquiring ? ACQUIRE_PAL.stroke : pal.stroke;
      let side = sample.x_km >= 0 ? "right" : "left";

      const remAcqMin = Math.max(0, (tr.t_handoff_s - tS) / 60).toFixed(1);
      const inInterrogation = isEngaged && tS >= tr.t_handoff_s && tS < tr.t_engage_auth_s;
      const remIntMin = Math.max(0, (tr.t_engage_auth_s - tS) / 60).toFixed(1);

      if (veh.kind === "helo") {
        side = veh.color_slot === 0 ? "left" : "right";
        if (isAcquiring) {
          tagText = `${veh.label} · ACQUIRING (${remAcqMin}m)`;
        } else if (isDipping) {
          tagText = inInterrogation
            ? `${veh.label} · INTERROGATING (${remIntMin}m)`
            : `${veh.label} · DIPPING TRACK`;
        } else if (isSearching) {
          tagText = `${veh.label} · SEARCH DIP`;
        } else if (isTransiting) {
          tagText = `${veh.label} · LEADING (${tr.v_sprint_knots.toFixed(0)} kt)`;
          pillBg = "rgba(15, 23, 42, 0.88)";
          pillFg = "#cbd5e1";
        } else if (isStandby) {
          tagText = `${veh.label} · LOITER`;
          pillBg = DESAT.pillBg;
          pillFg = DESAT.pillFg;
          pillBorder = DESAT.stroke;
        }
      } else if (veh.kind === "uuv") {
        side = "left";
        if (isAcquiring) {
          tagText = `${veh.label} · ACQUIRING (${remAcqMin}m)`;
        } else if (isEngaged) {
          tagText = inInterrogation
            ? `${veh.label} · INTERROGATING (${remIntMin}m)`
            : `${veh.label} · RELAY TRACK`;
        } else if (isCommSurface) {
          tagText = `${veh.label} · ▲ SURF/COMMS`;
          pillBg = "rgba(12, 74, 110, 0.92)";
          pillFg = "#bae6fd";
          pillBorder = "#38bdf8";
        } else if (isTransiting) {
          tagText = `${veh.label} · LEADING`;
          pillBg = "rgba(15, 23, 42, 0.88)";
          pillFg = "#99f6e4";
        }
      } else {
        if (isAcquiring) {
          tagText = `${veh.label} · ACQUIRING (${remAcqMin}m)`;
        } else if (isEngaged) {
          tagText = inInterrogation
            ? `${veh.label} · INTERROGATING (${remIntMin}m)`
            : `${veh.label} · TRACKING`;
        } else if (isTransiting) {
          tagText = `${veh.label} · LEADING (${tr.v_sprint_knots.toFixed(0)} kt)`;
        } else if (isSearching || isStandby) {
          tagText = `${veh.label} · LOITER SEARCH`;
          pillBg = "rgba(15, 23, 42, 0.86)";
          pillFg = "#99f6e4";
          pillBorder = basePal.searchStroke;
        } else {
          tagText = `${veh.label} · ${tr.handoff_pass ? "RETURNING" : "FAILED"}`;
        }
      }

      if (tagText) {
        renderer.drawPillOffset(
          ctx,
          pVeh.x,
          pVeh.y,
          side,
          20,
          tagText,
          pillBg,
          pillFg,
          pillBorder,
          true
        );
      }

      renderer.registerHitTarget({
        type: "tracker",
        archetypeId: tr.archetype_id,
        id: veh.id,
        label: `${veh.label} · ${tr.archetype_name}`,
        sublabel: `State: ${sample.state} · Sonar R=${tr.r_track_eff_km.toFixed(1)} km`,
        x: pVeh.x,
        y: pVeh.y,
        r: 18,
        priority: 4,
      });
    }

    ctx.restore();
  }

  function _renderAouAndHandoff(ctx, renderer, result, tr, tS, hasCue) {
    if (!hasCue || tS < 0) return;

    const tl = result.timeline;
    const subState = renderer.subState;
    const aouContacted = tr.handoff_pass && tS >= tr.t_contact_s;
    const aouLocked = tr.handoff_pass && tS >= tr.t_handoff_s;
    const inBarrier = tS <= tl.t_exp_s;

    let aouKm = tr.r0_aou_km;
    let centerX = subState ? subState.x_km : tl.x_track_km;
    let centerY = subState ? subState.y_km : tl.y_entry_km;

    if (aouContacted) {
      aouKm = tr.r_aou_at_contact_km;
      centerX = tr.contact_x_km;
      centerY = tr.contact_y_km;
    } else if (!inBarrier) {
      aouKm = tr.r0_aou_km + tl.v_km_s * (tS - tl.t_exp_s);
      centerX = tl.x_track_km;
      centerY = tl.y_exit_km;
    }

    const pCenter = renderer.worldToScreen(centerX, centerY);
    const aouPx = aouKm * renderer.scale;

    ctx.save();
    ctx.beginPath();
    ctx.arc(pCenter.x, pCenter.y, aouPx, 0, Math.PI * 2);

    if (aouLocked) {
      ctx.setLineDash([4, 5]);
      ctx.strokeStyle = "rgba(52, 211, 153, 0.34)";
      ctx.lineWidth = 1.1;
      ctx.stroke();
      ctx.setLineDash([]);
    } else if (aouContacted) {
      ctx.setLineDash([4, 4]);
      ctx.strokeStyle = "rgba(251, 191, 36, 0.72)";
      ctx.lineWidth = 1.4;
      ctx.stroke();
      ctx.setLineDash([]);
    } else {
      const failedNow = !tr.handoff_pass && tS > tr.t_max_handoff_s;
      ctx.fillStyle = failedNow
        ? "rgba(244, 63, 94, 0.08)"
        : inBarrier
        ? "rgba(56, 189, 248, 0.06)"
        : "rgba(251, 191, 36, 0.09)";
      ctx.fill();
      ctx.setLineDash([6, 4]);
      ctx.strokeStyle = failedNow
        ? "rgba(251, 113, 133, 0.88)"
        : inBarrier
        ? "rgba(56, 189, 248, 0.55)"
        : "rgba(251, 191, 36, 0.88)";
      ctx.lineWidth = inBarrier ? 1.2 : 1.7;
      ctx.stroke();
      ctx.setLineDash([]);

      const pillTxt = failedNow
        ? `AOU > R_track · r = ${aouKm.toFixed(1)} km`
        : inBarrier
        ? `AOU r₀ = ${aouKm.toFixed(1)} km (bounded)`
        : `POST-EXIT r_AOU = ${aouKm.toFixed(1)} km`;
      renderer.drawPillCentered(
        ctx,
        pCenter.x,
        pCenter.y - aouPx - 12,
        pillTxt,
        failedNow ? "rgba(136, 19, 55, 0.92)" : inBarrier ? "rgba(12, 74, 110, 0.88)" : "rgba(69, 26, 3, 0.92)",
        failedNow ? "#ffe4e6" : inBarrier ? "#bae6fd" : "#fde68a",
        failedNow ? "#fb7185" : inBarrier ? "#38bdf8" : "#f59e0b"
      );
    }

    // Handoff lock diamond marker
    if (tr.handoff_pass && tS >= tr.t_handoff_s) {
      const pH = renderer.worldToScreen(tr.handoff_x_km, tr.handoff_y_km);
      renderer._drawDiamond(ctx, pH.x, pH.y, 5, "#10b981", "#052e16");
      renderer.drawPillOffset(
        ctx,
        pH.x,
        pH.y,
        "right",
        14,
        `✓ LOCKED (+${Math.round(tr.t_handoff_s / 60)}m)`,
        "rgba(6, 78, 59, 0.88)",
        "#6ee7b7",
        "rgba(16, 185, 129, 0.65)",
        false
      );
    }

    ctx.restore();
  }

  function _drawVehicleIcon(ctx, cx, cy, kind, fill, highlighted) {
    ctx.save();
    ctx.translate(cx, cy);
    if (highlighted) {
      ctx.shadowColor = fill;
      ctx.shadowBlur = 11;
    }

    ctx.fillStyle = fill;
    ctx.strokeStyle = "#061221";
    ctx.lineWidth = 1.4;

    if (kind === "mpa") {
      ctx.beginPath();
      ctx.moveTo(0, -8);
      ctx.lineTo(8, 5);
      ctx.lineTo(0, 2);
      ctx.lineTo(-8, 5);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    } else if (kind === "helo") {
      ctx.strokeStyle = fill;
      ctx.lineWidth = highlighted ? 2.4 : 1.7;
      ctx.beginPath();
      ctx.moveTo(-7.5, -7.5);
      ctx.lineTo(7.5, 7.5);
      ctx.moveTo(7.5, -7.5);
      ctx.lineTo(-7.5, 7.5);
      ctx.stroke();
      ctx.fillStyle = highlighted ? "#ffffff" : "#cbd5e1";
      ctx.beginPath();
      ctx.arc(0, 0, highlighted ? 4 : 3, 0, Math.PI * 2);
      ctx.fill();
    } else if (kind === "rocket") {
      ctx.beginPath();
      ctx.moveTo(0, -9);
      ctx.lineTo(4.5, 4);
      ctx.lineTo(0, 1.5);
      ctx.lineTo(-4.5, 4);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    } else if (kind === "uuv" || kind === "sub_surface_fast") {
      ctx.beginPath();
      ctx.arc(0, 0, highlighted ? 5.8 : 4.5, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    } else {
      // Surface / Crewed Surface hexagonal capability marker
      ctx.beginPath();
      for (let i = 0; i < 6; i++) {
        const ang = (Math.PI / 3) * i - Math.PI / 6;
        const x = Math.cos(ang) * (highlighted ? 7 : 6);
        const y = Math.sin(ang) * (highlighted ? 7 : 6);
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
