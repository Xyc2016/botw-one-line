import * as THREE from './three.module.min.js';

// ===== CONSTANTS =====
const MAP_MIN_X = -6000;
const MAP_MAX_X = 6000;
const MAP_MIN_Z = -5000;
const MAP_MAX_Z = 5000;
const MAP_W = MAP_MAX_X - MAP_MIN_X; // 12000
const MAP_H = MAP_MAX_Z - MAP_MIN_Z; // 10000

const TOTAL_DURATION = 72.0; // synced to soundtrack.wav!
const T_LOCKON_END = 4.5;
const T_3D_END = 15.5;
const T_JOURNEY_END = 56.0;
const T_OVERVIEW_END = 62.5;
const T_FINALE_BANNER_END = 64.8;

const IS_RENDER_MODE = new URLSearchParams(window.location.search).get('render') === '1';

// ===== STATE =====
let routeData = null;
let chests = []; // [x,y,z, cum_dist, cum_climb, cum_rupees, cum_gems, cum_weapons, region, sub, type, drop, rare]
let mapImage = null;
let castleHmCanvas = null;

let playing = !IS_RENDER_MODE;
let speed = 1.0;
let mode = 'director'; // 'director' | '3d' | 'korok' | 'free'
let timeline = 0.0;
let lastFrameTime = performance.now();
let audioEnabled = false;

// 2D Camera
const cam2d = {
  x: -254,
  z: -1060,
  zoom: 0.16,
  targetX: -254,
  targetZ: -1060,
  targetZoom: 0.16,
};

// Drag / Zoom state
let isDragging = false;
let dragStartX = 0;
let dragStartY = 0;
let orbitYaw = 0.62;
let orbitPitch = 0.56;
let orbitDist = 920;

// Speed-ramp lookup table (maps normalized journey time u in [0,1] -> chest progress p in [0,1])
let speedCurve = null;

// ===== DOM REFS =====
const mapCanvas = document.getElementById('mapCanvas');
const ctx = mapCanvas.getContext('2d');
const threeCanvas = document.getElementById('threeCanvas');

const hudTop = document.getElementById('hudTop');
const hudRegion = document.getElementById('hudRegion');
const hudSub = document.getElementById('hudSub');
const hudPhaseBadge = document.getElementById('hudPhaseBadge');
const hudDist = document.getElementById('hudDist');
const hudCount = document.getElementById('hudCount');
const hudProgressFill = document.getElementById('hudProgressFill');
const hudTicks = document.getElementById('hudTicks');

const hud3dBadge = document.getElementById('hud3dBadge');
const hud3dSub = document.getElementById('hud3dSub');
const badge3dName = document.getElementById('badge3dName');
const badge3dCurr = document.getElementById('badge3dCurr');
const badge3dTotal = document.getElementById('badge3dTotal');

const reticleOverlay = document.getElementById('reticleOverlay');
const reticleName = document.getElementById('reticleName');
const finaleBanner = document.getElementById('finaleBanner');

const calloutCard = document.getElementById('calloutCard');
const calloutTag = document.getElementById('calloutTag');
const calloutHeadline = document.getElementById('calloutHeadline');

const telemetryBox = document.getElementById('telemetryBox');
const teleRupees = document.getElementById('teleRupees');
const teleClimb = document.getElementById('teleClimb');
const teleWeapons = document.getElementById('teleWeapons');
const teleDrop = document.getElementById('teleDrop');
const teleAlt = document.getElementById('teleAlt');

const btnPlay = document.getElementById('btnPlay');
const btnReplay = document.getElementById('btnReplay');
const btnAudio = document.getElementById('btnAudio');
const btnSpeed = document.getElementById('btnSpeed');
const btnHudHide = document.getElementById('btnHudHide');
const timelineSlider = document.getElementById('timelineSlider');
const timeLabel = document.getElementById('timeLabel');
const modeButtons = Array.from(document.querySelectorAll('.mode-btn'));
const loadingOverlay = document.getElementById('loadingOverlay');
const loadingStatus = document.getElementById('loadingStatus');
const bgmAudio = document.getElementById('bgmAudio');

// ===== SPEED RAMPING CURVE =====
function buildSpeedCurve(callouts, N) {
  // Assign lower speed weight around 'slow' iconic callouts (Shrine of Resurrection, Hyrule Castle, Eventide, 799m Peak)
  const SAMPLES = 1000;
  const weights = new Float64Array(SAMPLES);
  for (let i = 0; i < SAMPLES; i++) {
    const chestIdx = (i / (SAMPLES - 1)) * N;
    let dtWeight = 1.0;
    // Intimate slow start at Shrine of Resurrection
    if (chestIdx < 28) dtWeight = 2.6;
    for (const co of callouts) {
      if (co.slow && chestIdx >= co.at - 10 && chestIdx <= co.at + co.duration + 10) {
        dtWeight = Math.max(dtWeight, 1.85);
      }
    }
    weights[i] = dtWeight;
  }
  const cumT = new Float64Array(SAMPLES);
  for (let i = 1; i < SAMPLES; i++) {
    cumT[i] = cumT[i - 1] + weights[i];
  }
  const totalT = cumT[SAMPLES - 1];
  for (let i = 0; i < SAMPLES; i++) cumT[i] /= totalT;
  return cumT;
}

