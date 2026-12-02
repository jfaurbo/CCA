/* Maritime Gap & Blockade Mapper — Spherical Min-Cut & Line-Tightening Web Worker */

(function () {
  "use strict";

  const EARTH_R_KM = 6371.0088;
  const KM_PER_NM = 1.852;
  const EARTH_R_NM = EARTH_R_KM / KM_PER_NM;
  const DEG2RAD = Math.PI / 180;
  const RAD2DEG = 180 / Math.PI;
  const INF_CAP = 1000000000;

  let G = null;        // Unpacked spherical ocean graph
  let META = null;     // Countries, straits, landmarks
  let ISO_TO_IDX = {};
  let COUNTRY_CLUSTERS_MAIN = []; // Per country: array of { cx, cy, cz, maxAng, pts: Float32Array(3*k), ll: Float32Array(2*k) }
  let COUNTRY_CLUSTERS_OVER = [];

  // Distance-field caches so MRBM slider drags cost < 1 ms
  let cacheTargetKey = "";
  let cacheTargetDist = null;
  let cacheBlockKey = "";
  let cacheBlockDist = null;

  function lonLatToXYZ(lon, lat) {
    const lo = lon * DEG2RAD;
    const la = lat * DEG2RAD;
    const cla = Math.cos(la);
    return [cla * Math.cos(lo), cla * Math.sin(lo), Math.sin(la)];
  }

  function haversineKm(lon1, lat1, lon2, lat2) {
    const p1 = lat1 * DEG2RAD;
    const p2 = lat2 * DEG2RAD;
    const dp = (lat2 - lat1) * DEG2RAD;
    const dl = (lon2 - lon1) * DEG2RAD;
    const s1 = Math.sin(dp * 0.5);
    const s2 = Math.sin(dl * 0.5);
    const a = s1 * s1 + Math.cos(p1) * Math.cos(p2) * s2 * s2;
    return 2 * EARTH_R_KM * Math.asin(Math.min(1, Math.sqrt(a)));
  }

  function haversineNm(lon1, lat1, lon2, lat2) {
    return haversineKm(lon1, lat1, lon2, lat2) / KM_PER_NM;
  }

  function slerpLonLat(lon1, lat1, lon2, lat2, t) {
    const a = lonLatToXYZ(lon1, lat1);
    const b = lonLatToXYZ(lon2, lat2);
    let dot = a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
    if (dot > 0.999999) return [lon1, lat1];
    if (dot < -0.999999) dot = -0.999999;
    const om = Math.acos(dot);
    const sinOm = Math.sin(om);
    const w0 = Math.sin((1 - t) * om) / sinOm;
    const w1 = Math.sin(t * om) / sinOm;
    const x = w0 * a[0] + w1 * b[0];
    const y = w0 * a[1] + w1 * b[1];
    const z = w0 * a[2] + w1 * b[2];
    const norm = Math.hypot(x, y, z) || 1;
    return [Math.atan2(y / norm, x / norm) * RAD2DEG, Math.asin(Math.max(-1, Math.min(1, z / norm))) * RAD2DEG];
  }

  function buildClusters(pts) {
    if (!pts || pts.length === 0) return [];
    const CHUNK = 20;
    const clusters = [];
    for (let i = 0; i < pts.length; i += CHUNK) {
      const end = Math.min(pts.length, i + CHUNK);
      const count = end - i;
      const xyz = new Float32Array(count * 3);
      const ll = new Float32Array(count * 2);
      let sx = 0, sy = 0, sz = 0;
      for (let k = 0; k < count; k++) {
        const lo = pts[i + k][0];
        const la = pts[i + k][1];
        const v = lonLatToXYZ(lo, la);
        xyz[k * 3] = v[0];
        xyz[k * 3 + 1] = v[1];
        xyz[k * 3 + 2] = v[2];
        ll[k * 2] = lo;
        ll[k * 2 + 1] = la;
        sx += v[0]; sy += v[1]; sz += v[2];
      }
      const norm = Math.hypot(sx, sy, sz) || 1;
      const cx = sx / norm, cy = sy / norm, cz = sz / norm;
      let minDot = 1.0;
      for (let k = 0; k < count; k++) {
        const d = cx * xyz[k * 3] + cy * xyz[k * 3 + 1] + cz * xyz[k * 3 + 2];
        if (d < minDot) minDot = d;
      }
      const maxAng = Math.acos(Math.max(-1, Math.min(1, minDot))) + 0.002;
      clusters.push({ cx, cy, cz, maxAng, xyz, ll, count });
    }
    return clusters;
  }

  function unpackGraph(buffer, meta) {
    META = meta;
    ISO_TO_IDX = {};
    COUNTRY_CLUSTERS_MAIN = new Array(meta.countries.length);
    COUNTRY_CLUSTERS_OVER = new Array(meta.countries.length);
    for (let i = 0; i < meta.countries.length; i++) {
      const c = meta.countries[i];
      ISO_TO_IDX[c.iso3] = i;
      COUNTRY_CLUSTERS_MAIN[i] = buildClusters(c.sm);
      COUNTRY_CLUSTERS_OVER[i] = buildClusters(c.so);
    }

    const dv = new DataView(buffer);
    let off = 4; // skip 'MGM1'
    const nNodes = dv.getUint32(off, true); off += 4;
    const nEdges = dv.getUint32(off, true); off += 4;
    const bmW = dv.getUint16(off, true); off += 2;
    const bmH = dv.getUint16(off, true); off += 2;

    const readI16 = (n) => {
      const len = n * 2;
      const a = (off & 1) === 0 ? new Int16Array(buffer, off, n) : new Int16Array(buffer.slice(off, off + len));
      off += len;
      return a;
    };
    const readU16 = (n) => {
      const len = n * 2;
      const a = (off & 1) === 0 ? new Uint16Array(buffer, off, n) : new Uint16Array(buffer.slice(off, off + len));
      off += len;
      return a;
    };
    const readU8 = (n) => { const a = new Uint8Array(buffer, off, n); off += n; return a; };

    const nodeLonI16 = readI16(nNodes);
    const nodeLatI16 = readI16(nNodes);
    const nodeDistLandKm = readU16(nNodes);
    const nodeSinkEligible = readU8(nNodes);

    const edgeU = readU16(nEdges);
    const edgeV = readU16(nEdges);
    const edgeLenNm10 = readU16(nEdges);
    const edgeDLon1 = readI16(nEdges);
    const edgeDLat1 = readI16(nEdges);
    const edgeDLon2 = readI16(nEdges);
    const edgeDLat2 = readI16(nEdges);
    const edgeAnc1 = readI16(nEdges);
    const edgeAnc2 = readI16(nEdges);
    const edgeStraitId = readI16(nEdges);
    const edgeFlags = readU8(nEdges);
    const landBitmask = readU8((bmW * bmH) >> 3);

    const nodeLon = new Float32Array(nNodes);
    const nodeLat = new Float32Array(nNodes);
    const nodeX = new Float32Array(nNodes);
    const nodeY = new Float32Array(nNodes);
    const nodeZ = new Float32Array(nNodes);
    for (let i = 0; i < nNodes; i++) {
      const lo = nodeLonI16[i] * 0.01;
      const la = nodeLatI16[i] * 0.01;
      nodeLon[i] = lo;
      nodeLat[i] = la;
      const v = lonLatToXYZ(lo, la);
      nodeX[i] = v[0];
      nodeY[i] = v[1];
      nodeZ[i] = v[2];
    }

    // Build flat CSR adjacency for fast BFS/contraction
    const deg = new Int32Array(nNodes);
    for (let e = 0; e < nEdges; e++) {
      deg[edgeU[e]]++;
      deg[edgeV[e]]++;
    }
    const adjHead = new Int32Array(nNodes + 1);
    for (let i = 0; i < nNodes; i++) adjHead[i + 1] = adjHead[i] + deg[i];
    const adjNbr = new Int32Array(nEdges * 2);
    const adjEdge = new Int32Array(nEdges * 2);
    const cur = adjHead.slice();
    for (let e = 0; e < nEdges; e++) {
      const u = edgeU[e], v = edgeV[e];
      const pu = cur[u]++;
      adjNbr[pu] = v;
      adjEdge[pu] = e;
      const pv = cur[v]++;
      adjNbr[pv] = u;
      adjEdge[pv] = e;
    }

    // Build 2-degree spatial grid of ocean nodes for O(1) nearest-Voronoi-cell lookup during topology-safe line tightening
    const GRID_W = 180;
    const GRID_H = 90;
    const gCounts = new Int32Array(GRID_W * GRID_H);
    const cellOf = new Int32Array(nNodes);
    for (let i = 0; i < nNodes; i++) {
      const gx = Math.max(0, Math.min(GRID_W - 1, Math.floor((nodeLon[i] + 180) * 0.5)));
      const gy = Math.max(0, Math.min(GRID_H - 1, Math.floor((90 - nodeLat[i]) * 0.5)));
      const cid = gy * GRID_W + gx;
      cellOf[i] = cid;
      gCounts[cid]++;
    }
    const gridHead = new Int32Array(GRID_W * GRID_H + 1);
    for (let c = 0; c < GRID_W * GRID_H; c++) gridHead[c + 1] = gridHead[c] + gCounts[c];
    const gridNodes = new Int32Array(nNodes);
    const gCur = gridHead.slice();
    for (let i = 0; i < nNodes; i++) {
      gridNodes[gCur[cellOf[i]]++] = i;
    }

    G = {
      nNodes, nEdges, bmW, bmH,
      nodeLon, nodeLat, nodeX, nodeY, nodeZ,
      nodeDistLandKm, nodeSinkEligible,
      edgeU, edgeV, edgeLenNm10,
      edgeDLon1, edgeDLat1, edgeDLon2, edgeDLat2,
      edgeAnc1, edgeAnc2, edgeStraitId, edgeFlags,
      landBitmask,
      adjHead, adjNbr, adjEdge,
      GRID_W, GRID_H, gridHead, gridNodes,
    };
  }

  function nearestOceanNode(lon, lat) {
    let lo = lon;
    while (lo < -180) lo += 360;
    while (lo >= 180) lo -= 360;
    const v = lonLatToXYZ(lo, lat);
    const vx = v[0], vy = v[1], vz = v[2];
    const gx0 = Math.max(0, Math.min(G.GRID_W - 1, Math.floor((lo + 180) * 0.5)));
    const gy0 = Math.max(0, Math.min(G.GRID_H - 1, Math.floor((90 - lat) * 0.5)));
    const dxSpan = Math.abs(lat) > 65 ? 3 : 1;
    let bestNode = -1;
    let bestDot = -2.0;
    const nX = G.nodeX, nY = G.nodeY, nZ = G.nodeZ;
    for (let dy = -1; dy <= 1; dy++) {
      const gy = gy0 + dy;
      if (gy < 0 || gy >= G.GRID_H) continue;
      for (let dx = -dxSpan; dx <= dxSpan; dx++) {
        const gx = (gx0 + dx + G.GRID_W) % G.GRID_W;
        const cid = gy * G.GRID_W + gx;
        const h0 = G.gridHead[cid], h1 = G.gridHead[cid + 1];
        for (let p = h0; p < h1; p++) {
          const u = G.gridNodes[p];
          const d = vx * nX[u] + vy * nY[u] + vz * nZ[u];
          if (d > bestDot) {
            bestDot = d;
            bestNode = u;
          }
        }
      }
    }
    return bestNode;
  }

  function isLandPoint(lon, lat) {
    let lo = lon;
    while (lo < -180) lo += 360;
    while (lo >= 180) lo -= 360;
    const ix = Math.max(0, Math.min(G.bmW - 1, Math.floor((lo + 180) / 360 * G.bmW)));
    const iy = Math.max(0, Math.min(G.bmH - 1, Math.floor((90 - lat) / 180 * G.bmH)));
    const bitIdx = iy * G.bmW + ix;
    return ((G.landBitmask[bitIdx >> 3] >> (7 - (bitIdx & 7))) & 1) === 1;
  }

  function collectClusters(countryIndices, includeOverseas) {
    const out = [];
    for (let i = 0; i < countryIndices.length; i++) {
      const idx = countryIndices[i];
      const cm = COUNTRY_CLUSTERS_MAIN[idx];
      for (let k = 0; k < cm.length; k++) out.push(cm[k]);
      if (includeOverseas) {
        const co = COUNTRY_CLUSTERS_OVER[idx];
        for (let k = 0; k < co.length; k++) out.push(co[k]);
      }
    }
    return out;
  }

  function computeNodeDistKm(clusters, maxNeededKm) {
    const n = G.nNodes;
    const dist = new Float32Array(n);
    dist.fill(99999);
    if (!clusters || clusters.length === 0) return dist;

    const maxRad = (maxNeededKm + 150) / EARTH_R_KM;
    const nX = G.nodeX, nY = G.nodeY, nZ = G.nodeZ;

    // Precompute cosine cutoff per cluster
    const cCount = clusters.length;
    const cosCut = new Float32Array(cCount);
    for (let c = 0; c < cCount; c++) {
      const ang = clusters[c].maxAng + maxRad;
      cosCut[c] = ang >= Math.PI ? -1.1 : Math.cos(ang);
    }

    for (let u = 0; u < n; u++) {
      const ux = nX[u], uy = nY[u], uz = nZ[u];
      let bestDot = -2.0;
      for (let c = 0; c < cCount; c++) {
        const cl = clusters[c];
        const cd = ux * cl.cx + uy * cl.cy + uz * cl.cz;
        if (cd < cosCut[c]) continue;
        // Tighter prune using current bestDot
        if (bestDot > -1.5) {
          const curAng = Math.acos(Math.min(1, bestDot));
          const minPossibleAng = Math.acos(Math.max(-1, Math.min(1, cd))) - cl.maxAng;
          if (minPossibleAng >= curAng) continue;
        }
        const xyz = cl.xyz;
        const cnt = cl.count;
        for (let k = 0; k < cnt; k++) {
          const j = k * 3;
          const d = ux * xyz[j] + uy * xyz[j + 1] + uz * xyz[j + 2];
          if (d > bestDot) bestDot = d;
        }
      }
      if (bestDot > -1.5) {
        dist[u] = EARTH_R_KM * Math.acos(Math.max(-1, Math.min(1, bestDot)));
      }
    }
    return dist;
  }

  function pointDistToClustersKm(lon, lat, clusters) {
    if (!clusters || clusters.length === 0) return 99999;
    const v = lonLatToXYZ(lon, lat);
    const vx = v[0], vy = v[1], vz = v[2];
    let bestDot = -2.0;
    for (let c = 0; c < clusters.length; c++) {
      const cl = clusters[c];
      const cd = vx * cl.cx + vy * cl.cy + vz * cl.cz;
      if (bestDot > -1.5) {
        const curAng = Math.acos(Math.min(1, bestDot));
        const minAng = Math.acos(Math.max(-1, Math.min(1, cd))) - cl.maxAng;
        if (minAng >= curAng) continue;
      }
      const xyz = cl.xyz;
      for (let k = 0; k < cl.count; k++) {
        const j = k * 3;
        const d = vx * xyz[j] + vy * xyz[j + 1] + vz * xyz[j + 2];
        if (d > bestDot) bestDot = d;
      }
    }
    return bestDot > -1.5 ? EARTH_R_KM * Math.acos(Math.max(-1, Math.min(1, bestDot))) : 99999;
  }

  function findNearestValidAnchor(lon, lat, forbiddenSet, includeOverseas, preferredCidx, maxKm) {
    const v = lonLatToXYZ(lon, lat);
    const vx = v[0], vy = v[1], vz = v[2];
    let bestDot = -2.0;
    let bestCidx = -1;
    let bestLon = lon, bestLat = lat;

    const searchCountry = (cidx) => {
      if (cidx < 0 || forbiddenSet.has(cidx)) return;
      const list = includeOverseas
        ? COUNTRY_CLUSTERS_MAIN[cidx].concat(COUNTRY_CLUSTERS_OVER[cidx])
        : COUNTRY_CLUSTERS_MAIN[cidx];
      for (let c = 0; c < list.length; c++) {
        const cl = list[c];
        const cd = vx * cl.cx + vy * cl.cy + vz * cl.cz;
        if (bestDot > -1.5) {
          const curAng = Math.acos(Math.min(1, bestDot));
          if (Math.acos(Math.max(-1, Math.min(1, cd))) - cl.maxAng >= curAng) continue;
        }
        const xyz = cl.xyz;
        const ll = cl.ll;
        for (let k = 0; k < cl.count; k++) {
          const j = k * 3;
          const d = vx * xyz[j] + vy * xyz[j + 1] + vz * xyz[j + 2];
          if (d > bestDot) {
            bestDot = d;
            bestCidx = cidx;
            bestLon = ll[k * 2];
            bestLat = ll[k * 2 + 1];
          }
        }
      }
    };

    if (preferredCidx >= 0 && !forbiddenSet.has(preferredCidx)) {
      searchCountry(preferredCidx);
      const km = bestDot > -1.5 ? EARTH_R_KM * Math.acos(Math.min(1, bestDot)) : 99999;
      if (km <= 65) {
        return { cidx: bestCidx, coords: [Number(bestLon.toFixed(2)), Number(bestLat.toFixed(2))], distKm: km };
      }
    }

    for (let i = 0; i < META.countries.length; i++) {
      searchCountry(i);
    }
    const km = bestDot > -1.5 ? EARTH_R_KM * Math.acos(Math.min(1, bestDot)) : 99999;
    if (bestCidx >= 0 && km <= maxKm) {
      return { cidx: bestCidx, coords: [Number(bestLon.toFixed(2)), Number(bestLat.toFixed(2))], distKm: km };
    }
    return null;
  }

  // Dinic Max-Flow with flat TypedArrays
  function runDinic(numV, src, snk, edgeFrom, edgeTo, edgeCap, edgeCount) {
    const totalHalf = edgeCount * 2;
    const head = new Int32Array(numV).fill(-1);
    const to = new Int32Array(totalHalf);
    const cap = new Int32Array(totalHalf);
    const next = new Int32Array(totalHalf);

    let ptr = 0;
    for (let i = 0; i < edgeCount; i++) {
      const u = edgeFrom[i], v = edgeTo[i], c = edgeCap[i];
      to[ptr] = v; cap[ptr] = c; next[ptr] = head[u]; head[u] = ptr++;
      to[ptr] = u; cap[ptr] = c; next[ptr] = head[v]; head[v] = ptr++;
    }

    const level = new Int32Array(numV);
    const iter = new Int32Array(numV);
    const queue = new Int32Array(numV);

    function bfs() {
      level.fill(-1);
      level[src] = 0;
      let qh = 0, qt = 0;
      queue[qt++] = src;
      while (qh < qt) {
        const u = queue[qh++];
        const lu = level[u] + 1;
        for (let e = head[u]; e !== -1; e = next[e]) {
          if (cap[e] > 0) {
            const v = to[e];
            if (level[v] === -1) {
              level[v] = lu;
              if (v === snk) return true;
              queue[qt++] = v;
            }
          }
        }
      }
      return level[snk] !== -1;
    }

    // Iterative DFS stack to avoid JS call-stack overflow on deep planar graphs
    const stackNode = new Int32Array(numV + 4);
    const stackEdge = new Int32Array(numV + 4);
    const stackFlow = new Int32Array(numV + 4);

    function dfsPush() {
      let totalPushed = 0;
      while (true) {
        let top = 0;
        stackNode[0] = src;
        stackEdge[0] = -1;
        stackFlow[0] = INF_CAP;

        let foundPath = false;
        while (top >= 0) {
          const u = stackNode[top];
          if (u === snk) {
            const pushed = stackFlow[top];
            totalPushed += pushed;
            for (let k = top; k > 0; k--) {
              const e = stackEdge[k];
              cap[e] -= pushed;
              cap[e ^ 1] += pushed;
            }
            foundPath = true;
            break;
          }
          let e = iter[u];
          let advanced = false;
          while (e !== -1) {
            if (cap[e] > 0) {
              const v = to[e];
              if (level[v] === level[u] + 1) {
                iter[u] = e;
                top++;
                stackNode[top] = v;
                stackEdge[top] = e;
                stackFlow[top] = Math.min(stackFlow[top - 1], cap[e]);
                advanced = true;
                break;
              }
            }
            e = next[e];
          }
          if (!advanced) {
            iter[u] = -1;
            level[u] = -1; // dead-end prune
            top--;
          }
        }
        if (!foundPath) break;
      }
      return totalPushed;
    }

    let maxFlow = 0;
    while (bfs()) {
      iter.set(head);
      const pushed = dfsPush();
      if (pushed === 0) break;
      maxFlow += pushed;
    }

    // Extract S-side of min-cut via residual BFS
    const inS = new Uint8Array(numV);
    inS[src] = 1;
    let qh = 0, qt = 0;
    queue[qt++] = src;
    while (qh < qt) {
      const u = queue[qh++];
      for (let e = head[u]; e !== -1; e = next[e]) {
        if (cap[e] > 0) {
          const v = to[e];
          if (!inS[v]) {
            inS[v] = 1;
            queue[qt++] = v;
          }
        }
      }
    }
    return { maxFlow, inS };
  }

  function regionName(lon, lat) {
    if (lat >= 66) return "Arctic Ocean";
    if (lat <= -55) return "Southern Ocean";
    if (lon >= -75 && lon <= 10) {
      if (lat >= 15) return "North Atlantic";
      return "South Atlantic";
    }
    if (lon > 20 && lon <= 115 && lat < 30) return "Indian Ocean";
    if (lon > 105 && lon <= 165 && lat >= 0 && lat < 45) return "Western Pacific";
    if (lon > 140 || lon < -115) {
      if (lat >= 0) return "North Pacific";
      return "South Pacific";
    }
    if (lon >= -100 && lon < -60 && lat >= 8 && lat <= 32) return "Caribbean";
    return "Open Ocean";
  }

  function pointToSegmentDistKm(p, a, b) {
    // Spherical cross-track approximation (accurate for short segments)
    const dAB = haversineKm(a[0], a[1], b[0], b[1]);
    if (dAB < 1e-3) return haversineKm(p[0], p[1], a[0], a[1]);
    // Project onto geodesic via 3D unit vectors
    const va = lonLatToXYZ(a[0], a[1]);
    const vb = lonLatToXYZ(b[0], b[1]);
    const vp = lonLatToXYZ(p[0], p[1]);
    const nx = va[1] * vb[2] - va[2] * vb[1];
    const ny = va[2] * vb[0] - va[0] * vb[2];
    const nz = va[0] * vb[1] - va[1] * vb[0];
    const nn = Math.hypot(nx, ny, nz);
    if (nn < 1e-9) return haversineKm(p[0], p[1], a[0], a[1]);
    const xtd = Math.abs(Math.asin(Math.max(-1, Math.min(1, (vp[0] * nx + vp[1] * ny + vp[2] * nz) / nn)))) * EARTH_R_KM;
    return xtd;
  }

  function rdpSphericalSafe(pts, tolKm, mrbmTargetKm, targetClusters, isStrictInteriorS) {
    if (pts.length <= 2) return pts;
    let maxD = -1;
    let idx = 0;
    const first = pts[0], last = pts[pts.length - 1];
    for (let i = 1; i < pts.length - 1; i++) {
      const d = pointToSegmentDistKm(pts[i], first, last);
      if (d > maxD) { maxD = d; idx = i; }
    }
    const canCollapse =
      maxD <= tolKm &&
      geodesicArcClear(first, last, mrbmTargetKm, targetClusters, isStrictInteriorS, true);
    if (!canCollapse) {
      const left = rdpSphericalSafe(pts.slice(0, idx + 1), tolKm, mrbmTargetKm, targetClusters, isStrictInteriorS);
      const right = rdpSphericalSafe(pts.slice(idx), tolKm, mrbmTargetKm, targetClusters, isStrictInteriorS);
      return left.slice(0, -1).concat(right);
    }
    return [first, last];
  }

  function geodesicArcClear(pA, pB, mrbmTargetKm, targetClusters, isStrictInteriorS, strictLand) {
    const distKm = haversineKm(pA[0], pA[1], pB[0], pB[1]);
    if (distKm < 12) return true;
    // Fine 8 km sampling (no premature 80-step cap) so narrow islands/peninsulas can never be stepped over
    const steps = Math.max(4, Math.min(480, Math.ceil(distKm / 8)));
    for (let s = 1; s < steps; s++) {
      const t = s / steps;
      const dFromEnd = Math.min(t, 1 - t) * distKm;
      const pt = slerpLonLat(pA[0], pA[1], pB[0], pB[1], t);
      if (strictLand && dFromEnd > 11 && isLandPoint(pt[0], pt[1])) {
        return false;
      }
      // Homotopy check: never allow a shortcut to slice through strict interior Target-contained waters
      // (prevents jumping over Target islands like the Falklands or slicing across Gulf of St. Lawrence / Hecate Strait)
      if (isStrictInteriorS && dFromEnd > 18) {
        const uNear = nearestOceanNode(pt[0], pt[1]);
        if (uNear >= 0 && isStrictInteriorS[uNear] === 1) {
          return false;
        }
      }
      if (mrbmTargetKm > 0 && dFromEnd > 16) {
        const dt = pointDistToClustersKm(pt[0], pt[1], targetClusters);
        if (dt < mrbmTargetKm - 24) return false;
      }
    }
    return true;
  }

  function tightenChain(rawPts, isLoop, mrbmTargetKm, targetClusters, isStrictInteriorS) {
    if (rawPts.length <= 2) return rawPts;

    // 1. Homotopy-preserving greedy spherical string-pulling
    let pts = rawPts;
    if (!isLoop) {
      const pulled = [pts[0]];
      let i = 0;
      const n = pts.length;
      while (i < n - 1) {
        let bestJ = i + 1;
        for (let j = n - 1; j > i + 1; j--) {
          if (geodesicArcClear(pts[i], pts[j], mrbmTargetKm, targetClusters, isStrictInteriorS, true)) {
            bestJ = j;
            break;
          }
        }
        pulled.push(pts[bestJ]);
        i = bestJ;
      }
      pts = pulled;
    }

    // 2. Topology-safe smoothing for curved standoff / coastal-wrapping cordons
    if (pts.length >= 4) {
      let cur = pts;
      for (let pass = 0; pass < 3; pass++) {
        const next = [];
        const len = cur.length;
        if (!isLoop) next.push(cur[0]);
        for (let k = isLoop ? 0 : 1; k < (isLoop ? len : len - 1); k++) {
          const prevP = cur[(k - 1 + len) % len];
          const currP = cur[k];
          const nextP = cur[(k + 1) % len];
          const m1 = slerpLonLat(prevP[0], prevP[1], currP[0], currP[1], 0.5);
          const m2 = slerpLonLat(currP[0], currP[1], nextP[0], nextP[1], 0.5);
          const sm = slerpLonLat(m1[0], m1[1], m2[0], m2[1], 0.5);
          // Validate BOTH adjacent arcs (prev->sm and sm->next) so smoothing can NEVER pull a segment onto land or across islands
          let valid = !isLandPoint(sm[0], sm[1]);
          if (valid && isStrictInteriorS) {
            const uSm = nearestOceanNode(sm[0], sm[1]);
            if (uSm >= 0 && isStrictInteriorS[uSm] === 1) valid = false;
          }
          if (valid && mrbmTargetKm > 0) {
            if (pointDistToClustersKm(sm[0], sm[1], targetClusters) < mrbmTargetKm - 28) {
              valid = false;
            }
          }
          if (valid) {
            valid =
              geodesicArcClear(prevP, sm, mrbmTargetKm, targetClusters, isStrictInteriorS, true) &&
              geodesicArcClear(sm, nextP, mrbmTargetKm, targetClusters, isStrictInteriorS, true);
          }
          next.push(valid ? sm : currP);
        }
        if (!isLoop) next.push(cur[len - 1]);
        cur = next;
      }
      pts = isLoop
        ? cur
        : rdpSphericalSafe(cur, 8.0, mrbmTargetKm, targetClusters, isStrictInteriorS);
    }

    return pts.map((p) => [Number(p[0].toFixed(2)), Number(p[1].toFixed(2))]);
  }

  function polylineLengthNm(pts, isLoop) {
    let sum = 0;
    for (let i = 1; i < pts.length; i++) {
      sum += haversineNm(pts[i - 1][0], pts[i - 1][1], pts[i][0], pts[i][1]);
    }
    if (isLoop && pts.length > 2) {
      sum += haversineNm(pts[pts.length - 1][0], pts[pts.length - 1][1], pts[0][0], pts[0][1]);
    }
    return sum;
  }

  function stitchCutEdges(cutEdgeIndices) {
    // Stitch Voronoi dual segments into contiguous chains via spatial vertex hashing (0.04 deg)
    const buckets = new Map();
    const segs = [];
    for (let i = 0; i < cutEdgeIndices.length; i++) {
      const e = cutEdgeIndices[i];
      const p1 = [G.edgeDLon1[e] * 0.01, G.edgeDLat1[e] * 0.01];
      const p2 = [G.edgeDLon2[e] * 0.01, G.edgeDLat2[e] * 0.01];
      const xyz1 = lonLatToXYZ(p1[0], p1[1]);
      const xyz2 = lonLatToXYZ(p2[0], p2[1]);
      const segIdx = segs.length;
      segs.push({
        e, p1, p2, xyz1, xyz2,
        anc1: G.edgeAnc1[e],
        anc2: G.edgeAnc2[e],
        straitId: G.edgeStraitId[e],
        flags: G.edgeFlags[e],
        lenNm: G.edgeLenNm10[e] * 0.1,
        used: false,
      });
      const addKey = (p, v, endId) => {
        const kx = Math.round(v[0] * 140);
        const ky = Math.round(v[1] * 140);
        const kz = Math.round(v[2] * 140);
        const key = kx + "," + ky + "," + kz;
        let arr = buckets.get(key);
        if (!arr) { arr = []; buckets.set(key, arr); }
        arr.push({ segIdx, endId, p });
      };
      addKey(p1, xyz1, 0);
      addKey(p2, xyz2, 1);
    }

    function findMatchingSeg(pt, currentSegIdx) {
      const v = lonLatToXYZ(pt[0], pt[1]);
      const kx = Math.round(v[0] * 140);
      const ky = Math.round(v[1] * 140);
      const kz = Math.round(v[2] * 140);
      let best = null;
      let bestD = 42.0; // km stitch tolerance on S^2 (isotropic at poles & antimeridian)
      for (let dx = -1; dx <= 1; dx++) {
        for (let dy = -1; dy <= 1; dy++) {
          for (let dz = -1; dz <= 1; dz++) {
            const arr = buckets.get((kx + dx) + "," + (ky + dy) + "," + (kz + dz));
            if (!arr) continue;
            for (let i = 0; i < arr.length; i++) {
              const item = arr[i];
              if (item.segIdx === currentSegIdx || segs[item.segIdx].used) continue;
              const d = haversineKm(pt[0], pt[1], item.p[0], item.p[1]);
              if (d < bestD) {
                bestD = d;
                best = item;
              }
            }
          }
        }
      }
      return best;
    }

    const chains = [];
    // Emit explicit strait portals directly as clean single-span chains first
    for (let i = 0; i < segs.length; i++) {
      const s = segs[i];
      if ((s.flags & 4) !== 0 && s.straitId >= 0) {
        s.used = true;
        chains.push({
          pts: [s.p1, s.p2],
          ancStart: s.anc1,
          ancEnd: s.anc2,
          straitId: s.straitId,
          explicitLenNm: s.lenNm,
          edgeIndices: [s.e],
          isLoop: false,
        });
      }
    }

    // Stitch remaining Voronoi dual segments
    for (let i = 0; i < segs.length; i++) {
      if (segs[i].used) continue;
      segs[i].used = true;
      const pts = [segs[i].p1, segs[i].p2];
      let ancStart = segs[i].anc1;
      let ancEnd = segs[i].anc2;
      const edgeIndices = [segs[i].e];

      // Extend forward
      while (true) {
        const tip = pts[pts.length - 1];
        const m = findMatchingSeg(tip, -1);
        if (!m) break;
        const ns = segs[m.segIdx];
        ns.used = true;
        edgeIndices.push(ns.e);
        if (m.endId === 0) {
          pts.push(ns.p2);
          ancEnd = ns.anc2;
        } else {
          pts.push(ns.p1);
          ancEnd = ns.anc1;
        }
      }

      // Extend backward
      while (true) {
        const head = pts[0];
        const m = findMatchingSeg(head, -1);
        if (!m) break;
        const ns = segs[m.segIdx];
        ns.used = true;
        edgeIndices.unshift(ns.e);
        if (m.endId === 0) {
          pts.unshift(ns.p2);
          ancStart = ns.anc2;
        } else {
          pts.unshift(ns.p1);
          ancStart = ns.anc1;
        }
      }

      const endGapKm = haversineKm(pts[0][0], pts[0][1], pts[pts.length - 1][0], pts[pts.length - 1][1]);
      const isLoop = pts.length >= 6 && endGapKm < 90 && ancStart < 0 && ancEnd < 0;

      chains.push({
        pts,
        ancStart,
        ancEnd,
        straitId: -1,
        explicitLenNm: -1,
        edgeIndices,
        isLoop,
      });
    }
    return chains;
  }

  function solveScenario(req) {
    const t0 = performance.now();
    const {
      targets = [],
      targetAllies = [],
      blockaders = [],
      mrbmTargetKm = 0,
      mrbmBlockaderKm = 0,
      containmentDomain = "all_domain",
      extendMrbmToAllies = false,
      neutralPolicy = "permissive",
      hardenedChokepoints = false,
      includeOverseas = false,
    } = req;

    const targetSet = new Set();
    const allySet = new Set();
    const blockSet = new Set();

    const addRole = (isoList, set) => {
      for (const iso of isoList) {
        if (ISO_TO_IDX[iso] !== undefined) set.add(ISO_TO_IDX[iso]);
      }
    };
    addRole(targets, targetSet);
    addRole(targetAllies, allySet);
    addRole(blockaders, blockSet);

    // If includeOverseas, auto-attach child overseas features whose sovereign is painted (unless explicitly overridden)
    if (includeOverseas) {
      for (let i = 0; i < META.countries.length; i++) {
        const c = META.countries[i];
        if (!c.ov) continue;
        if (targetSet.has(i) || allySet.has(i) || blockSet.has(i)) continue;
        const sovIdx = ISO_TO_IDX[c.sov];
        if (sovIdx === undefined) continue;
        if (targetSet.has(sovIdx)) targetSet.add(i);
        else if (allySet.has(sovIdx)) allySet.add(i);
        else if (blockSet.has(sovIdx)) blockSet.add(i);
      }
    }

    const forbiddenAnchorSet = new Set([...targetSet, ...allySet]);

    // Identify Source ocean nodes (Target coastlines)
    const isTargetCoast = new Uint8Array(G.nNodes);
    let sourceCount = 0;
    for (const cidx of targetSet) {
      const c = META.countries[cidx];
      for (let k = 0; k < c.cm.length; k++) {
        const u = c.cm[k];
        if (!isTargetCoast[u]) { isTargetCoast[u] = 1; sourceCount++; }
      }
      if (includeOverseas) {
        for (let k = 0; k < c.co.length; k++) {
          const u = c.co[k];
          if (!isTargetCoast[u]) { isTargetCoast[u] = 1; sourceCount++; }
        }
      }
    }

    // Empty or Landlocked target shortcut
    if (targetSet.size === 0 || sourceCount === 0) {
      return {
        isLandlocked: targetSet.size > 0 && sourceCount === 0,
        isEmpty: targetSet.size === 0,
        solveMs: Math.round(performance.now() - t0),
        totals_nm: {
          naval_total_nm: 0,
          naval_chokepoint_nm: 0,
          naval_open_ocean_cordon_nm: 0,
          land_denied_coverage_nm: 0,
        },
        gaps: [],
        deniedSegments: [],
      };
    }

    // Target Ally coastline nodes (never anchor barriers here)
    const isAllyCoast = new Uint8Array(G.nNodes);
    for (const cidx of allySet) {
      const c = META.countries[cidx];
      for (let k = 0; k < c.cm.length; k++) isAllyCoast[c.cm[k]] = 1;
      if (includeOverseas) {
        for (let k = 0; k < c.co.length; k++) isAllyCoast[c.co[k]] = 1;
      }
    }

    // Compute/retrieve cached Target MRBM distance field
    const targetMrbmIndices = Array.from(targetSet);
    if (extendMrbmToAllies && allySet.size > 0) {
      for (const a of allySet) targetMrbmIndices.push(a);
    }
    targetMrbmIndices.sort((a, b) => a - b);
    const tKey = targetMrbmIndices.join(",") + "|" + (includeOverseas ? "1" : "0");
    const targetClusters = collectClusters(targetMrbmIndices, includeOverseas);
    if (tKey !== cacheTargetKey || !cacheTargetDist) {
      cacheTargetDist = computeNodeDistKm(targetClusters, 7600);
      cacheTargetKey = tKey;
    }
    const distTarget = cacheTargetDist;

    // Compute/retrieve cached Blockader MRBM distance field (only active in Surface Denial)
    const surfaceDenialActive =
      containmentDomain === "surface_denial" && blockSet.size > 0 && mrbmBlockaderKm > 0;
    let distBlock = null;
    let blockClusters = [];
    if (surfaceDenialActive) {
      const blockIndices = Array.from(blockSet).sort((a, b) => a - b);
      const bKey = blockIndices.join(",") + "|" + (includeOverseas ? "1" : "0");
      blockClusters = collectClusters(blockIndices, includeOverseas);
      if (bKey !== cacheBlockKey || !cacheBlockDist) {
        cacheBlockDist = computeNodeDistKm(blockClusters, 3500);
        cacheBlockKey = bKey;
      }
      distBlock = cacheBlockDist;
    }

    // Classify every undirected ocean edge
    // edgeMode: 0 = INF (cannot cut), 1 = NAVAL, 2 = LAND_DENIED, 3 = CONTESTED_DENIED
    const nE = G.nEdges;
    const edgeMode = new Uint8Array(nE);
    const strictNeutral = allySet.size > 0 && neutralPolicy === "strict_12nm";

    for (let e = 0; e < nE; e++) {
      const u = G.edgeU[e];
      const v = G.edgeV[e];
      const flags = G.edgeFlags[e];
      const anc1 = G.edgeAnc1[e];
      const anc2 = G.edgeAnc2[e];

      const inTargetZone =
        mrbmTargetKm > 0 && Math.min(distTarget[u], distTarget[v]) <= mrbmTargetKm;
      const inBlockZone =
        surfaceDenialActive && 0.5 * (distBlock[u] + distBlock[v]) <= mrbmBlockaderKm;

      // Never anchor an explicit strait portal on Target or Target Ally coastlines
      const portalTouchesTargetOrAlly =
        (flags & 4) !== 0 &&
        ((anc1 >= 0 && forbiddenAnchorSet.has(anc1)) || (anc2 >= 0 && forbiddenAnchorSet.has(anc2))) &&
        (isTargetCoast[u] || isTargetCoast[v] || isAllyCoast[u] || isAllyCoast[v]);

      // In Surface Denial, Blockader missile envelope (including Contested overlap!) denies water at 0 naval nm
      if (inBlockZone) {
        edgeMode[e] = inTargetZone ? 3 : 2;
        continue;
      }

      // Target or Target Ally coastal ribbon stays un-cuttable so barriers never anchor inside Target/Ally shore
      if ((isTargetCoast[u] && isTargetCoast[v]) || (isAllyCoast[u] && isAllyCoast[v])) {
        edgeMode[e] = 0;
        continue;
      }

      // Hardened Chokepoint Exception: natural straits < 30 km wide stay holdable inside Target MRBM
      const isHardened = hardenedChokepoints && (flags & 1) !== 0 && !portalTouchesTargetOrAlly;

      // Strict 12 nm Neutral Coastline Policy: narrow neutral-bordered straits < 24 nm cannot be closed
      const isStrictNeutralBlocked =
        strictNeutral &&
        (flags & 2) !== 0 &&
        !(anc1 >= 0 && blockSet.has(anc1)) &&
        !(anc2 >= 0 && blockSet.has(anc2));

      if (isStrictNeutralBlocked || (inTargetZone && !isHardened)) {
        edgeMode[e] = 0;
      } else {
        edgeMode[e] = 1;
      }
    }

    // Step 1: Contract all ocean nodes reachable from Target coastlines via INF (mode 0) edges into Super-Source S
    const nodeState = new Int8Array(G.nNodes); // 1 = contracted S, 2 = contracted T, 0 = active
    const bfsQ = new Int32Array(G.nNodes);
    let qh = 0, qt = 0;
    for (let u = 0; u < G.nNodes; u++) {
      if (isTargetCoast[u]) {
        nodeState[u] = 1;
        bfsQ[qt++] = u;
      }
    }
    while (qh < qt) {
      const u = bfsQ[qh++];
      const h0 = G.adjHead[u], h1 = G.adjHead[u + 1];
      for (let p = h0; p < h1; p++) {
        const e = G.adjEdge[p];
        if (edgeMode[e] === 0) {
          const v = G.adjNbr[p];
          if (nodeState[v] === 0) {
            nodeState[v] = 1;
            bfsQ[qt++] = v;
          }
        }
      }
    }

    // Step 2: Mark Open-Ocean Sink T nodes
    // - Exclude BOTH polar oceans (Arctic lat >= 65 handled in nodeSinkEligible, Southern Ocean lat <= -40)
    // - Give basin-scale clearance outside Target MRBM so min-cut can jump across regional basins
    //   to shorter continental chokepoints (e.g. Brazil-W.Africa + Drake Passage + Sri Lanka/Australia-Antarctica)
    //   instead of being forced to hug an expanding MRBM bubble, while keeping far sides of major oceans anchored.
    let sinkCount = 0;
    const sinkMargin = Math.max(2400, mrbmTargetKm + 3200);
    for (let u = 0; u < G.nNodes; u++) {
      if (
        nodeState[u] === 0 &&
        G.nodeSinkEligible[u] === 1 &&
        G.nodeLat[u] > -40.0 &&
        distTarget[u] > sinkMargin
      ) {
        nodeState[u] = 2;
        sinkCount++;
      }
    }
    // Fallback if huge global coalition + 3000km MRBM leaves few mid-latitude pelagic sinks
    if (sinkCount < 25) {
      for (let u = 0; u < G.nNodes; u++) {
        if (nodeState[u] === 0 && G.nodeSinkEligible[u] === 1 && distTarget[u] > mrbmTargetKm + 600) {
          nodeState[u] = 2;
          sinkCount++;
        }
      }
    }
    if (sinkCount < 25) {
      for (let u = 0; u < G.nNodes; u++) {
        if (nodeState[u] === 0 && G.nodeDistLandKm[u] > 420 && distTarget[u] > mrbmTargetKm + 40) {
          nodeState[u] = 2;
          sinkCount++;
        }
      }
    }

    if (sinkCount === 0) {
      return {
        isLandlocked: false,
        isEmpty: false,
        solveMs: Math.round(performance.now() - t0),
        totals_nm: {
          naval_total_nm: 0,
          naval_chokepoint_nm: 0,
          naval_open_ocean_cordon_nm: 0,
          land_denied_coverage_nm: 0,
        },
        gaps: [],
        deniedSegments: [],
      };
    }

    // Step 3: Build contracted active graph for Dinic's Algorithm
    // Contracted vertex IDs: 0 = SRC, 1 = SNK, 2..activeN+1 = active ocean nodes
    const nodeToV = new Int32Array(G.nNodes).fill(-1);
    let nextV = 2;
    for (let u = 0; u < G.nNodes; u++) {
      if (nodeState[u] === 1) nodeToV[u] = 0;
      else if (nodeState[u] === 2) nodeToV[u] = 1;
      else nodeToV[u] = nextV++;
    }

    // Collect edges between distinct contracted vertices (merging parallel edges to S or T is fine in Dinic)
    const dFrom = new Int32Array(nE);
    const dTo = new Int32Array(nE);
    const dCap = new Int32Array(nE);
    let dCount = 0;

    for (let e = 0; e < nE; e++) {
      const vu = nodeToV[G.edgeU[e]];
      const vv = nodeToV[G.edgeV[e]];
      if (vu === vv) continue;
      const mode = edgeMode[e];
      let c;
      if (mode === 0) c = INF_CAP;
      else if (mode === 1) c = G.edgeLenNm10[e] * 100;
      else c = Math.max(1, Math.min(4, Math.round(G.edgeLenNm10[e] / 350)));
      dFrom[dCount] = vu;
      dTo[dCount] = vv;
      dCap[dCount] = c;
      dCount++;
    }

    const { inS } = runDinic(nextV, 0, 1, dFrom, dTo, dCap, dCount);

    // Step 4: Extract Cut Edges partitioned into Naval vs Land-Denied
    const navalCutEdges = [];
    const deniedCutEdges = [];
    const deniedNodeTouch = new Uint8Array(G.nNodes);
    const isCutNode = new Uint8Array(G.nNodes);

    for (let e = 0; e < nE; e++) {
      const u = G.edgeU[e], v = G.edgeV[e];
      const su = inS[nodeToV[u]];
      const sv = inS[nodeToV[v]];
      if (su === sv) continue;
      isCutNode[u] = 1;
      isCutNode[v] = 1;
      const mode = edgeMode[e];
      if (mode === 1) {
        navalCutEdges.push(e);
      } else if (mode === 2 || mode === 3) {
        deniedCutEdges.push(e);
        deniedNodeTouch[u] = 1;
        deniedNodeTouch[v] = 1;
      }
    }

    // Strict interior Target-side ocean nodes (in S* and not touching any cut edge)
    // Used by homotopy-preserving line tightening so barriers can never jump across Target islands or slice through Target gulfs
    const isStrictInteriorS = new Uint8Array(G.nNodes);
    for (let u = 0; u < G.nNodes; u++) {
      if (inS[nodeToV[u]] === 1 && !isCutNode[u]) {
        isStrictInteriorS[u] = 1;
      }
    }

    // Step 5: Stitch & Tighten Land-Denied Chains to measure true geodesic land_denied_coverage_nm
    let landDeniedNm = 0;
    const deniedSegments = [];
    if (deniedCutEdges.length > 0) {
      const deniedChains = stitchCutEdges(deniedCutEdges);
      for (const ch of deniedChains) {
        const tight = ch.explicitLenNm > 0
          ? ch.pts
          : tightenChain(ch.pts, ch.isLoop, 0, [], null);
        const lenNm = ch.explicitLenNm > 0 ? ch.explicitLenNm : polylineLengthNm(tight, ch.isLoop);
        if (lenNm >= 0.5) {
          landDeniedNm += lenNm;
          deniedSegments.push(tight);
        }
      }
    }

    // Step 6: Stitch, Anchor-Snap, Tighten, Name & Classify Naval Barrier Chains
    const navalChains = stitchCutEdges(navalCutEdges);
    const gaps = [];

    const roleOf = (cidx) => {
      if (targetSet.has(cidx)) return "target";
      if (allySet.has(cidx)) return "target_ally";
      if (blockSet.has(cidx)) return "blockader";
      return "neutral";
    };

    const primaryBlockaderIso = blockaders.length > 0 ? blockaders[0] : "";
    const primaryBlockaderName =
      primaryBlockaderIso && ISO_TO_IDX[primaryBlockaderIso] !== undefined
        ? META.countries[ISO_TO_IDX[primaryBlockaderIso]].name
        : "Blockader";

    const buildAnchor = (pt, preferredCidx, edgeIdx) => {
      // Check if this endpoint touches the Blockader missile envelope (Surface Denial anchor!)
      if (surfaceDenialActive && edgeIdx >= 0) {
        const u = G.edgeU[edgeIdx], v = G.edgeV[edgeIdx];
        const nearDenied =
          deniedNodeTouch[u] || deniedNodeTouch[v] ||
          Math.abs(pointDistToClustersKm(pt[0], pt[1], blockClusters) - mrbmBlockaderKm) < 95;
        if (nearDenied) {
          // Only label as blockader_envelope if NOT closer to an actual land anchor (< 35 km)
          const landHit = findNearestValidAnchor(pt[0], pt[1], forbiddenAnchorSet, includeOverseas, preferredCidx, 35);
          if (!landHit) {
            return {
              iso3: primaryBlockaderIso || "BLK",
              name: `${primaryBlockaderName} Missile Arc`,
              role: "blockader_envelope",
              coords: [Number(pt[0].toFixed(2)), Number(pt[1].toFixed(2))],
              snapped: false,
            };
          }
        }
      }

      const landHit = findNearestValidAnchor(pt[0], pt[1], forbiddenAnchorSet, includeOverseas, preferredCidx, 125);
      if (landHit) {
        const c = META.countries[landHit.cidx];
        return {
          iso3: c.iso3,
          name: c.name,
          role: roleOf(landHit.cidx),
          coords: landHit.distKm <= 55 ? landHit.coords : [Number(pt[0].toFixed(2)), Number(pt[1].toFixed(2))],
          snapped: landHit.distKm <= 55,
        };
      }

      return {
        iso3: "OCN",
        name: regionName(pt[0], pt[1]),
        role: "open_ocean",
        coords: [Number(pt[0].toFixed(2)), Number(pt[1].toFixed(2))],
        snapped: false,
      };
    };

    for (const ch of navalChains) {
      let pts = ch.pts.slice();
      let anchorA, anchorB;
      let lengthNm;

      if (ch.straitId >= 0 && ch.explicitLenNm > 0) {
        const st = META.straits[ch.straitId];
        const cA = ISO_TO_IDX[st.isoA];
        const cB = ISO_TO_IDX[st.isoB];
        anchorA = {
          iso3: st.isoA,
          name: cA !== undefined ? META.countries[cA].name : st.isoA,
          role: cA !== undefined ? roleOf(cA) : "neutral",
          coords: st.anchorA,
        };
        anchorB = {
          iso3: st.isoB,
          name: cB !== undefined ? META.countries[cB].name : st.isoB,
          role: cB !== undefined ? roleOf(cB) : "neutral",
          coords: st.anchorB,
        };
        pts = [st.anchorA, st.anchorB];
        lengthNm = ch.explicitLenNm;
      } else {
        const firstEdge = ch.edgeIndices[0];
        const lastEdge = ch.edgeIndices[ch.edgeIndices.length - 1];
        anchorA = buildAnchor(pts[0], ch.ancStart, firstEdge);
        anchorB = buildAnchor(pts[pts.length - 1], ch.ancEnd, lastEdge);

        if (!ch.isLoop) {
          if (anchorA.snapped) pts[0] = anchorA.coords;
          if (anchorB.snapped) pts[pts.length - 1] = anchorB.coords;
        }

        pts = tightenChain(pts, ch.isLoop, mrbmTargetKm, targetClusters, isStrictInteriorS);
        if (ch.isLoop && pts.length > 2) {
          pts.push(pts[0]);
        }
        anchorA.coords = pts[0];
        anchorB.coords = pts[pts.length - 1];
        lengthNm = polylineLengthNm(pts, false);
      }

      if (lengthNm < 0.3) continue;
      // Suppress isolated single-cell open-ocean Voronoi seam loops (e.g. tiny <160 nm OCN<->OCN micro-ring)
      if (ch.isLoop && anchorA.role === "open_ocean" && anchorB.role === "open_ocean" && lengthNm < 180) continue;

      // Midpoint for canonical naming & map focus
      const midIdx = Math.floor(pts.length / 2);
      const midPt = pts.length === 2
        ? slerpLonLat(pts[0][0], pts[0][1], pts[1][0], pts[1][1], 0.5)
        : pts[midIdx];

      // Determine canonical label
      let label = "";
      if (ch.straitId >= 0) {
        label = META.straits[ch.straitId].name;
      } else {
        // Match against known wide straits & landmarks if within radius & not a huge open-ocean cordon
        if (lengthNm < 650 && !ch.isLoop) {
          let bestDist = 1e9;
          for (const st of META.straits) {
            const d = haversineKm(midPt[0], midPt[1], st.mid[0], st.mid[1]);
            if (d < Math.max(130, st.widthKm * 0.9) && d < bestDist) {
              bestDist = d;
              label = st.name;
            }
          }
          if (!label) {
            for (const lm of META.landmarks) {
              const d = haversineKm(midPt[0], midPt[1], lm.lon, lm.lat);
              if (d < lm.radKm && d < bestDist) {
                bestDist = d;
                label = lm.name;
              }
            }
          }
        }
        if (!label) {
          if (ch.isLoop || (anchorA.role === "open_ocean" && anchorB.role === "open_ocean")) {
            label = `${regionName(midPt[0], midPt[1])} Cordon`;
          } else if (anchorA.name === anchorB.name) {
            label = `${anchorA.name} (${regionName(midPt[0], midPt[1])} Arc)`;
          } else {
            label = `${anchorA.name} – ${anchorB.name}`;
          }
        }
      }

      // Classify chokepoint_gap vs open_ocean_cordon
      const chordNm = haversineNm(pts[0][0], pts[0][1], pts[pts.length - 1][0], pts[pts.length - 1][1]);
      const isStandoffArc = pts.length >= 4 && lengthNm > 550 && (chordNm < 1 || lengthNm / Math.max(1, chordNm) > 1.15);
      const type = (lengthNm > 1000 || ch.isLoop || isStandoffArc) ? "open_ocean_cordon" : "chokepoint_gap";

      gaps.push({
        gap_id: "",
        label,
        type,
        length_nm: Number(lengthNm.toFixed(1)),
        midpoint: [Number(midPt[0].toFixed(2)), Number(midPt[1].toFixed(2))],
        anchor_a: {
          iso3: anchorA.iso3,
          name: anchorA.name,
          role: anchorA.role,
          coords: anchorA.coords,
        },
        anchor_b: {
          iso3: anchorB.iso3,
          name: anchorB.name,
          role: anchorB.role,
          coords: anchorB.coords,
        },
        geometry: {
          type: "LineString",
          coordinates: pts,
        },
      });
    }

    // Sort longest-to-shortest & assign sequential gap_01, gap_02, ...
    gaps.sort((a, b) => b.length_nm - a.length_nm);
    let chokeNm = 0;
    let cordonNm = 0;
    for (let i = 0; i < gaps.length; i++) {
      gaps[i].gap_id = "gap_" + String(i + 1).padStart(2, "0");
      if (gaps[i].type === "open_ocean_cordon") cordonNm += gaps[i].length_nm;
      else chokeNm += gaps[i].length_nm;
    }

    const totalNavalNm = chokeNm + cordonNm;
    return {
      isLandlocked: false,
      isEmpty: false,
      solveMs: Math.round(performance.now() - t0),
      totals_nm: {
        naval_total_nm: Number(totalNavalNm.toFixed(1)),
        naval_chokepoint_nm: Number(chokeNm.toFixed(1)),
        naval_open_ocean_cordon_nm: Number(cordonNm.toFixed(1)),
        land_denied_coverage_nm: Number(landDeniedNm.toFixed(1)),
      },
      gaps,
      deniedSegments,
    };
  }

  // Support both Web Worker context and inline fallback context
  if (typeof self !== "undefined" && typeof self.postMessage === "function" && typeof window === "undefined") {
    self.onmessage = function (ev) {
      const msg = ev.data;
      if (msg.type === "init") {
        unpackGraph(msg.graphBuffer, msg.meta);
        self.postMessage({ type: "ready" });
      } else if (msg.type === "solve") {
        const result = solveScenario(msg.payload);
        self.postMessage({ type: "result", seq: msg.seq, result });
      }
    };
  } else if (typeof window !== "undefined") {
    window.__MGM_INLINE_SOLVER__ = {
      init: unpackGraph,
      solve: solveScenario,
    };
  }
})();
