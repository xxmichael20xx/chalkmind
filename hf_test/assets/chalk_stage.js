/**
 * Chalk Mind Shared Rich SVG Chalkboard Stage Module (Zero-Dependency, Deterministic).
 * Used across all 100% HyperFrames Chalk Mind episodes so every scene has:
 *  - Authentic matte charcoal slate texture + subtle blueprint drafting grid + chalk smudges
 *  - Hand-drawn chalk displacement filter + warm-gold (#F2C96B) & alert-coral (#FF7A7A) glow filters
 *  - Crisp top section pill strictly at y=285 (below Top-Left watermark y=140)
 *  - Expressive articulated Chalk Mind stickman rig + pulsing golden 4-point star spark
 *  - Strict safe-zone adherence (all focal art inside y: 260..1330, zero collision with y=1480 captions)
 */

const NS = "http://www.w3.org/2000/svg";

export const COLORS = {
  white: "#F2F0E8",
  muted: "#B8B6AE",
  faint: "#5B616C",
  slateDark: "#1A1D21",
  slateCard: "#23272E",
  gold: "#F2C96B",
  goldBright: "#FFE294",
  coral: "#FF7B72",
  teal: "#6FD6C5",
};

export function clamp(v, a, b) {
  return Math.max(a, Math.min(b, v));
}

export function smoothstep(a, b, x) {
  const c = clamp((x - a) / Math.max(1e-5, b - a), 0, 1);
  return c * c * (3 - 2 * c);
}

export function easeOutBack(x) {
  const t = clamp(x, 0, 1);
  const c1 = 1.70158;
  const c3 = c1 + 1;
  return 1 + c3 * Math.pow(t - 1, 3) + c1 * Math.pow(t - 1, 2);
}

export function el(tag, attrs = {}, parent = null) {
  const node = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) {
    node.setAttribute(k, String(v));
  }
  if (parent) parent.appendChild(node);
  return node;
}

export function txt(content, attrs = {}, parent = null) {
  const node = el("text", attrs, parent);
  node.textContent = content;
  return node;
}