function getJourneyProgress(t) {
  if (t <= T_3D_END) return 0;
  if (t >= T_JOURNEY_END) return 1;
  const u = (t - T_3D_END) / (T_JOURNEY_END - T_3D_END);
  if (!speedCurve) return u;
  // Binary search u in speedCurve
  let lo = 0;
  let hi = speedCurve.length - 1;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (speedCurve[mid] < u) lo = mid + 1;
    else hi = mid;
  }
  return lo / (speedCurve.length - 1);
}

// ===== THREE.JS REAL-HEIGHTMAP 3D HYRULE CASTLE =====
let renderer3d = null;
let scene3d = null;
let camera3d = null;
let introTubeGeo = null;
let introNodesMesh = null;
let introDropLinesGeo = null;
let introTotalChests = 0;

function initThreeScene(intro, hmImg) {
  renderer3d = new THREE.WebGLRenderer({
    canvas: threeCanvas,
    antialias: true,
    alpha: false,
    preserveDrawingBuffer: IS_RENDER_MODE,
  });
  renderer3d.setPixelRatio(IS_RENDER_MODE ? 1 : Math.min(window.devicePixelRatio, 2));
  renderer3d.setSize(window.innerWidth, window.innerHeight);
  renderer3d.toneMapping = THREE.ACESFilmicToneMapping;
  renderer3d.toneMappingExposure = 1.12;

  scene3d = new THREE.Scene();
  scene3d.background = new THREE.Color(0xd6dde4);
  scene3d.fog = new THREE.FogExp2(0xd6dde4, 0.00072);

  camera3d = new THREE.PerspectiveCamera(40, window.innerWidth / window.innerHeight, 10, 5000);

  // Sculptural studio lighting (matches Dragonspine photogrammetry look!)
  scene3d.add(new THREE.AmbientLight(0xd4dce6, 0.65));

  const keyLight = new THREE.DirectionalLight(0xffffff, 2.1);
  keyLight.position.set(650, 1100, 550);
  scene3d.add(keyLight);

  const fillLight = new THREE.DirectionalLight(0x8ea4bc, 0.85);
  fillLight.position.set(-700, 450, -650);
  scene3d.add(fillLight);

  // Extract real pixel heights from castle_hm.png
  const grid = intro.grid;
  const tmpCanvas = document.createElement('canvas');
  tmpCanvas.width = grid;
  tmpCanvas.height = grid;
  const tctx = tmpCanvas.getContext('2d');
  tctx.drawImage(hmImg, 0, 0, grid, grid);
  const pxData = tctx.getImageData(0, 0, grid, grid).data;

  const heights = new Float32Array(grid * grid);
  let minY = Infinity, maxY = -Infinity;
  for (let i = 0; i < grid * grid; i++) {
    const g = pxData[i * 4];
    const worldY = g * intro.slopeY + intro.interceptY;
    heights[i] = worldY;
    if (worldY < minY) minY = worldY;
    if (worldY > maxY) maxY = worldY;
  }

  const w = intro.maxX - intro.minX;
  const h = intro.maxZ - intro.minZ;
  const cx = (intro.minX + intro.maxX) * 0.5;
  const cz = (intro.minZ + intro.maxZ) * 0.5;
  const Y_SCALE = 1.85;

  const geo = new THREE.PlaneGeometry(w, h, grid - 1, grid - 1);
  geo.rotateX(-Math.PI / 2);

  const posAttr = geo.attributes.position;
  for (let i = 0; i < posAttr.count; i++) {
    posAttr.setY(i, (heights[i] - minY) * Y_SCALE);
  }
  geo.computeVertexNormals();

  // Photogrammetry-style slope + elevation monochrome shading!
  // Steep cliffs/ramparts = dark charcoal granite; flat ledges/peaks = crisp silver-white
  const normAttr = geo.attributes.normal;
  const colors = new Float32Array(posAttr.count * 3);
  for (let i = 0; i < posAttr.count; i++) {
    const ny = Math.max(0, Math.min(1, normAttr.getY(i))); // 1 = flat, 0 = vertical cliff
    const elevNorm = (heights[i] - minY) / Math.max(1, maxY - minY);
    const cliffFactor = Math.pow(ny, 2.2);
    const shade = 0.16 + cliffFactor * 0.54 + elevNorm * 0.28;
    const clamped = Math.min(0.97, shade);
    colors[i * 3] = clamped;
    colors[i * 3 + 1] = clamped * 1.01;
    colors[i * 3 + 2] = Math.min(1.0, clamped * 1.03);
  }
  geo.setAttribute('color', new THREE.BufferAttribute(colors, 3));

  const mat = new THREE.MeshStandardMaterial({
    vertexColors: true,
    roughness: 0.92,
    metalness: 0.04,
    flatShading: false,
  });
  scene3d.add(new THREE.Mesh(geo, mat));

  // Sample real heightmap at any (wx, wz)
  function sampleH(wx, wz) {
    const u = Math.max(0, Math.min(1, (wx - intro.minX) / w)) * (grid - 1);
    const v = Math.max(0, Math.min(1, (wz - intro.minZ) / h)) * (grid - 1);
    const ix = Math.min(grid - 2, Math.floor(u));
    const iz = Math.min(grid - 2, Math.floor(v));
    const fx = u - ix;
    const fz = v - iz;
    const h00 = heights[iz * grid + ix];
    const h10 = heights[iz * grid + ix + 1];
    const h01 = heights[(iz + 1) * grid + ix];
    const h11 = heights[(iz + 1) * grid + ix + 1];
    const hx0 = h00 + (h10 - h00) * fx;
    const hx1 = h01 + (h11 - h01) * fx;
    return (hx0 + (hx1 - hx0) * fz - minY) * Y_SCALE;
  }

  const rawPts = intro.chests.map((c) => {
    const lx = c.x - cx;
    const lz = c.z - cz;
    const surfY = sampleH(c.x, c.z);
    const actualY = (c.y - minY) * Y_SCALE;
    return {
      pos: new THREE.Vector3(lx, Math.max(surfY + 8, actualY + 6), lz),
      surfY,
    };
  });

  introTotalChests = rawPts.length;
  badge3dName.textContent = intro.name;
  badge3dTotal.textContent = String(introTotalChests);
  reticleName.textContent = intro.name;

  if (rawPts.length >= 2) {
    const dense = [];
    for (let i = 0; i < rawPts.length - 1; i++) {
      const a = rawPts[i].pos;
      const b = rawPts[i + 1].pos;
      const steps = 6;
      for (let s = 0; s < steps; s++) {
        const f = s / steps;
        const px = a.x + (b.x - a.x) * f;
        const pz = a.z + (b.z - a.z) * f;
        const py = Math.max(a.y + (b.y - a.y) * f, sampleH(px + cx, pz + cz) + 7);
        dense.push(new THREE.Vector3(px, py, pz));
      }
    }
    dense.push(rawPts[rawPts.length - 1].pos);

    const curve = new THREE.CatmullRomCurve3(dense, false, 'centripetal', 0.25);
    introTubeGeo = new THREE.TubeGeometry(curve, Math.min(1100, dense.length * 2), 3.4, 6, false);
    const tubeMat = new THREE.MeshBasicMaterial({ color: 0xffd60a });
    scene3d.add(new THREE.Mesh(introTubeGeo, tubeMat));

    // Vertical altitude drop-lines from floating/castle chests down to ground
    const dropVerts = [];
    rawPts.forEach(({ pos, surfY }) => {
      dropVerts.push(pos.x, surfY, pos.z, pos.x, pos.y, pos.z);
    });
    introDropLinesGeo = new THREE.BufferGeometry();
    introDropLinesGeo.setAttribute('position', new THREE.Float32BufferAttribute(dropVerts, 3));
    const dropMat = new THREE.LineBasicMaterial({ color: 0x151922, transparent: true, opacity: 0.45 });
    scene3d.add(new THREE.LineSegments(introDropLinesGeo, dropMat));

    // Crisp dark-core chest node cubes
    const boxGeo = new THREE.BoxGeometry(8.5, 8.5, 8.5);
    const boxMat = new THREE.MeshBasicMaterial({ color: 0x11151c });
    introNodesMesh = new THREE.InstancedMesh(boxGeo, boxMat, rawPts.length);
    const dummy = new THREE.Object3D();
    rawPts.forEach(({ pos }, idx) => {
      dummy.position.copy(pos);
      dummy.updateMatrix();
      introNodesMesh.setMatrixAt(idx, dummy.matrix);
    });
    introNodesMesh.instanceMatrix.needsUpdate = true;
    scene3d.add(introNodesMesh);
  }
}

