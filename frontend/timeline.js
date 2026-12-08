/**
 * Interactive Simulation Timeline Scrubber & Exposure / Interrogation Window Bar (Phase 1c.2).
 *
 * Manages Play/Pause, 1x / 10x / 60x / 300x playback speeds, manual scrubbing,
 * Exposure Window [0, t_exp], Post-Exit Re-Acq Window, C2 Interrogation Buffer [t_handoff, t_engage_auth],
 * and live AOU / state readouts.
 */

(function (global) {
  "use strict";

  function formatSignedHMS(seconds) {
    const sign = seconds < 0 ? "−" : "+";
    const abs = Math.abs(Math.round(seconds));
    const h = Math.floor(abs / 3600);
    const m = Math.floor((abs % 3600) / 60);
    const s = abs % 60;
    const pad = (n) => String(n).padStart(2, "0");
    return `${sign}${pad(h)}:${pad(m)}:${pad(s)}`;
  }

  function formatDurationCompact(seconds) {
    const abs = Math.max(0, Math.round(seconds));
    const h = Math.floor(abs / 3600);
    const m = Math.floor((abs % 3600) / 60);
    const s = abs % 60;
    if (h > 0) {
      return `${h}h ${String(m).padStart(2, "0")}m ${String(s).padStart(2, "0")}s`;
    }
    return `${m}m ${String(s).padStart(2, "0")}s`;
  }

  class TimelineController {
    constructor(dom, callbacks = {}) {
      this.dom = dom;
      this.onTimeUpdate = callbacks.onTimeUpdate || (() => {});

      this.result = null;
      this.currentTimeS = 0;
      this.isPlaying = false;
      this.speedMultiplier = 60; // Default 60x (1 sim-min/s)
      this.lastFrameTs = null;
      this.animPhase = 0;
      this.rafId = null;

      this._bindControls();
      this._startAnimationLoop();
    }

    setResult(result, preserveRelativePosition = true) {
      const prevResult = this.result;
      this.result = result;
      const tl = result.timeline;

      if (!prevResult || !preserveRelativePosition) {
        const preWindow = Math.max(0, -tl.t_start_s);
        this.currentTimeS = preWindow > 0 ? Math.max(tl.t_start_s, -preWindow * 0.35) : tl.t_start_s;
      } else {
        this.currentTimeS = Math.max(tl.t_start_s, Math.min(tl.t_end_s, this.currentTimeS));
      }

      this._syncScrubberBounds();
      this._renderExposureWindowBar();
      this._emitState();
    }

    togglePlay() {
      if (!this.result) return;
      const tl = this.result.timeline;
      if (!this.isPlaying && this.currentTimeS >= tl.t_end_s - 0.5) {
        this.currentTimeS = tl.t_start_s;
      }
      this.isPlaying = !this.isPlaying;
      this.lastFrameTs = null;
      this._updatePlayButton();
    }

    setPlaying(playing) {
      this.isPlaying = Boolean(playing);
      this.lastFrameTs = null;
      this._updatePlayButton();
    }

    setSpeed(mult) {
      this.speedMultiplier = mult;
      for (const btn of this.dom.speedButtons) {
        btn.classList.toggle("active", Number(btn.dataset.speed) === mult);
      }
    }

    jumpToStart() {
      if (!this.result) return;
      this.currentTimeS = this.result.timeline.t_start_s;
      this._emitState();
    }

    jumpToEntry() {
      if (!this.result) return;
      const tl = this.result.timeline;
      this.currentTimeS = Math.max(tl.t_start_s, Math.min(tl.t_end_s, 0.0));
      this._emitState();
    }

    _sampleSubTrajectory(tS) {
      const traj = this.result && this.result.sub_trajectory;
      const tl = this.result.timeline;
      if (!traj || traj.length === 0) {
        return {
          x_km: tl.x_track_km,
          y_km: tl.y_entry_km + tl.v_km_s * tS,
          speed_knots: this.result.v_sub_knots,
          evading: false,
          heading_deg: 0,
        };
      }
      if (tS <= traj[0].t_s) return traj[0];
      for (let i = 0; i < traj.length - 1; i++) {
        const p0 = traj[i];
        const p1 = traj[i + 1];
        if (tS <= p1.t_s) {
          const span = Math.max(1e-6, p1.t_s - p0.t_s);
          const frac = Math.max(0, Math.min(1, (tS - p0.t_s) / span));
          return {
            x_km: p0.x_km + frac * (p1.x_km - p0.x_km),
            y_km: p0.y_km + frac * (p1.y_km - p0.y_km),
            speed_knots: p0.speed_knots,
            evading: p0.evading,
            heading_deg: tS > tl.t_exp_s ? tl.sub_exit_heading_deg : 0,
          };
        }
      }
      return traj[traj.length - 1];
    }

    computeSubmarineState(t_s = this.currentTimeS) {
      if (!this.result) return null;
      const tl = this.result.timeline;
      const tr = this.result.tracking || null;
      const clampedT = Math.max(tl.t_start_s, Math.min(tl.t_end_s, t_s));
      const sample = this._sampleSubTrajectory(clampedT);

      let detected = false;
      let status = "PRE_ENTRY";
      let elapsedDwellS = 0;
      let remainingDwellS = tl.t_exp_s;

      if (this.result.delta_x_min_km <= 0) {
        detected = false;
        status = "BYPASSED";
        elapsedDwellS = 0;
        remainingDwellS = 0;
      } else if (clampedT < 0) {
        detected = false;
        status = "PRE_ENTRY";
        elapsedDwellS = 0;
        remainingDwellS = tl.t_exp_s;
      } else if (clampedT <= tl.t_exp_s) {
        detected = true;
        status = "DETECTED";
        elapsedDwellS = clampedT;
        remainingDwellS = Math.max(0, tl.t_exp_s - clampedT);
      } else {
        detected = false;
        status = "CONTACT_LOST";
        elapsedDwellS = tl.t_exp_s;
        remainingDwellS = 0;
      }

      const hasCue = this.result.delta_x_min_km > 0 && !this.result.has_coverage_gap;
      let aouRadiusKm = 0;
      let aouLocked = false;
      if (tr && hasCue && clampedT >= 0) {
        if (tr.handoff_pass && clampedT >= tr.t_contact_s) {
          aouRadiusKm = tr.r_aou_at_contact_km;
          aouLocked = clampedT >= tr.t_handoff_s;
        } else if (clampedT <= tl.t_exp_s) {
          aouRadiusKm = tr.r0_aou_km;
        } else {
          aouRadiusKm = tr.r0_aou_km + tl.v_km_s * (clampedT - tl.t_exp_s);
        }
      }

      return {
        t_s: clampedT,
        x_km: sample.x_km,
        y_km: sample.y_km,
        speed_knots: sample.speed_knots,
        evading: sample.evading,
        heading_deg: sample.heading_deg,
        detected,
        status,
        elapsed_dwell_s: elapsedDwellS,
        remaining_dwell_s: remainingDwellS,
        aou_radius_km: aouRadiusKm,
        aou_locked: aouLocked,
      };
    }

    _bindControls() {
      this.dom.playBtn.addEventListener("click", () => this.togglePlay());
      this.dom.resetBtn.addEventListener("click", () => {
        this.setPlaying(false);
        this.jumpToStart();
      });
      this.dom.jumpEntryBtn.addEventListener("click", () => {
        this.jumpToEntry();
      });

      for (const btn of this.dom.speedButtons) {
        btn.addEventListener("click", () => {
          this.setSpeed(Number(btn.dataset.speed));
        });
      }

      this.dom.scrubber.addEventListener("input", () => {
        if (!this.result) return;
        this.currentTimeS = Number(this.dom.scrubber.value);
        this._emitState();
      });

      window.addEventListener("keydown", (e) => {
        if (
          e.code === "Space" &&
          document.activeElement &&
          !["INPUT", "TEXTAREA", "BUTTON", "SELECT"].includes(document.activeElement.tagName)
        ) {
          e.preventDefault();
          this.togglePlay();
        }
      });
    }

    _startAnimationLoop() {
      const tick = (nowTs) => {
        if (this.lastFrameTs === null) {
          this.lastFrameTs = nowTs;
        }
        const dtWallS = Math.min(0.1, (nowTs - this.lastFrameTs) / 1000);
        this.lastFrameTs = nowTs;
        this.animPhase += dtWallS;

        if (this.result) {
          const tl = this.result.timeline;
          if (this.isPlaying) {
            this.currentTimeS += dtWallS * this.speedMultiplier;
            if (this.currentTimeS >= tl.t_end_s) {
              this.currentTimeS = tl.t_end_s;
              this.isPlaying = false;
              this._updatePlayButton();
            }
            this._emitState();
          } else {
            const state = this.computeSubmarineState();
            if (state && (state.detected || state.t_s >= 0)) {
              this.onTimeUpdate(state, this.animPhase);
            }
          }
        }

        this.rafId = window.requestAnimationFrame(tick);
      };
      this.rafId = window.requestAnimationFrame(tick);
    }

    _updatePlayButton() {
      this.dom.playBtn.classList.toggle("playing", this.isPlaying);
      this.dom.playIcon.textContent = this.isPlaying ? "❚❚" : "▶";
      this.dom.playLabel.textContent = this.isPlaying ? "Pause" : "Play";
    }

    _syncScrubberBounds() {
      const tl = this.result.timeline;
      this.dom.scrubber.min = String(tl.t_start_s);
      this.dom.scrubber.max = String(tl.t_end_s);
      this.dom.scrubber.step = String(Math.max(1, (tl.t_end_s - tl.t_start_s) / 1000));
      this.dom.scrubber.value = String(this.currentTimeS);
      this.dom.axisTStart.textContent = `Pre-entry (${formatSignedHMS(tl.t_start_s)})`;
      this.dom.axisTEnd.textContent = `End (${formatSignedHMS(tl.t_end_s)})`;
    }

    _renderExposureWindowBar() {
      const tl = this.result.timeline;
      const tr = this.result.tracking || null;
      const eff = this.result.effector || null;
      const totalSpan = Math.max(1e-6, tl.t_end_s - tl.t_start_s);

      if (this.result.delta_x_min_km <= 0) {
        this.dom.exposureWindowFill.style.display = "none";
        if (this.dom.postExitWindowFill) this.dom.postExitWindowFill.style.display = "none";
        if (this.dom.interrogationWindowFill) this.dom.interrogationWindowFill.style.display = "none";
        this.dom.markerEntry.style.display = "none";
        this.dom.markerExit.style.display = "none";
        if (this.dom.markerHandoff) this.dom.markerHandoff.style.display = "none";
        if (this.dom.markerAuth) this.dom.markerAuth.style.display = "none";
        if (this.dom.markerNeutralized) this.dom.markerNeutralized.style.display = "none";
        this.dom.axisSummary.textContent =
          "Coverage Gap: No passive detection cue (t_exp = 0) · Handoff FAIL";
        return;
      }

      const entryPct = ((0 - tl.t_start_s) / totalSpan) * 100;
      const exitPct = ((tl.t_exp_s - tl.t_start_s) / totalSpan) * 100;
      const widthPct = Math.max(0.5, exitPct - entryPct);

      this.dom.exposureWindowFill.style.display = "flex";
      this.dom.exposureWindowFill.style.left = `${entryPct}%`;
      this.dom.exposureWindowFill.style.width = `${widthPct}%`;
      this.dom.exposureWindowLabel.textContent =
        widthPct > 15 ? `Exposure (${formatDurationCompact(tl.t_exp_s)})` : "";

      // Post-Exit Re-Acquisition Window [t_exp, t_max_handoff] [ASM-012, ASM-028]
      if (this.dom.postExitWindowFill && tr && tr.t_max_handoff_s > tl.t_exp_s + 1) {
        const maxPct = Math.min(100, ((tr.t_max_handoff_s - tl.t_start_s) / totalSpan) * 100);
        const postW = Math.max(0, maxPct - exitPct);
        if (postW > 0.4) {
          this.dom.postExitWindowFill.style.display = "flex";
          this.dom.postExitWindowFill.style.left = `${exitPct}%`;
          this.dom.postExitWindowFill.style.width = `${postW}%`;
          if (this.dom.postExitLabel) {
            this.dom.postExitLabel.textContent = postW > 11 ? "Post-Exit Re-Acq" : "";
          }
        } else {
          this.dom.postExitWindowFill.style.display = "none";
        }
      } else if (this.dom.postExitWindowFill) {
        this.dom.postExitWindowFill.style.display = "none";
      }

      // C2 Interrogation Buffer [t_handoff, t_engage_auth] [ASM-033]
      if (this.dom.interrogationWindowFill && tr && tr.handoff_pass && tr.t_interrogate_s > 1) {
        const hPct = Math.max(0, Math.min(100, ((tr.t_handoff_s - tl.t_start_s) / totalSpan) * 100));
        const aPct = Math.max(0, Math.min(100, ((tr.t_engage_auth_s - tl.t_start_s) / totalSpan) * 100));
        const intW = Math.max(0, aPct - hPct);
        if (intW > 0.3) {
          this.dom.interrogationWindowFill.style.display = "flex";
          this.dom.interrogationWindowFill.style.left = `${hPct}%`;
          this.dom.interrogationWindowFill.style.width = `${intW}%`;
          if (this.dom.interrogationLabel) {
            this.dom.interrogationLabel.textContent =
              intW > 8 ? `Interrogate (${Math.round(tr.t_interrogate_s / 60)}m)` : "";
          }
        } else {
          this.dom.interrogationWindowFill.style.display = "none";
        }
      } else if (this.dom.interrogationWindowFill) {
        this.dom.interrogationWindowFill.style.display = "none";
      }

      this.dom.markerEntry.style.display = "block";
      this.dom.markerEntry.style.left = `${entryPct}%`;

      this.dom.markerExit.style.display = "block";
      this.dom.markerExit.style.left = `${exitPct}%`;
      this.dom.markerExitLabel.textContent = `t_exp (${Math.round(tl.t_exp_s / 60)}m)`;

      if (this.dom.markerHandoff && tr) {
        const hPct = ((tr.t_handoff_s - tl.t_start_s) / totalSpan) * 100;
        const clampedPct = Math.max(2, Math.min(98, hPct));
        this.dom.markerHandoff.style.display = "block";
        this.dom.markerHandoff.style.left = `${clampedPct}%`;
        this.dom.markerHandoff.className = `exposure-marker marker-handoff ${
          tr.handoff_pass ? "handoff-pass" : "handoff-fail"
        }`;
        this.dom.markerHandoffLabel.textContent = tr.handoff_pass
          ? `✓ Lock (${Math.round(tr.t_handoff_s / 60)}m)`
          : `✕ ${tr.feasible ? "Late" : "Infeasible"}`;
      }

      if (this.dom.markerAuth) {
        if (tr && tr.handoff_pass && tr.t_interrogate_s > 0) {
          const aPct = ((tr.t_engage_auth_s - tl.t_start_s) / totalSpan) * 100;
          this.dom.markerAuth.style.display = "block";
          this.dom.markerAuth.style.left = `${Math.max(2, Math.min(98, aPct))}%`;
          this.dom.markerAuthLabel.textContent = `⚡ Auth (${Math.round(tr.t_engage_auth_s / 60)}m)`;
        } else {
          this.dom.markerAuth.style.display = "none";
        }
      }

      if (this.dom.markerNeutralized) {
        if (eff && eff.outcome && eff.outcome.engaged && eff.engagement_band) {
          const nPct = ((eff.engagement_band.t_neutralized_s - tl.t_start_s) / totalSpan) * 100;
          this.dom.markerNeutralized.style.display = "block";
          this.dom.markerNeutralized.style.left = `${Math.max(2, Math.min(98, nPct))}%`;
          this.dom.markerNeutralizedLabel.textContent = `✦ Neut. (${formatDurationCompact(
            eff.engagement_band.t_neutralized_s
          )})`;
        } else {
          this.dom.markerNeutralized.style.display = "none";
        }
      }

      this.dom.axisSummary.textContent =
        eff && eff.outcome
          ? eff.outcome.summary
          : tr
          ? tr.handoff_summary
          : `Exposure Window: t = 0 → t = ${formatDurationCompact(tl.t_exp_s)}`;
    }

    _emitState() {
      if (!this.result) return;
      const tl = this.result.timeline;
      const tr = this.result.tracking || null;
      const eff = this.result.effector || null;
      const state = this.computeSubmarineState(this.currentTimeS);

      this.dom.scrubber.value = String(state.t_s);
      const totalSpan = Math.max(1e-6, tl.t_end_s - tl.t_start_s);
      const playheadPct = ((state.t_s - tl.t_start_s) / totalSpan) * 100;
      this.dom.playheadNeedle.style.left = `${Math.max(0, Math.min(100, playheadPct))}%`;

      this.dom.readoutSimTime.textContent = formatSignedHMS(state.t_s);
      this.dom.readoutElapsed.textContent = formatDurationCompact(state.elapsed_dwell_s);
      this.dom.readoutRemaining.textContent = formatDurationCompact(state.remaining_dwell_s);

      if (this.dom.readoutAou) {
        if (state.aou_radius_km <= 0) {
          this.dom.readoutAou.textContent = "—";
        } else {
          const acquiring = tr && tr.handoff_pass && state.t_s >= tr.t_contact_s && state.t_s < tr.t_handoff_s;
          this.dom.readoutAou.textContent = state.aou_locked
            ? `${state.aou_radius_km.toFixed(1)} km (Locked)`
            : acquiring
            ? `${state.aou_radius_km.toFixed(1)} km (Acquiring)`
            : state.t_s <= tl.t_exp_s
            ? `${state.aou_radius_km.toFixed(1)} km (Bounded)`
            : `${state.aou_radius_km.toFixed(1)} km (Growing)`;
        }
      }

      const neutralized = Boolean(
        eff &&
          eff.outcome &&
          eff.outcome.engaged &&
          eff.engagement_band &&
          state.t_s >= eff.engagement_band.t_neutralized_s
      );

      const badge = this.dom.readoutStatus;
      badge.className = "status-badge";
      if (neutralized) {
        badge.classList.add("status-neutralized");
        badge.textContent = "NEUTRALIZED";
      } else if (state.evading) {
        badge.classList.add("status-neutralized");
        badge.textContent = `ENGAGED · EVADE ${Math.round(state.speed_knots)} KT`;
      } else if (tr && tr.handoff_pass && state.t_s >= tr.t_handoff_s) {
        badge.classList.add("status-handoff");
        badge.textContent =
          state.t_s < tr.t_engage_auth_s ? "TRACKED · INTERROGATING" : "TRACKED · ENGAGE AUTH";
      } else if (tr && tr.handoff_pass && state.t_s >= tr.t_contact_s) {
        badge.classList.add("status-lost");
        badge.textContent = "SONAR OVERLAP · ACQUIRING";
      } else if (state.status === "DETECTED") {
        badge.classList.add("status-detected");
        badge.textContent = "BARRIER DETECT";
      } else if (state.status === "CONTACT_LOST") {
        if (tr && state.t_s <= tr.t_max_handoff_s) {
          badge.classList.add("status-detected");
          badge.textContent = "POST-EXIT AOU";
        } else {
          badge.classList.add("status-lost");
          badge.textContent = "CONTACT LOST";
        }
      } else if (state.status === "BYPASSED") {
        badge.classList.add("status-bypassed");
        badge.textContent = "BYPASSED (GAP)";
      } else {
        badge.classList.add("status-pre");
        badge.textContent = "PRE-ENTRY";
      }

      this.onTimeUpdate(state, this.animPhase);
    }
  }

  global.TimelineController = TimelineController;
  global.TimelineFormatters = { formatSignedHMS, formatDurationCompact };
})(window);
