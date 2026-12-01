/* Maritime Gap & Blockade Mapper — HiDPI 2D Flat & 3D Globe Cartographic Renderer */

(function (global) {
  "use strict";

  const KM_PER_DEG = 111.1949;
  const NM_TO_KM = 1.852;

  const THEMES = {
    light: {
      ocean: "#F8FAFC",
      globeOcean: "#F1F5F9",
      globeRim: "#CBD5E1",
      graticule: "rgba(148, 163, 184, 0.22)",
      landNeutral: "#CBD5E1",
      landNeutralHover: "#94A3B8",
      landStroke: "#F8FAFC",
      target: "#DC2626",
      targetHover: "#B91C1C",
      ally: "#FB923C",
      allyHover: "#EA580C",
      blockader: "#2563EB",
      blockaderHover: "#1D4ED8",
      barrierMain: "#0F172A",
      barrierHalo: "rgba(248, 250, 252, 0.92)",
      barrierHighlight: "#2563EB",
      pillBg: "rgba(255, 255, 255, 0.95)",
      pillBorder: "#CBD5E1",
      pillText: "#0F172A",
      pillActiveBg: "#2563EB",
      pillActiveText: "#FFFFFF",
      redRing: "#DC2626",
      blueRing: "#2563EB",
      hatchStroke: "#7F1D1D",
      hatchBg: "rgba(127, 29, 29, 0.14)",
      deniedLine: "rgba(37, 99, 235, 0.55)",
      cardBg: "rgba(255, 255, 255, 0.95)",
      cardBorder: "#E2E8F0",
      cardText: "#0F172A",
      cardMuted: "#64748B",
    },
    dark: {
      ocean: "#0B1120",
      globeOcean: "#0F172A",
      globeRim: "#334155",
      graticule: "rgba(71, 85, 105, 0.25)",
      landNeutral: "#334155",
      landNeutralHover: "#475569",
      landStroke: "#0B1120",
      target: "#DC2626",
      targetHover: "#EF4444",
      ally: "#FB923C",
      allyHover: "#FDBA74",
      blockader: "#2563EB",
      blockaderHover: "#3B82F6",
      barrierMain: "#F8FAFC",
      barrierHalo: "rgba(11, 17, 32, 0.92)",
      barrierHighlight: "#38BDF8",
      pillBg: "rgba(15, 23, 42, 0.94)",
      pillBorder: "#334155",
      pillText: "#F8FAFC",
      pillActiveBg: "#3B82F6",
      pillActiveText: "#FFFFFF",
      redRing: "#EF4444",
      blueRing: "#3B82F6",
      hatchStroke: "#FCA5A5",
      hatchBg: "rgba(239, 68, 68, 0.18)",
      deniedLine: "rgba(96, 165, 250, 0.6)",
      cardBg: "rgba(15, 23, 42, 0.94)",
      cardBorder: "#1E293B",
      cardText: "#F1F5F9",
      cardMuted: "#94A3B8",
    },
  };

  class MapRenderer {
    constructor(canvas, meta, callbacks) {
      this.canvas = canvas;
      this.ctx = canvas.getContext("2d");
      this.meta = meta;
      this.cb = callbacks || {};

      this.width = window.innerWidth;
      this.height = window.innerHeight;
      this.dpr = Math.min(window.devicePixelRatio || 1, 2);

      this.mode = "2d"; // '2d' | '3d'
      this.theme = "light";

      // 2D camera state
      this.view2d = {
        zoom: 1.0,
        panX: 0,
        panY: 0,
        baseScale: 180,
      };
      // 3D globe state
      this.view3d = {
        rotate: [-15, -24, 0],
        zoom: 1.0,
        baseScale: 280,
      };

      // Scenario visual state (synced from app.js)
      this.roles = new Map(); // iso3 -> 'target' | 'ally' | 'blockader'
      this.includeOverseas = false;
      this.extendMrbmToAllies = false;
      this.containmentDomain = "all_domain";
      this.mrbmTargetKm = 0;
      this.mrbmBlockaderKm = 0;
      this.unit = "nm";
      this.layers = {
        barriers: true,
        missileRings: true,
        countryShading: true,
        distanceLabels: true,
      };
      this.result = null;
      this.hoveredIso = null;
      this.selectedGapId = null;
      this.pulseGapId = null;
      this.pulseStart = 0;

      // Build GeoJSON feature objects once from compact rings for d3-geo
      this.features = [];
      this.isoToFeature = new Map();
      this._buildFeatures();
      this.graticule = D3Geo.geoGraticule10();

      // Offscreen canvases for unified missile envelope + perimeter + Contested Zone hatch
      this.offRed = document.createElement("canvas");
      this.offBlue = document.createElement("canvas");
      this.offEdge = document.createElement("canvas");
      this.offOverlap = document.createElement("canvas");
      this.hatchPatternLight = this._makeHatchPattern(THEMES.light);
      this.hatchPatternDark = this._makeHatchPattern(THEMES.dark);

      // Interaction tracking
      this.isDragging = false;
      this.dragMoved = false;
      this.dragStart = { x: 0, y: 0 };
      this.dragOrigin = null;
      this.animFrame = null;
      this.flyAnim = null;

      this._bindEvents();
      this.resize();
    }

    _makeHatchPattern(t) {
      const c = document.createElement("canvas");
      c.width = 10;
      c.height = 10;
      const g = c.getContext("2d");
      g.fillStyle = t.hatchBg;
      g.fillRect(0, 0, 10, 10);
      g.strokeStyle = t.hatchStroke;
      g.lineWidth = 1.35;
      g.beginPath();
      g.moveTo(-2, 10);
      g.lineTo(10, -2);
      g.moveTo(0, 12);
      g.lineTo(12, 0);
      g.stroke();
      return this.ctx.createPattern(c, "repeat");
    }

    _buildFeatures() {
      const TWO_PI = 2 * Math.PI;
      for (const c of this.meta.countries) {
        const polys = [];
        for (const ringObj of c.r) {
          let ring = ringObj.c;
          const testPoly = { type: "Polygon", coordinates: [ring] };
          if (D3Geo.geoArea(testPoly) > TWO_PI) {
            ring = ring.slice().reverse();
          }
          polys.push([ring]);
        }
        const feat = {
          type: "Feature",
          properties: { iso3: c.iso3, name: c.name, sov: c.sov, ov: c.ov, cen: c.cen, ll: c.ll },
          geometry: { type: "MultiPolygon", coordinates: polys },
          _country: c,
        };
        this.features.push(feat);
        this.isoToFeature.set(c.iso3, feat);
      }
    }

    resize() {
      this.width = window.innerWidth;
      this.height = window.innerHeight;
      this.dpr = Math.min(window.devicePixelRatio || 1, 2);

      this.canvas.width = Math.floor(this.width * this.dpr);
      this.canvas.height = Math.floor(this.height * this.dpr);
      this.canvas.style.width = this.width + "px";
      this.canvas.style.height = this.height + "px";

      // Offscreen mask canvases at CSS resolution (crisp & fast)
      for (const oc of [this.offRed, this.offBlue, this.offEdge, this.offOverlap]) {
        oc.width = this.width;
        oc.height = this.height;
      }

      const usableW = Math.max(640, this.width - 330);
      this.view2d.baseScale = Math.min(usableW / 5.45, this.height / 2.95);
      this.view3d.baseScale = Math.min(usableW, this.height) * 0.43;
      this.render();
    }

    getProjection(w = this.width, h = this.height, isExport = false) {
      const drawerOffset = (!isExport && document.body.classList.contains("drawer-open") && w > 900) ? 165 : 0;
      const centerX = w * 0.5 - drawerOffset;
      if (this.mode === "2d") {
        const base = isExport ? Math.min(w / 5.45, h / 2.85) : this.view2d.baseScale;
        const scale = base * this.view2d.zoom;
        return D3Geo.geoNaturalEarth1()
          .scale(scale)
          .translate([
            centerX + this.view2d.panX * (w / this.width),
            h * 0.52 + this.view2d.panY * (h / this.height),
          ])
          .rotate([-10, 0, 0]);
      } else {
        const base = isExport ? Math.min(w, h) * 0.42 : this.view3d.baseScale;
        const scale = base * this.view3d.zoom;
        return D3Geo.geoOrthographic()
          .scale(scale)
          .translate([centerX, h * 0.51])
          .rotate(this.view3d.rotate)
          .clipAngle(90);
      }
    }

    setMode(mode) {
      if (this.mode === mode) return;
      this.mode = mode;
      this.flyAnim = null;
      this.render();
    }

    setTheme(theme) {
      this.theme = theme;
      this.render();
    }

    updateState(state) {
      this.roles = state.roles;
      this.includeOverseas = state.includeOverseas;
      this.extendMrbmToAllies = state.extendMrbmToAllies;
      this.containmentDomain = state.containmentDomain;
      this.mrbmTargetKm = state.mrbmTargetKm;
      this.mrbmBlockaderKm = state.mrbmBlockaderKm;
      this.unit = state.unit;
      this.layers = state.layers;
      this.result = state.result;
      this.render();
    }

    zoomBy(factor, cx = this.width * 0.48, cy = this.height * 0.51) {
      if (this.mode === "2d") {
        const prevZoom = this.view2d.zoom;
        const nextZoom = Math.max(0.85, Math.min(12, prevZoom * factor));
        const ratio = nextZoom / prevZoom;
        const ox = this.width * 0.48;
        const oy = this.height * 0.52;
        this.view2d.panX = (this.view2d.panX + ox - cx) * ratio - (ox - cx);
        this.view2d.panY = (this.view2d.panY + oy - cy) * ratio - (oy - cy);
        this.view2d.zoom = nextZoom;
      } else {
        this.view3d.zoom = Math.max(0.75, Math.min(6.5, this.view3d.zoom * factor));
      }
      this.render();
    }

    resetView() {
      this.flyAnim = null;
      if (this.mode === "2d") {
        this.view2d.zoom = 1.0;
        this.view2d.panX = 0;
        this.view2d.panY = 0;
      } else {
        this.view3d.zoom = 1.0;
        this.view3d.rotate = [-15, -24, 0];
      }
      this.render();
    }

    flyToLonLat(lon, lat, targetZoom = 2.6, pulseGapId = null) {
      const startTime = performance.now();
      const duration = 620;
      if (pulseGapId) {
        this.selectedGapId = pulseGapId;
        this.pulseGapId = pulseGapId;
        this.pulseStart = startTime;
      }

      if (this.mode === "2d") {
        // Compute target pan so (lon, lat) lands cleanly near viewport center-left (accounting for open drawer)
        const baseProj = D3Geo.geoNaturalEarth1()
          .scale(this.view2d.baseScale * targetZoom)
          .translate([this.width * 0.48, this.height * 0.52])
          .rotate([-10, 0, 0]);
        const p = baseProj([lon, lat]);
        if (!p) return;
        const goalX = this.width * 0.45;
        const goalY = this.height * 0.48;
        const endPanX = goalX - p[0];
        const endPanY = goalY - p[1];

        const sZoom = this.view2d.zoom;
        const sPanX = this.view2d.panX;
        const sPanY = this.view2d.panY;

        this.flyAnim = {
          startTime, duration,
          tick: (t) => {
            const e = 1 - Math.pow(1 - t, 3);
            this.view2d.zoom = sZoom + (targetZoom - sZoom) * e;
            this.view2d.panX = sPanX + (endPanX - sPanX) * e;
            this.view2d.panY = sPanY + (endPanY - sPanY) * e;
          },
        };
      } else {
        const sRot = this.view3d.rotate.slice();
        let eLon = -lon;
        let dLon = eLon - sRot[0];
        while (dLon > 180) dLon -= 360;
        while (dLon < -180) dLon += 360;
        const eLat = -Math.max(-85, Math.min(85, lat));
        const sZoom = this.view3d.zoom;
        const eZoom = Math.min(3.5, Math.max(1.25, targetZoom * 0.65));

        this.flyAnim = {
          startTime, duration,
          tick: (t) => {
            const e = 1 - Math.pow(1 - t, 3);
            this.view3d.rotate = [sRot[0] + dLon * e, sRot[1] + (eLat - sRot[1]) * e, 0];
            this.view3d.zoom = sZoom + (eZoom - sZoom) * e;
          },
        };
      }
      this._ensureLoop();
    }

    _ensureLoop() {
      if (this.animFrame) return;
      const step = (now) => {
        this.animFrame = null;
        let keepGoing = false;
        if (this.flyAnim) {
          const t = Math.min(1, (now - this.flyAnim.startTime) / this.flyAnim.duration);
          this.flyAnim.tick(t);
          if (t < 1) keepGoing = true;
          else this.flyAnim = null;
        }
        if (this.pulseGapId && now - this.pulseStart < 1700) {
          keepGoing = true;
        } else if (this.pulseGapId && now - this.pulseStart >= 1700) {
          this.pulseGapId = null;
        }
        this.render();
        if (keepGoing) {
          this.animFrame = requestAnimationFrame(step);
        }
      };
      this.animFrame = requestAnimationFrame(step);
    }

    effectiveRole(c) {
      const direct = this.roles.get(c.iso3);
      if (direct) return direct;
      if (this.includeOverseas && c.ov && c.sov) {
        return this.roles.get(c.sov) || null;
      }
      return null;
    }

    hitTestCountry(clientX, clientY) {
      const rect = this.canvas.getBoundingClientRect();
      const x = clientX - rect.left;
      const y = clientY - rect.top;
      const proj = this.getProjection();
      if (this.mode === "3d") {
        // Reject clicks outside globe disk
        const tr = proj.translate();
        const r = proj.scale();
        if (Math.hypot(x - tr[0], y - tr[1]) > r) return null;
      }
      const lonlat = proj.invert ? proj.invert([x, y]) : null;
      if (!lonlat || Number.isNaN(lonlat[0]) || Number.isNaN(lonlat[1])) return null;
      for (let i = 0; i < this.features.length; i++) {
        if (D3Geo.geoContains(this.features[i], lonlat)) {
          return this.features[i]._country;
        }
      }
      return null;
    }

    _bindEvents() {
      const canvas = this.canvas;
      canvas.addEventListener("mousedown", (e) => {
        if (e.button !== 0) return;
        this.isDragging = true;
        this.dragMoved = false;
        this.flyAnim = null;
        this.dragStart = { x: e.clientX, y: e.clientY };
        this.dragOrigin = this.mode === "2d"
          ? { panX: this.view2d.panX, panY: this.view2d.panY }
          : { rot: this.view3d.rotate.slice() };
      });

      window.addEventListener("mousemove", (e) => {
        if (this.isDragging) {
          const dx = e.clientX - this.dragStart.x;
          const dy = e.clientY - this.dragStart.y;
          if (Math.hypot(dx, dy) > 4) this.dragMoved = true;
          if (this.mode === "2d") {
            this.view2d.panX = this.dragOrigin.panX + dx;
            this.view2d.panY = this.dragOrigin.panY + dy;
          } else {
            const sens = 0.28 / Math.sqrt(this.view3d.zoom);
            this.view3d.rotate = [
              this.dragOrigin.rot[0] + dx * sens,
              Math.max(-85, Math.min(85, this.dragOrigin.rot[1] - dy * sens)),
              0,
            ];
          }
          this.render();
        } else if (e.target === canvas) {
          const hit = this.hitTestCountry(e.clientX, e.clientY);
          const iso = hit ? hit.iso3 : null;
          if (iso !== this.hoveredIso) {
            this.hoveredIso = iso;
            this.render();
          }
          if (this.cb.onHover) this.cb.onHover(hit, e.clientX, e.clientY);
        }
      });

      window.addEventListener("mouseup", (e) => {
        if (!this.isDragging) return;
        this.isDragging = false;
        if (!this.dragMoved && e.target === canvas) {
          const hit = this.hitTestCountry(e.clientX, e.clientY);
          if (this.cb.onClick) this.cb.onClick(hit, e);
        }
      });

      canvas.addEventListener("contextmenu", (e) => {
        e.preventDefault();
        const hit = this.hitTestCountry(e.clientX, e.clientY);
        if (hit && this.cb.onContextMenu) {
          this.cb.onContextMenu(hit, e.clientX, e.clientY);
        }
      });

      canvas.addEventListener("wheel", (e) => {
        e.preventDefault();
        const factor = e.deltaY < 0 ? 1.18 : 1 / 1.18;
        const rect = canvas.getBoundingClientRect();
        this.zoomBy(factor, e.clientX - rect.left, e.clientY - rect.top);
      }, { passive: false });

      window.addEventListener("resize", () => this.resize());
    }

    _collectMissileSamplePoints(roleList) {
      const pts = [];
      for (const c of this.meta.countries) {
        const r = this.effectiveRole(c);
        if (!roleList.includes(r)) continue;
        if (c.sm) {
          for (let i = 0; i < c.sm.length; i++) pts.push(c.sm[i]);
        }
        if (this.includeOverseas && c.so) {
          for (let i = 0; i < c.so.length; i++) pts.push(c.so[i]);
        }
      }
      return pts;
    }

    _drawUnifiedMask(offCanvas, proj, samplePts, radiusKm, colorHex) {
      const w = offCanvas.width;
      const h = offCanvas.height;
      const g = offCanvas.getContext("2d");
      g.clearRect(0, 0, w, h);
      if (radiusKm <= 0 || samplePts.length === 0) return false;

      const degRadius = radiusKm / KM_PER_DEG;
      // Adaptive subsampling: adjacent coastal samples are ~42km apart; subsampling step keeps < 2km sagitta!
      const step = Math.max(1, Math.min(6, Math.floor(radiusKm / 260)));
      const circleGen = D3Geo.geoCircle().radius(degRadius).precision(radiusKm > 1000 ? 10 : 12);
      const path = D3Geo.geoPath(proj, g);

      g.fillStyle = colorHex;
      g.beginPath();
      for (let i = 0; i < samplePts.length; i += step) {
        const p = samplePts[i];
        circleGen.center(p);
        path(circleGen());
      }
      // Always include last point
      if (samplePts.length > 1) {
        circleGen.center(samplePts[samplePts.length - 1]);
        path(circleGen());
      }
      g.fill();
      return true;
    }

    _compositeMaskWithPerimeter(ctx, maskCanvas, edgeCanvas, washAlpha, strokeAlpha) {
      const w = maskCanvas.width;
      const h = maskCanvas.height;
      // 1. Soft translucent wash (zero internal double-alpha overlaps!)
      ctx.save();
      ctx.globalAlpha = washAlpha;
      ctx.drawImage(maskCanvas, 0, 0, this.width, this.height);
      ctx.restore();

      // 2. Crisp 1px outer hairline perimeter via morphological dilation minus interior
      const eg = edgeCanvas.getContext("2d");
      eg.clearRect(0, 0, w, h);
      eg.globalCompositeOperation = "source-over";
      eg.drawImage(maskCanvas, -1.2, 0);
      eg.drawImage(maskCanvas, 1.2, 0);
      eg.drawImage(maskCanvas, 0, -1.2);
      eg.drawImage(maskCanvas, 0, 1.2);
      eg.globalCompositeOperation = "destination-out";
      eg.drawImage(maskCanvas, 0, 0);
      eg.globalCompositeOperation = "source-over";

      ctx.save();
      ctx.globalAlpha = strokeAlpha;
      ctx.drawImage(edgeCanvas, 0, 0, this.width, this.height);
      ctx.restore();
    }

    _renderMapToContext(ctx, w, h, dpr, isExport = false) {
      const t = THEMES[this.theme];
      const proj = this.getProjection(w, h, isExport);
      const path = D3Geo.geoPath(proj, ctx);

      ctx.save();
      ctx.scale(dpr, dpr);

      // 1. Ocean Canvas Background
      ctx.fillStyle = t.ocean;
      ctx.fillRect(0, 0, w, h);

      // Clip mask for sphere / 2D map boundary
      ctx.save();
      if (this.mode === "3d") {
        ctx.beginPath();
        path({ type: "Sphere" });
        ctx.fillStyle = t.globeOcean;
        ctx.fill();
        ctx.clip();
      } else {
        ctx.beginPath();
        path({ type: "Sphere" });
        ctx.clip();
      }

      // Subtle Graticule
      ctx.beginPath();
      path(this.graticule);
      ctx.strokeStyle = t.graticule;
      ctx.lineWidth = 0.6;
      ctx.stroke();

      // 2. Missile Threat Envelopes (Rendered under barriers, cleanly over water & faint under/over land)
      const showRed = this.layers.missileRings && this.mrbmTargetKm > 0;
      const showBlue =
        this.layers.missileRings &&
        this.containmentDomain === "surface_denial" &&
        this.mrbmBlockaderKm > 0;

      let hasRed = false;
      let hasBlue = false;

      if (showRed || showBlue) {
        // Use matching projection size for offscreen masks
        const maskProj = isExport ? proj : this.getProjection(this.width, this.height);
        if (isExport) {
          for (const oc of [this.offRed, this.offBlue, this.offEdge, this.offOverlap]) {
            oc.width = w;
            oc.height = h;
          }
        }
        if (showRed) {
          const redRoles = this.extendMrbmToAllies ? ["target", "ally"] : ["target"];
          const redPts = this._collectMissileSamplePoints(redRoles);
          hasRed = this._drawUnifiedMask(this.offRed, maskProj, redPts, this.mrbmTargetKm, t.redRing);
        }
        if (showBlue) {
          const bluePts = this._collectMissileSamplePoints(["blockader"]);
          hasBlue = this._drawUnifiedMask(this.offBlue, maskProj, bluePts, this.mrbmBlockaderKm, t.blueRing);
        }
      }

      // 3. Country Landmasses
      for (let i = 0; i < this.features.length; i++) {
        const feat = this.features[i];
        const c = feat._country;
        const role = this.layers.countryShading ? this.effectiveRole(c) : null;
        const isHover = !isExport && this.hoveredIso === c.iso3;

        let fill = t.landNeutral;
        if (role === "target") fill = isHover ? t.targetHover : t.target;
        else if (role === "ally") fill = isHover ? t.allyHover : t.ally;
        else if (role === "blockader") fill = isHover ? t.blockaderHover : t.blockader;
        else if (isHover) fill = t.landNeutralHover;

        ctx.beginPath();
        path(feat);
        ctx.fillStyle = fill;
        ctx.fill();
        ctx.strokeStyle = t.landStroke;
        ctx.lineWidth = this.mode === "2d" ? Math.max(0.45, 0.7 / Math.sqrt(this.view2d.zoom)) : 0.6;
        ctx.stroke();
      }

      // 4. Composite Missile Envelopes & Diagonal-Hatched Contested Zone ON TOP of map canvas
      if (hasRed) {
        this._compositeMaskWithPerimeter(ctx, this.offRed, this.offEdge, 0.13, 0.68);
      }
      if (hasBlue) {
        this._compositeMaskWithPerimeter(ctx, this.offBlue, this.offEdge, 0.13, 0.68);
      }
      if (hasRed && hasBlue) {
        // Mutual Overlap = Contested Zone (Diagonal Hatch Pattern)
        const og = this.offOverlap.getContext("2d");
        og.clearRect(0, 0, this.offOverlap.width, this.offOverlap.height);
        og.globalCompositeOperation = "source-over";
        og.drawImage(this.offRed, 0, 0);
        og.globalCompositeOperation = "source-in";
        og.drawImage(this.offBlue, 0, 0);
        og.fillStyle = this.theme === "dark" ? this.hatchPatternDark : this.hatchPatternLight;
        og.fillRect(0, 0, this.offOverlap.width, this.offOverlap.height);
        og.globalCompositeOperation = "source-over";
        ctx.drawImage(this.offOverlap, 0, 0, w, h);
      }

      // Restore export offscreen canvas dimensions if changed
      if (isExport) {
        for (const oc of [this.offRed, this.offBlue, this.offEdge, this.offOverlap]) {
          oc.width = this.width;
          oc.height = this.height;
        }
      }

      // 5. Maritime Barrier Lines (Chokepoint Gaps = Solid, Open-Ocean Cordons = Dashed)
      const labelBoxes = [];
      if (this.layers.barriers && this.result && this.result.gaps && this.result.gaps.length > 0) {
        const now = performance.now();
        for (const gap of this.result.gaps) {
          const isSelected = !isExport && gap.gap_id === this.selectedGapId;
          const isPulsing = !isExport && gap.gap_id === this.pulseGapId && (now - this.pulseStart < 1700);
          const isCordon = gap.type === "open_ocean_cordon";
          const lineGeo = gap.geometry;

          // Halo stroke for crisp contrast over ocean/rings
          ctx.save();
          ctx.beginPath();
          path(lineGeo);
          ctx.strokeStyle = t.barrierHalo;
          ctx.lineWidth = isSelected ? 6.5 : 4.8;
          ctx.lineCap = "round";
          ctx.lineJoin = "round";
          if (isCordon) ctx.setLineDash([7, 6]);
          ctx.stroke();

          // Pulse glow on row click
          if (isPulsing) {
            const p = ((now - this.pulseStart) % 850) / 850;
            ctx.beginPath();
            path(lineGeo);
            ctx.strokeStyle = t.barrierHighlight;
            ctx.globalAlpha = 0.55 * (1 - p);
            ctx.lineWidth = 4 + p * 14;
            ctx.setLineDash([]);
            ctx.stroke();
            ctx.globalAlpha = 1;
          }

          // Primary barrier stroke
          ctx.beginPath();
          path(lineGeo);
          ctx.strokeStyle = isSelected ? t.barrierHighlight : t.barrierMain;
          ctx.lineWidth = isSelected ? 3.2 : 2.3;
          if (isCordon) ctx.setLineDash([7, 6]);
          ctx.stroke();
          ctx.restore();

          // Anchor dots at endpoints (visible hemisphere check for 3D)
          const drawAnchorDot = (coords, role) => {
            if (this.mode === "3d") {
              const rot = proj.rotate();
              const distRad = D3Geo.geoDistance(coords, [-rot[0], -rot[1]]);
              if (distRad > Math.PI / 2 - 0.02) return;
            }
            const pt = proj(coords);
            if (!pt) return;
            ctx.beginPath();
            ctx.arc(pt[0], pt[1], isSelected ? 4 : 2.9, 0, Math.PI * 2);
            ctx.fillStyle = role === "blockader_envelope" ? t.blockader : (isSelected ? t.barrierHighlight : t.barrierMain);
            ctx.fill();
            ctx.strokeStyle = t.barrierHalo;
            ctx.lineWidth = 1.2;
            ctx.stroke();
          };
          drawAnchorDot(gap.anchor_a.coords, gap.anchor_a.role);
          drawAnchorDot(gap.anchor_b.coords, gap.anchor_b.role);
        }

        // 6. Floating Distance Pills (`nm` / `km`) with clean collision avoidance
        if (this.layers.distanceLabels) {
          ctx.font = '600 10.5px ui-monospace, "SFMono-Regular", Menlo, Consolas, monospace';
          for (const gap of this.result.gaps) {
            const mid = gap.midpoint;
            if (this.mode === "3d") {
              const rot = proj.rotate();
              if (D3Geo.geoDistance(mid, [-rot[0], -rot[1]]) > Math.PI / 2 - 0.06) continue;
            }
            const pt = proj(mid);
            if (!pt || pt[0] < 30 || pt[0] > w - 30 || pt[1] < 60 || pt[1] > h - 40) continue;

            const isSelected = !isExport && gap.gap_id === this.selectedGapId;
            const val = this.unit === "km"
              ? Math.round(gap.length_nm * NM_TO_KM).toLocaleString() + " km"
              : (gap.length_nm >= 100 ? Math.round(gap.length_nm).toLocaleString() : gap.length_nm.toFixed(1)) + " nm";

            const tw = ctx.measureText(val).width;
            const pw = tw + 11;
            const ph = 18;
            const bx = pt[0] - pw / 2;
            const by = pt[1] - ph / 2;

            // Skip colliding minor labels unless selected
            if (!isSelected) {
              let collides = false;
              for (const b of labelBoxes) {
                if (bx < b.x + b.w + 3 && bx + pw + 3 > b.x && by < b.y + b.h + 2 && by + ph + 2 > b.y) {
                  collides = true;
                  break;
                }
              }
              if (collides) continue;
            }
            labelBoxes.push({ x: bx, y: by, w: pw, h: ph });

            ctx.save();
            ctx.beginPath();
            this._roundRect(ctx, bx, by, pw, ph, 9);
            ctx.fillStyle = isSelected ? t.pillActiveBg : t.pillBg;
            ctx.fill();
            ctx.strokeStyle = isSelected ? t.pillActiveBg : t.pillBorder;
            ctx.lineWidth = 1;
            ctx.stroke();

            ctx.fillStyle = isSelected ? t.pillActiveText : t.pillText;
            ctx.textAlign = "center";
            ctx.textBaseline = "middle";
            ctx.fillText(val, pt[0], pt[1] + 0.5);
            ctx.restore();
          }
        }
      }

      ctx.restore(); // End Sphere clip

      // 3D Globe crisp atmospheric rim
      if (this.mode === "3d") {
        ctx.beginPath();
        path({ type: "Sphere" });
        ctx.strokeStyle = t.globeRim;
        ctx.lineWidth = 1.25;
        ctx.stroke();
      }

      ctx.restore();
    }

    _roundRect(ctx, x, y, w, h, r) {
      ctx.moveTo(x + r, y);
      ctx.lineTo(x + w - r, y);
      ctx.quadraticCurveTo(x + w, y, x + w, y + r);
      ctx.lineTo(x + w, y + h - r);
      ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
      ctx.lineTo(x + r, y + h);
      ctx.quadraticCurveTo(x, y + h, x, y + h - r);
      ctx.lineTo(x, y + r);
      ctx.quadraticCurveTo(x, y, x + r, y);
      ctx.closePath();
    }

    render() {
      this._renderMapToContext(this.ctx, this.width, this.height, this.dpr, false);
    }

    // Export clean high-resolution PNG snapshot (auto-hides Inspector, embeds Hero Telemetry + Legend)
    exportPNG(summaryInfo) {
      const expW = 1920;
      const expH = 1080;
      const out = document.createElement("canvas");
      out.width = expW;
      out.height = expH;
      const ctx = out.getContext("2d");

      this._renderMapToContext(ctx, expW, expH, 1, true);

      // Draw crisp Executive Hero Telemetry Card & Compact Legend
      const t = THEMES[this.theme];
      ctx.save();
      const cardX = 28, cardY = expH - 134, cardW = 360, cardH = 106;
      ctx.beginPath();
      this._roundRect(ctx, cardX, cardY, cardW, cardH, 14);
      ctx.fillStyle = t.cardBg;
      ctx.fill();
      ctx.strokeStyle = t.cardBorder;
      ctx.lineWidth = 1.5;
      ctx.stroke();

      ctx.fillStyle = t.cardMuted;
      ctx.font = '600 11px -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif';
      ctx.fillText("TOTAL NAVAL BARRIER  ·  " + (summaryInfo.title || "MARITIME GAP MAPPER").toUpperCase(), cardX + 18, cardY + 26);

      ctx.fillStyle = t.cardText;
      ctx.font = '700 34px ui-monospace, "SFMono-Regular", Menlo, Consolas, monospace';
      ctx.fillText(summaryInfo.heroValueText, cardX + 18, cardY + 66);

      ctx.fillStyle = t.cardMuted;
      ctx.font = '500 12px ui-monospace, "SFMono-Regular", Menlo, Consolas, monospace';
      ctx.fillText(summaryInfo.subText, cardX + 18, cardY + 91);

      // Compact Legend Pill
      const legX = cardX + cardW + 16, legY = expH - 64, legW = 470, legH = 36;
      ctx.beginPath();
      this._roundRect(ctx, legX, legY, legW, legH, 18);
      ctx.fillStyle = t.cardBg;
      ctx.fill();
      ctx.strokeStyle = t.cardBorder;
      ctx.lineWidth = 1.5;
      ctx.stroke();

      const items = [
        { color: t.target, label: "Target" },
        { color: t.ally, label: "Ally" },
        { color: t.blockader, label: "Blockader" },
        { line: "solid", label: "Chokepoint" },
        { line: "dashed", label: "Cordon >1000nm" },
      ];
      let lx = legX + 18;
      ctx.font = '500 12px -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif';
      for (const it of items) {
        if (it.color) {
          ctx.fillStyle = it.color;
          ctx.beginPath();
          ctx.arc(lx + 4, legY + 18, 4.5, 0, Math.PI * 2);
          ctx.fill();
          lx += 14;
        } else {
          ctx.save();
          ctx.strokeStyle = t.barrierMain;
          ctx.lineWidth = 2.5;
          if (it.line === "dashed") ctx.setLineDash([5, 4]);
          ctx.beginPath();
          ctx.moveTo(lx, legY + 18);
          ctx.lineTo(lx + 16, legY + 18);
          ctx.stroke();
          ctx.restore();
          lx += 22;
        }
        ctx.fillStyle = t.cardText;
        ctx.fillText(it.label, lx, legY + 22);
        lx += ctx.measureText(it.label).width + 18;
      }

      ctx.restore();
      return out.toDataURL("image/png");
    }

    // Export clean Vector SVG Snapshot
    exportSVG(summaryInfo) {
      const w = 1600, h = 900;
      const t = THEMES[this.theme];
      const proj = this.getProjection(w, h);
      const pathGen = D3Geo.geoPath(proj);
      const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

      const parts = [];
      parts.push(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}">`);
      parts.push(`<rect width="${w}" height="${h}" fill="${t.ocean}"/>`);
      const sphereD = pathGen({ type: "Sphere" }) || "";
      parts.push(`<defs><clipPath id="sphere-clip"><path d="${sphereD}"/></clipPath></defs>`);
      parts.push(`<g clip-path="url(#sphere-clip)">`);
      if (this.mode === "3d") {
        parts.push(`<path d="${sphereD}" fill="${t.globeOcean}"/>`);
      }
      parts.push(`<path d="${pathGen(this.graticule) || ""}" fill="none" stroke="${t.graticule}" stroke-width="0.6"/>`);

      // Countries
      for (const feat of this.features) {
        const c = feat._country;
        const role = this.layers.countryShading ? this.effectiveRole(c) : null;
        let fill = t.landNeutral;
        if (role === "target") fill = t.target;
        else if (role === "ally") fill = t.ally;
        else if (role === "blockader") fill = t.blockader;
        const d = pathGen(feat);
        if (d) parts.push(`<path d="${d}" fill="${fill}" stroke="${t.landStroke}" stroke-width="0.6"/>`);
      }

      // Barriers
      if (this.layers.barriers && this.result && this.result.gaps) {
        for (const gap of this.result.gaps) {
          const d = pathGen(gap.geometry);
          if (!d) continue;
          const dash = gap.type === "open_ocean_cordon" ? ' stroke-dasharray="7 6"' : "";
          parts.push(`<path d="${d}" fill="none" stroke="${t.barrierHalo}" stroke-width="4.5" stroke-linecap="round"${dash}/>`);
          parts.push(`<path d="${d}" fill="none" stroke="${t.barrierMain}" stroke-width="2.2" stroke-linecap="round"${dash}/>`);
        }
      }
      parts.push(`</g>`);
      if (this.mode === "3d") {
        parts.push(`<path d="${sphereD}" fill="none" stroke="${t.globeRim}" stroke-width="1.2"/>`);
      }

      // Hero Telemetry Box
      parts.push(`<g transform="translate(24, ${h - 118})">`);
      parts.push(`<rect width="340" height="94" rx="12" fill="${t.cardBg}" stroke="${t.cardBorder}" stroke-width="1.2"/>`);
      parts.push(`<text x="16" y="24" font-family="system-ui, sans-serif" font-size="10.5" font-weight="600" fill="${t.cardMuted}">${esc("TOTAL NAVAL BARRIER · " + (summaryInfo.title || "").toUpperCase())}</text>`);
      parts.push(`<text x="16" y="60" font-family="ui-monospace, monospace" font-size="30" font-weight="700" fill="${t.cardText}">${esc(summaryInfo.heroValueText)}</text>`);
      parts.push(`<text x="16" y="82" font-family="ui-monospace, monospace" font-size="11" fill="${t.cardMuted}">${esc(summaryInfo.subText)}</text>`);
      parts.push(`</g></svg>`);
      return parts.join("\n");
    }
  }

  global.MapRenderer = MapRenderer;
})(window);