function renderThreeScene(progress01, t3d) {
  if (!renderer3d || !scene3d || !camera3d) return;

  const p = Math.max(0.02, Math.min(1, progress01));
  if (introTubeGeo && introTubeGeo.index) {
    const totalIndices = introTubeGeo.index.count;
    const trisPerRing = 6 * 6;
    const count = Math.floor((p * totalIndices) / trisPerRing) * trisPerRing;
    introTubeGeo.setDrawRange(0, Math.max(trisPerRing, count));
  }
  const shownChests = Math.max(1, Math.min(introTotalChests, Math.round(p * introTotalChests)));
  if (introNodesMesh) introNodesMesh.count = shownChests;
  if (introDropLinesGeo) introDropLinesGeo.setDrawRange(0, shownChests * 2);
  badge3dCurr.textContent = String(shownChests);

  // Smooth deterministic orbit when not dragging
  const yaw = isDragging ? orbitYaw : 0.45 + t3d * 0.14;
  const pitch = isDragging ? orbitPitch : 0.56 - Math.sin(t3d * 0.25) * 0.08;
  const dist = isDragging ? orbitDist : 940 - p * 160;

  camera3d.position.set(
    Math.cos(yaw) * Math.cos(pitch) * dist,
    Math.sin(pitch) * dist + 140,
    Math.sin(yaw) * Math.cos(pitch) * dist
  );
  camera3d.lookAt(0, 110, -20);
  renderer3d.render(scene3d, camera3d);
}

// ===== 2D 6K MAP RENDERER =====
function worldToScreen(wx, wz, cw, ch) {
  return [(wx - cam2d.x) * cam2d.zoom + cw * 0.5, (wz - cam2d.z) * cam2d.zoom + ch * 0.5];
}