export function mountChalkStage(svg, { seed = 7, showGrid = true, groundY = 1280 } = {}) {
  const defs = el("defs", {}, svg);

  // Subtle matte chalkboard slate radial gradient
  const bgGrad = el("radialGradient", { id: "cm-bg-grad", cx: "50%", cy: "42%", r: "65%" }, defs);
  el("stop", { offset: "0%", "stop-color": "#282C33" }, bgGrad);
  el("stop", { offset: "58%", "stop-color": "#1E2126" }, bgGrad);
  el("stop", { offset: "100%", "stop-color": "#131519" }, bgGrad);

  // Chalk dust texture pattern
  const chalkGrain = el("filter", { id: "cm-grain", x: "0%", y: "0%", width: "100%", height: "100%" }, defs);
  el("feTurbulence", { type: "fractalNoise", baseFrequency: "0.85", numOctaves: "3", seed: String(seed), result: "noise" }, chalkGrain);
  el("feColorMatrix", { type: "saturate", values: "0", in: "noise", result: "gray" }, chalkGrain);
  el("feComponentTransfer", { in: "gray", result: "alphaNoise" }, chalkGrain);
  // Hand-drawn chalk stroke displacement
  const chalkFilt = el("filter", { id: "cm-chalk", x: "-10%", y: "-10%", width: "120%", height: "120%" }, defs);
  el("feTurbulence", { type: "fractalNoise", baseFrequency: "0.62", numOctaves: "3", seed: String(seed + 13), result: "n" }, chalkFilt);
  el("feDisplacementMap", { in: "SourceGraphic", in2: "n", scale: "2.2", xChannelSelector: "R", yChannelSelector: "G" }, chalkFilt);

  // Soft chalk smudge filter for background clouds / chalk erasures
  const blurFilt = el("filter", { id: "cm-smudge", x: "-30%", y: "-30%", width: "160%", height: "160%" }, defs);
  el("feGaussianBlur", { stdDeviation: "28" }, blurFilt);

  // Warm gold glow
  const glowFilt = el("filter", { id: "cm-glow", x: "-45%", y: "-45%", width: "190%", height: "190%" }, defs);
  el("feGaussianBlur", { stdDeviation: "7", result: "b" }, glowFilt);
  const merge = el("feMerge", {}, glowFilt);
  el("feMergeNode", { in: "b" }, merge);
  el("feMergeNode", { in: "SourceGraphic" }, merge);

  // Hatching pattern for rich chalk cross-shaded concrete/steel
  const hatch = el("pattern", { id: "cm-hatch-white", width: "14", height: "14", patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" }, defs);
  el("line", { x1: "0", y1: "0", x2: "0", y2: "14", stroke: COLORS.white, "stroke-width": "1.6", "stroke-opacity": "0.24" }, hatch);

  const hatchGold = el("pattern", { id: "cm-hatch-gold", width: "12", height: "12", patternUnits: "userSpaceOnUse", patternTransform: "rotate(-45)" }, defs);
  el("line", { x1: "0", y1: "0", x2: "0", y2: "12", stroke: COLORS.gold, "stroke-width": "2", "stroke-opacity": "0.34" }, hatchGold);

  // Background slate rect
  el("rect", { x: 0, y: 0, width: 1080, height: 1920, fill: "url(#cm-bg-grad)" }, svg);

  // Subtle chalk smudge clouds for authentic blackboard feel
  const smudges = el("g", { filter: "url(#cm-smudge)", opacity: "0.08" }, svg);
  el("ellipse", { cx: 310, cy: 620, rx: 240, ry: 150, fill: "#FFFFFF" }, smudges);
  el("ellipse", { cx: 760, cy: 960, rx: 280, ry: 180, fill: "#F2C96B" }, smudges);
  el("ellipse", { cx: 520, cy: 1480, rx: 320, ry: 110, fill: "#FFFFFF" }, smudges);

  // Subtle engineering blueprint grid inside safe working canvas (y: 230..1360)
  if (showGrid) {
    const grid = el("g", { stroke: "#FFFFFF", "stroke-opacity": "0.045", "stroke-width": "1" }, svg);
    for (let x = 90; x <= 990; x += 90) {
      el("line", { x1: x, y1: 240, x2: x, y2: 1360 }, grid);
    }
    for (let y = 260; y <= 1340; y += 90) {
      el("line", { x1: 60, y1: y, x2: 1020, y2: y }, grid);
    }
    // Corner blueprint registration ticks
    const ticks = el("g", { stroke: COLORS.gold, "stroke-opacity": "0.24", "stroke-width": "2.5", "stroke-linecap": "round" }, svg);
    for (const [cx, cy, dx, dy] of [[68, 250, 22, 22], [1012, 250, -22, 22], [68, 1348, 22, -22], [1012, 1348, -22, -22]]) {
      el("path", { d: `M${cx} ${cy + dy} L${cx} ${cy} L${cx + dx} ${cy}`, fill: "none" }, ticks);
    }
  }

  // Ground line layer (if groundY > 0)
  let groundLine = null;
  if (groundY > 0) {
    groundLine = el("path", {
      d: `M82 ${groundY} L998 ${groundY}`,
      stroke: COLORS.white,
      "stroke-width": "4",
      "stroke-opacity": "0.52",
      "stroke-linecap": "round",
      filter: "url(#cm-chalk)",
    }, svg);
  }

  const artLayer = el("g", { id: "art-layer", filter: "url(#cm-chalk)" }, svg);
  const uiLayer = el("g", { id: "ui-layer" }, svg);

  return { defs, artLayer, uiLayer, groundLine };
}

/**
 * Top topic pill badge strictly at y=282 (below Top-Left Chalk Mind watermark at y=140).
 */
export function mountTopPill(parent, { text, stepTag = "", y = 282, width = 620 } = {}) {
  const g = el("g", { id: "top-pill", filter: "url(#cm-glow)" }, parent);
  const x = 540 - width / 2;
  el("rect", {
    x,
    y,
    width,
    height: 64,
    rx: 32,
    fill: "#1D2026",
    "fill-opacity": "0.92",
    stroke: COLORS.gold,
    "stroke-width": "3.4",
  }, g);

  const label = txt(text, {
    x: stepTag ? x + width / 2 + 34 : 540,
    y: y + 42,
    "text-anchor": "middle",
    fill: COLORS.gold,
    "font-size": "28",
    "font-weight": "800",
    "letter-spacing": "2",
  }, g);

  if (stepTag) {
    el("rect", { x: x + 14, y: y + 12, width: 102, height: 40, rx: 20, fill: COLORS.gold }, g);
    txt(stepTag, {
      x: x + 65,
      y: y + 40,
      "text-anchor": "middle",
      fill: "#1A1D21",
      "font-size": "22",
      "font-weight": "900",
      "letter-spacing": "1",
    }, g);
  }

  return {
    group: g,
    label,
    setText(t) {
      label.textContent = t;
    },
    animate(time) {
      const p = smoothstep(0.02, 0.35, time);
      g.setAttribute("opacity", p.toFixed(3));
      g.setAttribute("transform", `translate(0 ${((1 - p) * -18).toFixed(1)})`);
    },
  };
}

/**
 * Draw a crisp hand-drawn lattice crane mast column between (cx, yBottom) upward by (count * secH).
 */
export function drawLatticeMast(parent, { cx, yBottom, width = 76, secH = 84, count = 4, color = COLORS.white, strokeWidth = 3.4 } = {}) {
  const g = el("g", { stroke: color, "stroke-width": strokeWidth, "stroke-linecap": "round", "stroke-linejoin": "round", fill: "none" }, parent);
  const hw = width / 2;
  const sections = [];
  for (let i = 0; i < count; i++) {
    const sg = el("g", {}, g);
    const yb = yBottom - i * secH;
    const yt = yb - secH;
    el("rect", { x: cx - hw, y: yt, width, height: secH }, sg);
    el("line", { x1: cx - hw, y1: yb, x2: cx + hw, y2: yt, "stroke-width": strokeWidth * 0.78 }, sg);
    el("line", { x1: cx + hw, y1: yb, x2: cx - hw, y2: yt, "stroke-width": strokeWidth * 0.78 }, sg);
    sections.push(sg);
  }
  return { group: g, sections, topY: yBottom - count * secH };
}

/**
 * Expressive articulated Chalk Mind Stickman Mascot with pulsing gold 4-point star spark.
 */
export function mountMascot(parent, { x = 180, y = 1280, scale = 1.0, sparkSide = -1 } = {}) {
  const root = el("g", { transform: `translate(${x} ${y}) scale(${scale})` }, parent);
  const body = el("g", { stroke: COLORS.white, "stroke-width": "5", "stroke-linecap": "round", "stroke-linejoin": "round", fill: "none" }, root);

  const headG = el("g", {}, body);
  el("circle", { cx: 0, cy: -124, r: 24 }, headG);
  const eyeL = el("circle", { cx: -8, cy: -128, r: 2.8, fill: COLORS.white, stroke: "none" }, headG);
  const eyeR = el("circle", { cx: 8, cy: -128, r: 2.8, fill: COLORS.white, stroke: "none" }, headG);
  const mouth = el("path", { d: "M-8 -114 Q0 -107 8 -114", "stroke-width": "3.2" }, headG);

  el("line", { x1: 0, y1: -100, x2: 0, y2: -46 }, body);
  const armL = el("path", { d: "M0 -84 L-32 -58", "stroke-width": "4.8" }, body);
  const armR = el("path", { d: "M0 -84 L32 -58", "stroke-width": "4.8" }, body);
  el("path", { d: "M0 -46 L-20 0 M0 -46 L20 0" }, body);

  // Optional handheld props (wrench or clipboard)
  const wrench = el("path", { d: "M34 -102 L68 -122 M64 -130 A10 10 0 1 1 76 -116", stroke: COLORS.gold, "stroke-width": "5", opacity: "0" }, root);

  // Signature golden 4-point Chalk Mind spark
  const sx = sparkSide * 48;
  const sy = -168;
  const spark = el("g", { filter: "url(#cm-glow)" }, root);
  const sparkPath = el("path", {
    d: `M${sx} ${sy - 17} Q${sx} ${sy} ${sx + 17} ${sy} Q${sx} ${sy} ${sx} ${sy + 17} Q${sx} ${sy} ${sx - 17} ${sy} Q${sx} ${sy} ${sx} ${sy - 17} Z`,
    fill: COLORS.gold,
    stroke: COLORS.gold,
    "stroke-width": "1.8",
  }, spark);

  function pose(mode = "curious", time = 0) {
    const bob = Math.sin(time * 3.4) * 2.5;
    const sp = 0.92 + Math.sin(time * 4.2) * 0.16;
    sparkPath.setAttribute("transform", `translate(${sx} ${sy}) scale(${sp.toFixed(3)}) translate(${-sx} ${-sy})`);
    wrench.setAttribute("opacity", mode === "wrench" ? "1" : "0");

    if (mode === "amazed") {
      headG.setAttribute("transform", `translate(0 ${(bob - 2).toFixed(1)}) rotate(-6 0 -100)`);
      mouth.setAttribute("d", "M-5 -113 A5 5 0 1 0 5 -113 A5 5 0 1 0 -5 -113");
      armL.setAttribute("d", "M0 -84 L-32 -60");
      armR.setAttribute("d", `M0 -84 L38 ${(-122 + Math.sin(time * 4) * 5).toFixed(1)}`);
    } else if (mode === "point_up") {
      headG.setAttribute("transform", `translate(0 ${bob.toFixed(1)})`);
      mouth.setAttribute("d", "M-8 -114 Q0 -106 8 -114");
      armL.setAttribute("d", "M0 -84 L-28 -60");
      armR.setAttribute("d", `M0 -84 L40 ${(-126 + Math.sin(time * 5) * 4).toFixed(1)}`);
    } else if (mode === "wrench") {
      const turn = Math.sin(time * 7) * 9;
      headG.setAttribute("transform", `translate(0 ${bob.toFixed(1)})`);
      mouth.setAttribute("d", "M-8 -114 Q0 -107 8 -114");
      armL.setAttribute("d", "M0 -84 L-28 -62");
      armR.setAttribute("d", `M0 -84 L36 ${(-102 + turn).toFixed(1)}`);
      wrench.setAttribute("transform", `rotate(${(turn * 1.4).toFixed(1)} 36 -102)`);
    } else if (mode === "cheer") {
      const w = Math.sin(time * 7) * 7;
      headG.setAttribute("transform", `translate(0 ${(bob - 3).toFixed(1)})`);
      mouth.setAttribute("d", "M-9 -115 Q0 -104 9 -115");
      armL.setAttribute("d", `M0 -84 L-36 ${(-122 + w).toFixed(1)}`);
      armR.setAttribute("d", `M0 -84 L36 ${(-122 - w).toFixed(1)}`);
    } else {
      // curious chin scratch
      headG.setAttribute("transform", `translate(0 ${bob.toFixed(1)})`);
      mouth.setAttribute("d", "M-6 -113 Q0 -110 6 -113");
      armL.setAttribute("d", "M0 -84 L-28 -58");
      armR.setAttribute("d", "M0 -84 L24 -94 L12 -108");
    }
  }

  return { root, pose };
}