function drawMapBaseAndLabels(cw, ch, showLabels) {
  ctx.fillStyle = '#091116';
  ctx.fillRect(0, 0, cw, ch);
  if (!mapImage) return;

  // Viewport-clipped 9-arg drawImage (5x faster on 6K map!)
  const wx0 = cam2d.x - (cw * 0.5) / cam2d.zoom;
  const wz0 = cam2d.z - (ch * 0.5) / cam2d.zoom;
  const wx1 = cam2d.x + (cw * 0.5) / cam2d.zoom;
  const wz1 = cam2d.z + (ch * 0.5) / cam2d.zoom;

  const cwx0 = Math.max(MAP_MIN_X, wx0);
  const cwz0 = Math.max(MAP_MIN_Z, wz0);
  const cwx1 = Math.min(MAP_MAX_X, wx1);
  const cwz1 = Math.min(MAP_MAX_Z, wz1);

  if (cwx1 > cwx0 && cwz1 > cwz0) {
    const sx = ((cwx0 - MAP_MIN_X) / MAP_W) * mapImage.width;
    const sy = ((cwz0 - MAP_MIN_Z) / MAP_H) * mapImage.height;
    const sw = ((cwx1 - cwx0) / MAP_W) * mapImage.width;
    const sh = ((cwz1 - cwz0) / MAP_H) * mapImage.height;
    const [dx, dy] = worldToScreen(cwx0, cwz0, cw, ch);
    const dw = (cwx1 - cwx0) * cam2d.zoom;
    const dh = (cwz1 - cwz0) * cam2d.zoom;
    ctx.imageSmoothingEnabled = true;
    ctx.imageSmoothingQuality = 'medium';
    ctx.drawImage(mapImage, sx, sy, sw, sh, dx, dy, dw, dh);
  }

  // Subtle contrast tint so golden trail pops cleanly
  ctx.fillStyle = 'rgba(6, 12, 18, 0.20)';
  ctx.fillRect(0, 0, cw, ch);

  // Subtle Sheikah Tower Region boundaries
  if (routeData.borders) {
    ctx.save();
    ctx.strokeStyle = 'rgba(130, 200, 235, 0.16)';
    ctx.lineWidth = 1;
    ctx.setLineDash([5, 6]);
    for (const poly of routeData.borders) {
      ctx.beginPath();
      for (let i = 0; i < poly.length; i++) {
        const [sx, sy] = worldToScreen(poly[i][0], poly[i][1], cw, ch);
        if (i === 0) ctx.moveTo(sx, sy);
        else ctx.lineTo(sx, sy);
      }
      ctx.stroke();
    }
    ctx.restore();
  }

  // Crisp Chinese geographic landmark labels
  if (showLabels && routeData.labels) {
    ctx.save();
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    for (const [name, lx, lz, tier] of routeData.labels) {
      if (tier === 2 && cam2d.zoom < 0.24) continue;
      const [sx, sy] = worldToScreen(lx, lz, cw, ch);
      if (sx < -80 || sx > cw + 80 || sy < 80 || sy > ch - 80) continue;
      const fontSize = tier === 1 ? (cam2d.zoom > 0.28 ? 15 : 13) : 12;
      ctx.font = `${tier === 1 ? 700 : 500} ${fontSize}px "HarmonyOS Sans SC", "Microsoft YaHei", sans-serif`;
      ctx.fillStyle = 'rgba(0, 0, 0, 0.65)';
      ctx.fillText(name, sx + 1, sy + 1);
      ctx.fillStyle = tier === 1 ? 'rgba(240, 246, 252, 0.62)' : 'rgba(220, 232, 242, 0.48)';
      ctx.fillText(name, sx, sy);
    }
    ctx.restore();
  }
}

function drawCurvedSegment(ax, ay, bx, by, distWorld) {
  // For long sea/cliff leaps (>650m), draw a dashed parabolic gliding arc!
  if (distWorld > 650) {
    const mx = (ax + bx) * 0.5;
    const my = (ay + by) * 0.5 - Math.min(60, Math.hypot(bx - ax, by - ay) * 0.16);
    ctx.save();
    ctx.beginPath();
    ctx.moveTo(ax, ay);
    ctx.quadraticCurveTo(mx, my, bx, by);
    ctx.strokeStyle = 'rgba(56, 232, 255, 0.85)';
    ctx.lineWidth = 2.0;
    ctx.setLineDash([6, 5]);
    ctx.stroke();
    ctx.restore();
    return true;
  }
  return false;
}

function render2DMap(progress01, cw, ch, phase, korokProg) {
  drawMapBaseAndLabels(cw, ch, phase !== 'lockon');

  if (phase === 'lockon') {
    // Preview shimmering dots of the 81 castle chests
    ctx.fillStyle = 'rgba(255, 214, 10, 0.55)';
    for (const c of routeData.intro3d.chests) {
      const [sx, sy] = worldToScreen(c.x, c.z, cw, ch);
      ctx.fillRect(sx - 1.5, sy - 1.5, 3, 3);
    }
    return;
  }

  const N = chests.length;
  const floatIdx = progress01 * (N - 1);
  const currIdx = Math.min(N - 1, Math.floor(floatIdx));
  const frac = floatIdx - currIdx;

  const cA = chests[currIdx];
  const cB = chests[Math.min(N - 1, currIdx + 1)];
  const headX = cA[0] + (cB[0] - cA[0]) * frac;
  const headZ = cA[2] + (cB[2] - cA[2]) * frac;

  // Upcoming ghost dots when zoomed in
  if (phase === 'journey' && cam2d.zoom > 0.20) {
    ctx.fillStyle = 'rgba(255, 255, 255, 0.24)';
    const endGhost = Math.min(N, currIdx + 140);
    for (let i = currIdx + 1; i < endGhost; i++) {
      const [sx, sy] = worldToScreen(chests[i][0], chests[i][2], cw, ch);
      if (sx < -10 || sx > cw + 10 || sy < -10 || sy > ch + 10) continue;
      ctx.fillRect(sx - 1.5, sy - 1.5, 3, 3);
    }
  }

  // 1) Historical visited trail
  const activeTailLen = 40;
  const splitIdx = phase === 'journey' ? Math.max(0, currIdx - activeTailLen) : currIdx;

  if (splitIdx > 0) {
    ctx.save();
    ctx.beginPath();
    for (let i = 0; i <= splitIdx; i++) {
      const [sx, sy] = worldToScreen(chests[i][0], chests[i][2], cw, ch);
      if (i === 0) ctx.moveTo(sx, sy);
      else ctx.lineTo(sx, sy);
    }
    if (phase === 'korok') {
      ctx.strokeStyle = 'rgba(255, 214, 10, 0.28)';
      ctx.lineWidth = 1.2;
    } else if (phase === 'overview') {
      ctx.strokeStyle = 'rgba(255, 214, 10, 0.90)';
      ctx.lineWidth = 1.85;
    } else {
      ctx.strokeStyle = 'rgba(255, 210, 20, 0.62)';
      ctx.lineWidth = Math.max(1.4, Math.min(2.4, cam2d.zoom * 5));
    }
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    ctx.stroke();
    ctx.restore();
  }

  // 2) Active glowing comet-tail segment during Journey
  if (phase === 'journey' && currIdx >= 0) {
    ctx.save();
    ctx.beginPath();
    for (let i = splitIdx; i <= currIdx; i++) {
      const [sx, sy] = worldToScreen(chests[i][0], chests[i][2], cw, ch);
      if (i === splitIdx) ctx.moveTo(sx, sy);
      else ctx.lineTo(sx, sy);
    }
    const [hx, hy] = worldToScreen(headX, headZ, cw, ch);
    ctx.lineTo(hx, hy);

    ctx.strokeStyle = 'rgba(255, 214, 10, 0.36)';
    ctx.lineWidth = 9.0;
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    ctx.stroke();

    ctx.strokeStyle = '#fff066';
    ctx.lineWidth = 3.0;
    ctx.stroke();
    ctx.restore();

    // Dashed cyan glide arcs for any long jump in active window
    for (let i = Math.max(1, splitIdx); i <= currIdx; i++) {
      const d2 = Math.hypot(chests[i][0] - chests[i - 1][0], chests[i][2] - chests[i - 1][2]);
      if (d2 > 650) {
        const [ax, ay] = worldToScreen(chests[i - 1][0], chests[i - 1][2], cw, ch);
        const [bx, by] = worldToScreen(chests[i][0], chests[i][2], cw, ch);
        drawCurvedSegment(ax, ay, bx, by, d2);
      }
    }

    // Crisp square nodes + expanding radar ping ripples for recently opened chests!
    const sq = Math.max(4.5, Math.min(7.5, cam2d.zoom * 15));
    for (let i = Math.max(0, currIdx - 42); i <= currIdx; i++) {
      const [sx, sy] = worldToScreen(chests[i][0], chests[i][2], cw, ch);
      if (sx < -25 || sx > cw + 25 || sy < -25 || sy > ch + 25) continue;

      const age = floatIdx - i; // 0 = just opened
      if (age >= 0 && age < 6.0) {
        const u = age / 6.0;
        const isRare = chests[i][12] === 1;
        const rad = (isRare ? 26 : 16) * u + 4;
        ctx.beginPath();
        ctx.arc(sx, sy, rad, 0, Math.PI * 2);
        ctx.strokeStyle = isRare
          ? `rgba(56, 232, 255, ${(1 - u) * 0.85})`
          : `rgba(255, 214, 10, ${(1 - u) * 0.72})`;
        ctx.lineWidth = isRare ? 2.0 : 1.4;
        ctx.stroke();
      }

      ctx.fillStyle = '#0c1017';
      ctx.fillRect(sx - sq * 0.5, sy - sq * 0.5, sq, sq);
      ctx.strokeStyle = chests[i][12] === 1 ? '#38e8ff' : '#ffd60a';
      ctx.lineWidth = 1.4;
      ctx.strokeRect(sx - sq * 0.5, sy - sq * 0.5, sq, sq);
    }

    // Live diamond head cursor
    ctx.save();
    ctx.translate(hx, hy);
    ctx.rotate(Math.PI / 4);
    ctx.fillStyle = '#0b0e13';
    ctx.strokeStyle = '#fff066';
    ctx.lineWidth = 2.4;
    ctx.fillRect(-5.5, -5.5, 11, 11);
    ctx.strokeRect(-5.5, -5.5, 11, 11);
    ctx.restore();
  }

  // 3) KING-BOMB FINALE: +900 Koroks 2,093-node Golden Spiderweb!
  if (phase === 'korok' && routeData.korokWeb && korokProg > 0) {
    const pts = routeData.korokWeb.pts;
    const totalNodes = pts.length >> 1;
    const drawCount = Math.max(2, Math.floor(korokProg * totalNodes));

    // Outer glow pass
    ctx.save();
    ctx.beginPath();
    for (let i = 0; i < drawCount; i++) {
      const [sx, sy] = worldToScreen(pts[i * 2], pts[i * 2 + 1], cw, ch);
      if (i === 0) ctx.moveTo(sx, sy);
      else ctx.lineTo(sx, sy);
    }
    ctx.strokeStyle = 'rgba(255, 214, 10, 0.30)';
    ctx.lineWidth = 4.2;
    ctx.lineJoin = 'round';
    ctx.stroke();

    ctx.strokeStyle = '#ffe84d';
    ctx.lineWidth = 1.45;
    ctx.stroke();
    ctx.restore();

    // Shimmering sparks at the sweeping wavefront
    const waveStart = Math.max(0, drawCount - 35);
    ctx.fillStyle = '#38e8ff';
    for (let i = waveStart; i < drawCount; i += 2) {
      const [sx, sy] = worldToScreen(pts[i * 2], pts[i * 2 + 1], cw, ch);
      ctx.fillRect(sx - 2, sy - 2, 4, 4);
    }
  }
}

// ===== HUD & CALLOUTS =====
function updateHUD(progress01, phase, t, korokProg) {
  if (phase === 'lockon') {
    hudTop.classList.add('hidden');
    hud3dBadge.classList.add('hidden');
    hud3dSub.classList.add('hidden');
    reticleOverlay.classList.remove('hidden');
    calloutCard.classList.add('hidden');
    finaleBanner.classList.add('hidden');
    telemetryBox.classList.add('hidden');
    return;
  }
  if (phase === '3d') {
    hudTop.classList.add('hidden');
    hud3dBadge.classList.remove('hidden');
    hud3dSub.classList.remove('hidden');
    reticleOverlay.classList.add('hidden');
    calloutCard.classList.add('hidden');
    finaleBanner.classList.add('hidden');
    telemetryBox.classList.add('hidden');
    return;
  }

  hudTop.classList.remove('hidden');
  hud3dBadge.classList.add('hidden');
  hud3dSub.classList.add('hidden');
  reticleOverlay.classList.add('hidden');
  telemetryBox.classList.remove('hidden');

  if (phase === 'korok') {
    const showBanner = t >= T_OVERVIEW_END && t < T_FINALE_BANNER_END && mode === 'director';
    finaleBanner.classList.toggle('hidden', !showBanner);
    hudPhaseBadge.classList.remove('hidden');

    const totalWeb = routeData.korokWeb.count;
    const curCount = Math.round(routeData.meta.total_chests + (totalWeb - routeData.meta.total_chests) * korokProg);
    const curDist = routeData.meta.total_dist_km + (routeData.korokWeb.dist_km - routeData.meta.total_dist_km) * korokProg;

    hudRegion.textContent = '海拉鲁全境';
    hudSub.textContent = '1,193 宝箱 + 900 克洛格果实';
    hudDist.textContent = curDist.toFixed(2);
    hudCount.textContent = curCount.toLocaleString('en-US');
    hudProgressFill.style.width = '100%';

    if (!showBanner && korokProg > 0.25) {
      calloutCard.classList.remove('hidden');
      calloutTag.textContent = '海拉鲁终极全收集一笔画 · 王炸彩蛋';
      calloutHeadline.innerHTML = `共 <span class="hl">2,093 处</span> 点位 · 织成 <span class="hl">${routeData.korokWeb.dist_km} km</span> 金色巨网`;
    } else {
      calloutCard.classList.add('hidden');
    }
    return;
  }

  finaleBanner.classList.add('hidden');
  hudPhaseBadge.classList.add('hidden');

  const N = chests.length;
  const idx = Math.min(N - 1, Math.floor(progress01 * (N - 1)));
  const c = chests[idx];

  hudRegion.textContent = phase === 'overview' ? '海拉鲁全境' : c[8];
  hudSub.textContent = phase === 'overview' ? '15 大希卡塔区一笔贯通' : c[9];
  hudDist.textContent = (c[3] / 1000).toFixed(2);
  hudCount.textContent = (idx + 1).toLocaleString('en-US');
  hudProgressFill.style.width = `${(progress01 * 100).toFixed(2)}%`;

  // Live Link Wealth & Suffering Telemetry
  const everests = (c[4] / 8848.86).toFixed(2);
  teleRupees.textContent = `${c[5].toLocaleString('en-US')} 卢比`;
  teleClimb.textContent = `${Math.round(c[4]).toLocaleString('en-US')} m (${everests} 珠峰)`;
  teleWeapons.textContent = `×${Math.floor(c[7] / 10)} 次 (${c[7]} 件)`;
  teleDrop.textContent = `${c[10]} · ${c[11]}`;
  teleAlt.textContent = `${Math.round(c[1])} m`;

  if (phase === 'overview') {
    calloutCard.classList.remove('hidden');
    calloutTag.textContent = '全海拉鲁宝箱一笔连成 · 终极账单';
    calloutHeadline.innerHTML = `总里程 <span class="hl">${routeData.meta.total_dist_km} km</span> · 累计爬升 <span class="hl">${routeData.meta.everests} 座珠峰</span>`;
    return;
  }

  const activeCallout = routeData.callouts.find(
    (co) => idx + 1 >= co.at && idx + 1 <= co.at + co.duration
  );
  if (activeCallout) {
    calloutCard.classList.remove('hidden');
    calloutTag.textContent = activeCallout.tag;
    const hl = activeCallout.accent;
    if (hl && activeCallout.headline.includes(hl)) {
      calloutHeadline.innerHTML = activeCallout.headline.replace(hl, `<span class="hl">${hl}</span>`);
    } else {
      calloutHeadline.textContent = activeCallout.headline;
    }
  } else {
    calloutCard.classList.add('hidden');
  }
}

function formatTime(sec) {
  const s = Math.max(0, Math.floor(sec));
  return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`;
}

// ===== CORE RENDER AT EXACT TIMESTAMP =====
function renderFrame(t, dt, snapCamera = false) {
  const cw = mapCanvas.width;
  const ch = mapCanvas.height;

  let phase = 'journey';
  let journeyProg = getJourneyProgress(t);
  let korokProg = 0;

  if (mode === '3d') {
    phase = '3d';
  } else if (mode === 'korok') {
    phase = 'korok';
    journeyProg = 1.0;
    korokProg = Math.min(1, ((t % 10) / 7.0));
  } else if (mode === 'free') {
    phase = 'journey';
    if (t < T_3D_END) journeyProg = 0.25;
  } else {
    // Director Timeline
    if (t < T_LOCKON_END) phase = 'lockon';
    else if (t < T_3D_END) phase = '3d';
    else if (t < T_JOURNEY_END) phase = 'journey';
    else if (t < T_OVERVIEW_END) phase = 'overview';
    else {
      phase = 'korok';
      journeyProg = 1.0;
      korokProg = Math.max(0, Math.min(1, (t - T_FINALE_BANNER_END) / (TOTAL_DURATION - T_FINALE_BANNER_END - 1.5)));
    }
  }

  if (phase === '3d') {
    threeCanvas.classList.add('visible');
    const t3d = mode === '3d' ? (performance.now() * 0.001) : (t - T_LOCKON_END);
    const p3d = mode === '3d' ? ((t3d * 0.1) % 1.0) : Math.min(1, t3d / (T_3D_END - T_LOCKON_END));
    renderThreeScene(p3d, t3d);
  } else {
    threeCanvas.classList.remove('visible');

    const fitZoom = Math.min(cw / MAP_W, ch / MAP_H) * 0.99;
    if (phase === 'lockon') {
      const u = t / T_LOCKON_END;
      cam2d.targetX = -254;
      cam2d.targetZ = -1060;
      cam2d.targetZoom = fitZoom * (1.08 + u * 1.65);
    } else if (phase === 'overview' || phase === 'korok') {
      cam2d.targetX = 0;
      cam2d.targetZ = 0;
      cam2d.targetZoom = fitZoom * 1.02;
    } else if (mode !== 'free') {
      const N = chests.length;
      const floatIdx = journeyProg * (N - 1);
      const i0 = Math.min(N - 1, Math.floor(floatIdx));
      const i1 = Math.min(N - 1, i0 + 1);
      const f = floatIdx - i0;
      cam2d.targetX = chests[i0][0] + (chests[i1][0] - chests[i0][0]) * f;
      cam2d.targetZ = chests[i0][2] + (chests[i1][2] - chests[i0][2]) * f;

      // Dynamic camera breathing: zoom in closer during slow/iconic moments, pull out slightly on fast cruise
      const startBoost = Math.max(0, 1 - journeyProg * 15);
      const inSlow = routeData.callouts.some(
        (co) => co.slow && i0 + 1 >= co.at - 6 && i0 + 1 <= co.at + co.duration
      );
      cam2d.targetZoom = fitZoom * (2.55 + startBoost * 2.1 + (inSlow ? 0.85 : 0));
    }

    const damp = (snapCamera || mode === 'free') ? 1.0 : 1 - Math.exp(-4.2 * dt);
    cam2d.x += (cam2d.targetX - cam2d.x) * damp;
    cam2d.z += (cam2d.targetZ - cam2d.z) * damp;
    cam2d.zoom += (cam2d.targetZoom - cam2d.zoom) * damp;

    render2DMap(journeyProg, cw, ch, phase, korokProg);
  }

  updateHUD(journeyProg, phase, t, korokProg);
  timelineSlider.value = String(Math.round((t / TOTAL_DURATION) * 1000));
  timeLabel.textContent = `${formatTime(t)} / ${formatTime(TOTAL_DURATION)}`;
}

// Deterministic export hook for 1080p video rendering!
window.__renderAtTime = (tSec) => {
  timeline = Math.max(0, Math.min(TOTAL_DURATION, tSec));
  // Smooth camera step by stepping with fixed dt=1/30 (or snap on big jumps)
  const snap = Math.abs(tSec - (window.__lastRenderT ?? -999)) > 0.5 || tSec < 0.05 || Math.abs(tSec - T_3D_END) < 0.06;
  window.__lastRenderT = tSec;
  renderFrame(timeline, 1 / 30, snap);
};

function tick(now) {
  const dt = Math.min(0.05, (now - lastFrameTime) / 1000);
  lastFrameTime = now;

  if (routeData) {
    if (playing && mode !== '3d') {
      timeline += dt * speed;
      if (timeline > TOTAL_DURATION) {
        timeline = TOTAL_DURATION;
        playing = false;
        btnPlay.textContent = '▶ 播放';
        if (audioEnabled) bgmAudio.pause();
      }
    }
    renderFrame(timeline, dt, false);
  }
  requestAnimationFrame(tick);
}

// ===== INTERACTIONS =====
function resize() {
  mapCanvas.width = window.innerWidth;
  mapCanvas.height = window.innerHeight;
  if (renderer3d && camera3d) {
    renderer3d.setSize(window.innerWidth, window.innerHeight);
    camera3d.aspect = window.innerWidth / window.innerHeight;
    camera3d.updateProjectionMatrix();
  }
}
window.addEventListener('resize', resize);

function syncAudio() {
  if (!audioEnabled) return;
  bgmAudio.playbackRate = speed;
  if (Math.abs(bgmAudio.currentTime - timeline) > 0.25) {
    bgmAudio.currentTime = Math.min(bgmAudio.duration || TOTAL_DURATION, timeline);
  }
  if (playing && mode === 'director') bgmAudio.play().catch(() => {});
  else bgmAudio.pause();
}

function setMode(newMode) {
  mode = newMode;
  modeButtons.forEach((b) => b.classList.toggle('active', b.dataset.mode === newMode));
  if (newMode === 'korok') {
    timeline = T_OVERVIEW_END + 0.1;
  }
  syncAudio();
}

modeButtons.forEach((btn) => btn.addEventListener('click', () => setMode(btn.dataset.mode)));

btnPlay.addEventListener('click', () => {
  if (timeline >= TOTAL_DURATION) timeline = 0;
  playing = !playing;
  btnPlay.textContent = playing ? '⏸ 暂停' : '▶ 播放';
  syncAudio();
});

btnReplay.addEventListener('click', () => {
  setMode('director');
  timeline = 0;
  playing = true;
  btnPlay.textContent = '⏸ 暂停';
  syncAudio();
});

btnAudio.addEventListener('click', () => {
  audioEnabled = !audioEnabled;
  btnAudio.textContent = audioEnabled ? '🔊 配乐已开' : '🔇 开启配乐';
  btnAudio.classList.toggle('active', audioEnabled);
  if (audioEnabled) syncAudio();
  else bgmAudio.pause();
});

const SPEEDS = [0.5, 1.0, 2.0, 3.0];
let speedIdx = 1;
btnSpeed.addEventListener('click', () => {
  speedIdx = (speedIdx + 1) % SPEEDS.length;
  speed = SPEEDS[speedIdx];
  btnSpeed.textContent = `${speed.toFixed(1)}x`;
  syncAudio();
});

btnHudHide.addEventListener('click', () => document.body.classList.toggle('clean-mode'));

timelineSlider.addEventListener('input', () => {
  timeline = (Number(timelineSlider.value) / 1000) * TOTAL_DURATION;
  syncAudio();
});

window.addEventListener('pointerdown', (e) => {
  if (e.target.closest('.control-dock')) return;
  isDragging = true;
  dragStartX = e.clientX;
  dragStartY = e.clientY;
});
window.addEventListener('pointermove', (e) => {
  if (!isDragging) return;
  const dx = e.clientX - dragStartX;
  const dy = e.clientY - dragStartY;
  dragStartX = e.clientX;
  dragStartY = e.clientY;
  if (threeCanvas.classList.contains('visible')) {
    orbitYaw -= dx * 0.006;
    orbitPitch = Math.max(0.22, Math.min(1.38, orbitPitch + dy * 0.005));
  } else {
    if (mode !== 'free') setMode('free');
    cam2d.x -= dx / cam2d.zoom;
    cam2d.z -= dy / cam2d.zoom;
    cam2d.targetX = cam2d.x;
    cam2d.targetZ = cam2d.z;
  }
});
window.addEventListener('pointerup', () => { isDragging = false; });

window.addEventListener('wheel', (e) => {
  if (threeCanvas.classList.contains('visible')) {
    orbitDist = Math.max(400, Math.min(1900, orbitDist * (1 + e.deltaY * 0.001)));
  } else {
    if (mode !== 'free') setMode('free');
    const factor = e.deltaY < 0 ? 1.16 : 0.86;
    cam2d.zoom = Math.max(0.06, Math.min(2.6, cam2d.zoom * factor));
    cam2d.targetZoom = cam2d.zoom;
  }
}, { passive: true });

window.addEventListener('keydown', (e) => {
  if (e.code === 'Space') { e.preventDefault(); btnPlay.click(); }
  else if (e.key === 'h' || e.key === 'H') document.body.classList.toggle('clean-mode');
  else if (e.key === 'r' || e.key === 'R') btnReplay.click();
  else if (e.key === 'm' || e.key === 'M') btnAudio.click();
});

// ===== BOOTSTRAP =====
async function init() {
  if (IS_RENDER_MODE) {
    document.body.classList.add('clean-mode');
    // Disable CSS transitions in render mode for crisp frame-accurate cuts
    const st = document.createElement('style');
    st.textContent = '* { transition: none !important; }';
    document.head.appendChild(st);
  }

  resize();
  for (let i = 0; i <= 10; i++) hudTicks.appendChild(document.createElement('span'));

  loadingStatus.textContent = '正在加载 1,193 宝箱 + 900 呀哈哈路径数据...';
  const res = await fetch('./data/route_data.json');
  routeData = await res.json();
  chests = routeData.chests;
  speedCurve = buildSpeedCurve(routeData.callouts, chests.length);

  loadingStatus.textContent = '正在加载 6K 海拉鲁高清大地图与真实高程图...';
  const loadImg = (src) => new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = reject;
    img.src = src;
  });

  const [hiMap, castleHm] = await Promise.all([
    loadImg('./data/hyrule_6k.jpg').catch(() => loadImg('./data/base.png')),
    loadImg('./data/castle_hm.png'),
  ]);
  mapImage = hiMap;

  loadingStatus.textContent = '正在构建海拉鲁城堡 1:1 真实 3D 高程模型...';
  initThreeScene(routeData.intro3d, castleHm);

  const fitZoom = Math.min(mapCanvas.width / MAP_W, mapCanvas.height / MAP_H) * 0.99;
  cam2d.x = -254;
  cam2d.z = -1060;
  cam2d.zoom = fitZoom * 1.08;
  cam2d.targetX = cam2d.x;
  cam2d.targetZ = cam2d.z;
  cam2d.targetZoom = cam2d.zoom;

  loadingOverlay.classList.add('done');
  window.__DEMO_READY = true;

  if (!IS_RENDER_MODE) {
    lastFrameTime = performance.now();
    requestAnimationFrame(tick);
  } else {
    window.__renderAtTime(0);
  }
}

init().catch((err) => {
  console.error(err);
  loadingStatus.textContent = `加载失败: ${err.message}`;
});
