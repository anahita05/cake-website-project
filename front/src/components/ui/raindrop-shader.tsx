// Aceternity UI https://ui.aceternity.com/components/raindrop-shader
/* eslint-disable @typescript-eslint/no-explicit-any -- Upstream WebGPU bindings */
"use client";

import { useEffect, useRef, type ReactNode } from "react";
import { useAnimationFrame, useInView, useReducedMotion } from "framer-motion";

export type RaindropShaderProps = {
  src: string;
  poster?: string;
  children?: ReactNode;
  className?: string;
  paused?: boolean;
  density?: number;
  dropSize?: number;
  fallSpeed?: number;
  trailLength?: number;
  refraction?: number;
  highlight?: number;
  frostBlur?: number;
  frostHaze?: number;
  tintAmount?: number;
  tintColor?: { r: number; g: number; b: number };
  wind?: boolean;
  windDirection?: number;
  windStrength?: number;
  backdropBlur?: number;
};

export const RaindropShader = ({
  src,
  poster,
  children,
  className,
  paused = false,
  backdropBlur = 0,
  density = 0.85,
  dropSize = 1.6,
  highlight = 0.9,
  refraction = 1.3,
  frostBlur = 40,
  frostHaze = 0.05,
  tintAmount = 0.08,
  tintColor = { r: 0.02, g: 0.05, b: 0.14 },
  ...options
}: RaindropShaderProps) => {
  const canvas = useRef<HTMLCanvasElement>(null);
  const visible = useInView(canvas);
  const reduced = useReducedMotion();
  const draw = useRef<((delta: number) => void) | null>(null);
  const params = useRef({});

  useEffect(() => {
    params.current = {
      ...options,
      density,
      dropSize,
      highlight,
      refraction,
      frostBlur,
      frostHaze,
      tintAmount,
      tintColor,
    };
  });

  useAnimationFrame((_, delta) => {
    if (visible && !paused && !reduced) draw.current?.(Math.min(delta, 50));
  });

  useEffect(() => {
    const target = canvas.current;
    if (!target || !visible || !("gpu" in navigator)) return;

    let disposed = false;
    let release: (() => void) | undefined;
    const image = new Image();
    image.crossOrigin = "anonymous";
    image.src = src;

    async function start(canvas: HTMLCanvasElement) {
      await image.decode();
      if (disposed) return;
      // WebGPU is not part of the DOM types in older TypeScript releases.
      const gpu = (navigator as any).gpu;
      const adapter = await gpu.requestAdapter();
      if (!adapter || disposed) return;
      const device = await adapter.requestDevice();
      if (disposed) return device.destroy();
      const context = canvas.getContext("webgpu") as any;
      const observer = new ResizeObserver(resize);
      release = () => {
        observer.disconnect();
        draw.current = null;
        canvas.style.visibility = "hidden";
        context?.unconfigure();
        device.destroy();
      };
      device.lost.then(() => {
        if (!disposed) release?.();
      });
      device.onuncapturederror = () => release?.();
      context.configure({ device, format: gpu.getPreferredCanvasFormat() });
      const state = {};
      setup(device, { state });
      let time = 0;
      let input: any;

      // Upload a cover-cropped image only when the surface size changes.
      function resize() {
        const w = canvas.clientWidth;
        const h = canvas.clientHeight;
        if (disposed || !w || !h) return;
        const scale = Math.min(devicePixelRatio, 1.5, 1600 / Math.max(w, h));
        const width = Math.round(w * scale);
        const height = Math.round(h * scale);
        if (input && canvas.width === width && canvas.height === height) return;
        canvas.width = width;
        canvas.height = height;
        const surface = document.createElement("canvas");
        surface.width = width;
        surface.height = height;
        const ctx = surface.getContext("2d")!;
        const pad = backdropBlur * scale * 4;
        const zoom = Math.max(
          (width + pad * 2) / image.width,
          (height + pad * 2) / image.height,
        );
        const dw = image.width * zoom;
        const dh = image.height * zoom;
        ctx.filter = `blur(${backdropBlur * scale}px)`;
        ctx.drawImage(image, (width - dw) / 2, (height - dh) / 2, dw, dh);
        input?.destroy();
        const usage = (window as any).GPUTextureUsage;
        input = device.createTexture({
          size: [width, height],
          format: "rgba8unorm",
          usage:
            usage.TEXTURE_BINDING | usage.COPY_DST | usage.RENDER_ATTACHMENT,
        });
        device.queue.copyExternalImageToTexture(
          { source: surface },
          { texture: input },
          [width, height],
        );
        draw.current = (delta) => {
          time += delta;
          render(device, {
            state,
            input,
            time,
            params: params.current,
            renderScale: scale,
            output: context.getCurrentTexture(),
          });
        };
        draw.current(0);
        canvas.style.visibility = "visible";
      }
      resize();
      observer.observe(canvas);
    }

    start(target).catch(() => release?.());
    return () => {
      disposed = true;
      release?.();
    };
  }, [src, visible, backdropBlur]);

  return (
    <div
      className={`relative isolate overflow-hidden bg-[#05080f] ${className ?? ""}`}
    >
      <img
        alt=""
        src={poster ?? src}
        className="pointer-events-none absolute inset-0 -z-20 size-full object-cover"
      />
      <canvas
        ref={canvas}
        aria-hidden="true"
        className="pointer-events-none invisible absolute inset-0 -z-10 size-full"
      />
      {children}
    </div>
  );
};

// Glass raindrops: simulation, trail buffers and compositing from the Figma effect.
function setup(device: any, frame: any) {
  const { GPUBufferUsage } = window as any;
  const NMAX = 1024;
  const MERGE = `diagnostic(off,derivative_uniformity);

struct Sim { a: vec4f, b: vec4f, c: vec4f };
struct Drop { a: vec4f, b: vec4f };

@group(0) @binding(0) var<uniform> s: Sim;
@group(0) @binding(1) var<storage, read> dIn: array<Drop>;
@group(0) @binding(2) var<storage, read_write> mergeTo: array<i32>;

@compute @workgroup_size(64)
fn main(@builtin(global_invocation_id) gid: vec3u) {
  let i = gid.x;
  if (i >= arrayLength(&mergeTo)) { return; }
  let count = u32(s.a.w);
  if (i >= count) { mergeTo[i] = -1; return; }
  let di = dIn[i];
  let ri = di.a.z;
  var best = -1;
  var bestR = 0.0;
  if (ri > 0.0 && s.c.x < 0.5) {
    let gi = smoothstep(0.0, 0.12, di.a.w);
    for (var j = 0u; j < count; j = j + 1u) {
      if (j == i) { continue; }
      let dj = dIn[j];
      let rj = dj.a.z;
      if (rj <= 0.0) { continue; }
      let reach = (ri * gi + rj * smoothstep(0.0, 0.12, dj.a.w)) * 0.85;
      let dd = di.a.xy - dj.a.xy;
      if (dot(dd, dd) < reach * reach && (rj > ri || (rj == ri && j < i)) && rj > bestR) {
        best = i32(j);
        bestR = rj;
      }
    }
  }
  mergeTo[i] = best;
}
`;
  const UPDATE = `diagnostic(off,derivative_uniformity);

struct Sim { a: vec4f, b: vec4f, c: vec4f };
struct Drop { a: vec4f, b: vec4f };

fn hash2(p: vec2f) -> f32 {
  var p3 = fract(vec3f(p.x, p.y, p.x) * 0.1031);
  p3 = p3 + dot(p3, p3.yzx + 33.33);
  return fract((p3.x + p3.y) * p3.z);
}
fn vnoise(p: vec2f) -> f32 {
  let i = floor(p);
  let f = fract(p);
  let w = f * f * (3.0 - 2.0 * f);
  let a = hash2(i);
  let b = hash2(i + vec2f(1.0, 0.0));
  let c = hash2(i + vec2f(0.0, 1.0));
  let d = hash2(i + vec2f(1.0, 1.0));
  return mix(mix(a, b, w.x), mix(c, d, w.x), w.y);
}

@group(0) @binding(0) var<uniform> s: Sim;
@group(0) @binding(1) var<storage, read> dIn: array<Drop>;
@group(0) @binding(2) var<storage, read> mergeTo: array<i32>;
@group(0) @binding(3) var<storage, read_write> dOut: array<Drop>;

fn pcg(v: u32) -> u32 {
  let st = v * 747796405u + 2891336453u;
  let w = ((st >> ((st >> 28u) + 4u)) ^ st) * 277803737u;
  return (w >> 22u) ^ w;
}
fn rnd(sd: ptr<function, u32>) -> f32 {
  *sd = pcg(*sd);
  return f32(*sd) / 4294967296.0;
}
fn spawn(i: u32, isInit: bool) -> Drop {
  var sd = pcg(i * 9781u + u32(s.b.w) * 6271u + 17u);
  let rM = s.b.x;
  let x = rnd(&sd) * s.a.z;
  let y = rnd(&sd);
  let r3 = rnd(&sd);
  var r = rM * (0.16 + 0.5 * r3 * r3);
  if (rnd(&sd) > 0.94) { r = r + rM * 0.35; }
  let lr = rnd(&sd);
  let life = select(4.0 + 14.0 * lr, lr * 18.0, isInit);
  let age = select(0.0, 1.0, isInit);
  return Drop(vec4f(x, y, r, age), vec4f(0.0, 0.0, life, rnd(&sd) * 100.0));
}

fn gustAt(t: f32, interval: f32) -> f32 {
  let k = floor(t / interval);
  let h1 = hash2(vec2f(k, 7.3));
  let h2 = hash2(vec2f(k, 19.1));
  let h3 = hash2(vec2f(k, 31.7));
  let start = (k + 0.05 + h1 * 0.35) * interval;
  let dur = interval * (0.25 + 0.2 * h2);
  let x = (t - start) / dur;
  let env = smoothstep(0.0, 0.3, x) * (1.0 - smoothstep(0.55, 1.0, x));
  return env * (0.6 + 0.4 * h3);
}

@compute @workgroup_size(64)
fn main(@builtin(global_invocation_id) gid: vec3u) {
  let i = gid.x;
  if (i >= arrayLength(&dOut)) { return; }
  let count = u32(s.a.w);
  let isInit = s.c.x > 0.5;
  if (i >= count) { dOut[i] = Drop(vec4f(0.0), vec4f(0.0)); return; }
  let d = dIn[i];
  if (isInit || d.a.z <= 0.0 || mergeTo[i] >= 0) { dOut[i] = spawn(i, isInit); return; }

  let rM = s.b.x;
  let dt = s.a.x;
  let t = s.a.y;
  var r = d.a.z;
  var m = r * r * r;
  var pm = d.a.xy * m;
  var vm = d.b.xy * m;
  var merged = false;
  for (var k = 0u; k < count; k = k + 1u) {
    if (mergeTo[k] == i32(i)) {
      let o = dIn[k];
      let mo = o.a.z * o.a.z * o.a.z;
      m = m + mo;
      pm = pm + o.a.xy * mo;
      vm = vm + o.b.xy * mo;
      merged = true;
    }
  }
  var pos = pm / m;
  var vel = vm / m;
  r = min(pow(m, 1.0 / 3.0), rM * 1.9);
  var life = d.b.z;
  let seed = d.b.w;
  if (merged) { life = max(life, 6.0); }

  // Wind: slow, spatially varying gusts. Pushes drops physically, never drawn.
  // Wind arrives as occasional gusts that sweep across the glass from the upwind side.
  // Between gusts wx is zero and drops fall purely under gravity and surface friction.
  let upwind = select(s.a.z - pos.x, pos.x, s.b.z >= 0.0) / max(s.a.z, 0.0001);
  let turb = 0.7 + 0.6 * vnoise(vec2f(pos.y * 3.0 + t * 0.4, pos.x * 1.5 + 4.0));
  let wx = s.b.z * gustAt(t - upwind * 0.9, max(s.c.z, 1.0)) * turb;

  // Surface pinning: drops cling until gravity (plus wind) beats friction.
  let fric = vnoise(pos * 38.0 + vec2f(seed, 0.0));
  let pinR = rM * 0.48 * (0.8 + 0.5 * fric);
  let excess = r * (1.0 + abs(wx) * 0.7) - pinR;
  var targetV = vec2f(wx * 0.02 * (r / rM), 0.0);
  if (excess > 0.0) {
    let stutter = 0.3 + 0.7 * smoothstep(0.15, 0.75, vnoise(pos * vec2f(14.0, 46.0) + vec2f(seed * 1.7, 3.1)));
    // Per-drop speed personality: a wide, skewed spread plus occasional fast "runners".
    let sv = clamp(s.c.w, 0.0, 1.0);
    let hv = fract(seed * 0.6180339 + 0.123);
    let hr = fract(seed * 0.3819660 + 0.71);
    let runner = step(1.0 - 0.14 * sv, hr) * step(0.001, sv);
    let mul = mix(1.0, exp(mix(-1.0, 0.9, hv)), sv) * (1.0 + runner * 2.2 * sv);
    let st2 = mix(stutter, 1.0, runner * 0.8);
    let spd = s.b.y * 0.16 * (0.25 + excess / rM * 1.6) * st2 * mul;
    let meander = (vnoise(vec2f(pos.y * 9.0, seed)) - 0.5) * 0.8;
    let dir = normalize(vec2f(wx * 1.3 + meander, 1.0));
    targetV = dir * spd;
  }
  vel = mix(vel, targetV, 1.0 - exp(-dt * 6.0));
  pos = pos + vel * dt;
  let sp = length(vel);
  r = r * (1.0 - dt * sp * 0.3);
  life = life - dt * select(1.0, 0.2, sp > 0.01);
  if (life < 0.0) { r = r - dt * rM * 0.3; }

  if (r < rM * 0.06 || pos.y > 1.0 + 3.0 * r || pos.y < -0.2 || pos.x < -0.1 || pos.x > s.a.z + 0.1) {
    dOut[i] = spawn(i, false);
    return;
  }
  dOut[i] = Drop(vec4f(pos, r, d.a.w + dt), vec4f(vel, life, seed));
}
`;
  const HEIGHT = `diagnostic(off,derivative_uniformity);

struct Sim { a: vec4f, b: vec4f, c: vec4f };
struct Drop { a: vec4f, b: vec4f };

@group(0) @binding(0) var<uniform> s: Sim;
struct VO {
  @builtin(position) position: vec4f,
  @location(0) l: vec2f,
  @location(1) info: vec4f,
  @location(2) back: f32,
};
@vertex fn vs_main(@location(0) corner: vec2f, @location(1) da: vec4f, @location(2) db: vec4f, @builtin(instance_index) ii: u32) -> VO {
  let needMove = false;
  let grow = smoothstep(0.0, 0.12, da.w);
  let r = da.z * grow;
  let sp = length(db.xy);
  let dir = select(vec2f(0.0, 1.0), db.xy / max(sp, 0.000001), sp > 0.0001);
  let stretch = 1.0 + clamp(sp * 6.0, 0.0, 0.7);
  let back = sp * s.a.x * 1.3;
  let ext = r * (1.0 + stretch) + back + 2.0 / max(s.c.y, 1.0);
  let w = da.xy + corner * ext;
  let live = ii < u32(s.a.w) && r > 0.0 && (!needMove || sp > 0.01);
  var o: VO;
  o.position = select(vec4f(-3.0, -3.0, 0.0, 1.0), vec4f(w.x / s.a.z * 2.0 - 1.0, 1.0 - w.y * 2.0, 0.0, 1.0), live);
  o.l = corner * ext;
  o.info = vec4f(r, dir, stretch);
  o.back = back;
  return o;
}

@fragment fn fs_main(@location(0) l: vec2f, @location(1) info: vec4f, @location(2) back: f32) -> @location(0) vec4f {
  let r = info.x;
  let dir = info.yz;
  let stretch = info.w;
  let along = dot(l, dir);
  let perp = dot(l, vec2f(-dir.y, dir.x));
  let ea = select(along * 1.08, along / stretch, along < 0.0);
  let ep = perp * (1.0 + 0.12 * clamp(along / max(r, 0.000001), -1.0, 1.0));
  let len = length(vec2f(ea, ep));
  let aa = 1.2 / max(s.c.y, 1.0);
  let cov = 1.0 - smoothstep(r - aa, r, len);
  if (cov <= 0.0 || r <= 0.0) { discard; }
  let k = min(len / r, 1.0);
  let h = sqrt(max(1.0 - k * k, 0.0)) * r;
  return vec4f(h * 1000.0, cov, 0.0, 1.0);
}
`;
  const TRAIL = `diagnostic(off,derivative_uniformity);

struct Sim { a: vec4f, b: vec4f, c: vec4f };
struct Drop { a: vec4f, b: vec4f };

@group(0) @binding(0) var<uniform> s: Sim;
struct VO {
  @builtin(position) position: vec4f,
  @location(0) l: vec2f,
  @location(1) info: vec4f,
  @location(2) back: f32,
};
@vertex fn vs_main(@location(0) corner: vec2f, @location(1) da: vec4f, @location(2) db: vec4f, @builtin(instance_index) ii: u32) -> VO {
  let needMove = true;
  let grow = smoothstep(0.0, 0.12, da.w);
  let r = da.z * grow;
  let sp = length(db.xy);
  let dir = select(vec2f(0.0, 1.0), db.xy / max(sp, 0.000001), sp > 0.0001);
  let stretch = 1.0 + clamp(sp * 6.0, 0.0, 0.7);
  let back = sp * s.a.x * 1.3;
  let ext = r * (1.0 + stretch) + back + 2.0 / max(s.c.y, 1.0);
  let w = da.xy + corner * ext;
  let live = ii < u32(s.a.w) && r > 0.0 && (!needMove || sp > 0.01);
  var o: VO;
  o.position = select(vec4f(-3.0, -3.0, 0.0, 1.0), vec4f(w.x / s.a.z * 2.0 - 1.0, 1.0 - w.y * 2.0, 0.0, 1.0), live);
  o.l = corner * ext;
  o.info = vec4f(r, dir, stretch);
  o.back = back;
  return o;
}

@fragment fn fs_main(@location(0) l: vec2f, @location(1) info: vec4f, @location(2) back: f32) -> @location(0) vec4f {
  let r = info.x;
  let dir = info.yz;
  let along = clamp(dot(l, dir), -back, 0.0);
  let v = 1.0 - smoothstep(r * 0.4, r * 0.75, length(l - dir * along));
  if (v <= 0.0) { discard; }
  return vec4f(v, 0.0, 0.0, 1.0);
}
`;
  const FADE = `diagnostic(off,derivative_uniformity);

struct VsIn { @location(0) pos: vec2f, @location(1) uv: vec2f };
struct VsOut { @builtin(position) position: vec4f, @location(0) uv: vec2f };
@vertex fn vs_main(in: VsIn) -> VsOut {
  var out: VsOut;
  out.position = vec4f(in.pos, 0.0, 1.0);
  out.uv = in.uv;
  return out;
}

struct F { v: vec4f };
@group(0) @binding(0) var<uniform> f: F;
@group(0) @binding(1) var samp: sampler;
@group(0) @binding(2) var prevTex: texture_2d<f32>;
@fragment fn fs_main(@location(0) uv: vec2f) -> @location(0) vec4f {
  let p = textureSample(prevTex, samp, uv);
  return vec4f(p.x * f.v.x, 0.0, 0.0, 1.0);
}
`;
  const COMPOSITE = `diagnostic(off,derivative_uniformity);

struct VsIn { @location(0) pos: vec2f, @location(1) uv: vec2f };
struct VsOut { @builtin(position) position: vec4f, @location(0) uv: vec2f };
@vertex fn vs_main(in: VsIn) -> VsOut {
  var out: VsOut;
  out.position = vec4f(in.pos, 0.0, 1.0);
  out.uv = in.uv;
  return out;
}

fn hash2(p: vec2f) -> f32 {
  var p3 = fract(vec3f(p.x, p.y, p.x) * 0.1031);
  p3 = p3 + dot(p3, p3.yzx + 33.33);
  return fract((p3.x + p3.y) * p3.z);
}
fn vnoise(p: vec2f) -> f32 {
  let i = floor(p);
  let f = fract(p);
  let w = f * f * (3.0 - 2.0 * f);
  let a = hash2(i);
  let b = hash2(i + vec2f(1.0, 0.0));
  let c = hash2(i + vec2f(0.0, 1.0));
  let d = hash2(i + vec2f(1.0, 1.0));
  return mix(mix(a, b, w.x), mix(c, d, w.x), w.y);
}

struct U { v0: vec4f, p1: vec4f, p2: vec4f, tintColor: vec4f, vig: vec4f, vigColor: vec4f };
@group(0) @binding(0) var<uniform> u: U;
@group(0) @binding(1) var samp: sampler;
@group(0) @binding(2) var inputTex: texture_2d<f32>;
@group(0) @binding(3) var heightTex: texture_2d<f32>;
@group(0) @binding(4) var trailTex: texture_2d<f32>;

fn sampleInput(p: vec2f) -> vec4f {
  return textureSampleLevel(inputTex, samp, clamp(p, vec2f(0.0), vec2f(1.0)), 0.0);
}

// Resting mist droplets that bead up and slowly evaporate: x = height, y = coverage.
fn staticLayer(p: vec2f, t: f32, prob: f32, aaP: f32, seed: f32) -> vec2f {
  let id = floor(p);
  let f = fract(p) - 0.5;
  let h1 = hash2(id + seed * 3.7);
  let h2 = hash2(id + seed * 3.7 + 31.7);
  let h3 = hash2(id + seed * 3.7 + 71.3);
  let h4 = hash2(id + seed * 3.7 + 113.9);
  let c = (vec2f(h1, h2) - 0.5) * 0.55;
  let d = f - c;
  let ph = fract(t * 0.06 * (0.6 + 0.8 * h3) + h4 * 7.0);
  let life = smoothstep(0.0, 0.04, ph) * (1.0 - smoothstep(0.55, 1.0, ph));
  let on = step(1.0 - prob, h4) * step(0.001, life);
  let r = max((0.07 + 0.15 * h3 * h3) * sqrt(life), 0.0001);
  let len = length(d);
  let mask = (1.0 - smoothstep(r - aaP, r, len)) * on;
  let k = len / r;
  return vec2f(sqrt(max(1.0 - k * k, 0.0)) * r * on, mask);
}
// Tiny beads left behind inside fresh trails; they shrink as the trail fogs over.
fn beadLayer(p: vec2f, aaP: f32, trail: f32) -> vec2f {
  let id = floor(p);
  let f = fract(p) - 0.5;
  let h1 = hash2(id + 211.0);
  let h2 = hash2(id + 241.7);
  let h3 = hash2(id + 271.3);
  let h4 = hash2(id + 307.9);
  let d = f - (vec2f(h1, h2) - 0.5) * 0.5;
  let rr = (0.08 + 0.12 * h3) * clamp((trail - 0.12) * 1.5, 0.0, 1.0);
  let on = step(0.45, h4) * step(0.01, rr);
  let r = max(rr, 0.0001);
  let len = length(d);
  let mask = (1.0 - smoothstep(r - aaP, r, len)) * on;
  let k = len / r;
  return vec2f(sqrt(max(1.0 - k * k, 0.0)) * r * on, mask);
}
fn mist(p: vec2f, t: f32, aaP: f32, dens: f32, trail: f32) -> vec2f {
  let wipe = 1.0 - clamp(trail * 1.6, 0.0, 1.0);
  let sA = staticLayer(p * 1.3 + vec2f(11.0, 7.0), t, mix(0.2, 0.8, dens), aaP * 1.3, 1.0);
  let sB = staticLayer(p * 2.7 + vec2f(3.0, 5.0), t, mix(0.25, 0.92, dens), aaP * 2.7, 2.0);
  let bd = beadLayer(p * 2.1 + vec2f(5.0, 9.0), aaP * 2.1, trail);
  let h = max(max(sA.x / 1.3, sB.x / 2.7) * wipe, bd.x / 2.1);
  let m = max(max(sA.y, sB.y) * wipe, bd.y);
  return vec2f(h, m);
}

@fragment fn fs_main(@location(0) uv: vec2f) -> @location(0) vec4f {
  let t = u.v0.x;
  let dims = max(u.v0.yz, vec2f(1.0));
  let rs = max(u.v0.w, 0.0001);
  let dens = u.p1.x;
  let refraction = u.p1.y;
  let rM = max(u.p1.z, 0.0005);
  let highlight = u.p1.w;
  let frostBlur = u.p2.x;
  let frostHaze = u.p2.y;
  let tintAmount = u.p2.z;
  let aspect = u.p2.w;
  let tintColor = u.tintColor;

  let hd = vec2i(textureDimensions(heightTex));
  let px = clamp(vec2i(uv * vec2f(hd)), vec2i(0), hd - vec2i(1));
  let sC = textureLoad(heightTex, px, 0);
  let sR = textureLoad(heightTex, min(px + vec2i(1, 0), hd - vec2i(1)), 0);
  let sD = textureLoad(heightTex, min(px + vec2i(0, 1), hd - vec2i(1)), 0);
  let trail = clamp(textureSample(trailTex, samp, uv).x, 0.0, 1.0);

  let cellW = rM * 5.0;
  let p = vec2f(uv.x * aspect, uv.y) / cellW;
  let aaP = 1.0 / (dims.y * cellW);
  let mC = mist(p, t, aaP, dens, trail);
  let mR = mist(p + vec2f(aaP, 0.0), t, aaP, dens, trail);
  let mD = mist(p + vec2f(0.0, aaP), t, aaP, dens, trail);
  let hC = max(sC.x / 1000.0, mC.x * cellW);
  let hR = max(sR.x / 1000.0, mR.x * cellW);
  let hD = max(sD.x / 1000.0, mD.x * cellW);
  var g = vec2f(hR - hC, hD - hC) * dims.y;
  let gl = length(g);
  g = g * min(1.0, 4.0 / max(gl, 0.00001));
  let gm = length(g);
  let cov = clamp(max(sC.y, mC.y), 0.0, 1.0);

  // Lens refraction: water shows a minified, inverted, sharp view of what's behind.
  let offUv = -g * refraction * 2.75 * rM * cov / vec2f(aspect, 1.0);
  let sharp = sampleInput(uv + offUv);

  // Frosted glass.
  let R = frostBlur * rs;
  let pix = floor(uv * dims);
  let jit = hash2(pix) * 6.2831853;
  var acc = vec4f(0.0);
  for (var i = 0; i < 32; i++) {
    let fi = f32(i) + 0.5;
    let rad = sqrt(fi / 32.0) * R;
    let ang = fi * 2.3999632 + jit;
    acc = acc + sampleInput(uv + vec2f(cos(ang), sin(ang)) * rad / dims);
  }
  let blur = acc / 32.0;
  let grain = (hash2(pix + 7.13) - 0.5) * 0.035 * clamp(frostBlur / 6.0, 0.0, 1.0);
  let frostRgb = mix(blur.rgb, vec3f(blur.a), frostHaze * 0.5) + vec3f(grain * blur.a);
  let frost = vec4f(frostRgb, blur.a);

  let clr = clamp(max(cov, trail * 0.92), 0.0, 1.0);
  let c = mix(frost, sharp, clr);
  let a = c.a;

  let n = normalize(vec3f(-g, 1.0));
  let L = normalize(vec3f(-0.45, -0.75, 0.6));
  let Hh = normalize(L + vec3f(0.0, 0.0, 1.0));
  let spec = pow(max(dot(n, Hh), 0.0), 80.0) * cov;
  let catchLight = pow(max(dot(n, normalize(vec3f(0.35, 0.85, 0.5))), 0.0), 6.0) * cov * 0.12;
  let dark = smoothstep(1.4, 4.0, gm) * cov;

  var rgb = c.rgb * (1.0 - dark * 0.5);
  let ta = clamp(tintAmount * tintColor.a, 0.0, 1.0);
  rgb = rgb * (1.0 - ta) + tintColor.rgb * ta * a;
  rgb = rgb + vec3f((spec * 1.4 + catchLight) * highlight) * a;
  // Optional cinematic vignette, elliptical to the frame.
  let vr = length((uv - 0.5) * 2.0) / 1.41421356;
  let e0 = 1.0 - clamp(u.vig.y, 0.0, 1.0);
  let e1 = e0 + mix(0.05, 1.0, clamp(u.vig.z, 0.0, 1.0));
  let vAmt = smoothstep(e0, e1, vr) * clamp(u.vig.x, 0.0, 1.0) * u.vigColor.a;
  rgb = mix(rgb, u.vigColor.rgb * a, vAmt);
  rgb = clamp(rgb, vec3f(0.0), vec3f(a));
  return vec4f(rgb, a);
}
`;
  // a: dt, time, aspect, count | b: rMax, fallSpeed, windX, frameIdx | c: init, dimsY, 0, 0
  frame.state.NMAX = NMAX;
  frame.state.mergePipe = device.createComputePipeline({
    layout: "auto",
    compute: {
      module: device.createShaderModule({ code: MERGE }),
      entryPoint: "main",
    },
  });
  frame.state.updatePipe = device.createComputePipeline({
    layout: "auto",
    compute: {
      module: device.createShaderModule({ code: UPDATE }),
      entryPoint: "main",
    },
  });
  const maxBlend = {
    color: { operation: "max", srcFactor: "one", dstFactor: "one" },
    alpha: { operation: "max", srcFactor: "one", dstFactor: "one" },
  };
  const dropBuffers = [
    {
      arrayStride: 16,
      stepMode: "vertex",
      attributes: [{ shaderLocation: 0, format: "float32x2", offset: 0 }],
    },
    {
      arrayStride: 32,
      stepMode: "instance",
      attributes: [
        { shaderLocation: 1, format: "float32x4", offset: 0 },
        { shaderLocation: 2, format: "float32x4", offset: 16 },
      ],
    },
  ];
  const heightMod = device.createShaderModule({ code: HEIGHT });
  frame.state.heightPipe = device.createRenderPipeline({
    layout: "auto",
    vertex: { module: heightMod, entryPoint: "vs_main", buffers: dropBuffers },
    fragment: {
      module: heightMod,
      entryPoint: "fs_main",
      targets: [{ format: "rgba16float", blend: maxBlend }],
    },
    primitive: { topology: "triangle-list" },
  });
  const trailMod = device.createShaderModule({ code: TRAIL });
  frame.state.trailPipe = device.createRenderPipeline({
    layout: "auto",
    vertex: { module: trailMod, entryPoint: "vs_main", buffers: dropBuffers },
    fragment: {
      module: trailMod,
      entryPoint: "fs_main",
      targets: [{ format: "rgba16float", blend: maxBlend }],
    },
    primitive: { topology: "triangle-list" },
  });
  const quadLayout = [
    {
      arrayStride: 16,
      attributes: [
        { shaderLocation: 0, format: "float32x2", offset: 0 },
        { shaderLocation: 1, format: "float32x2", offset: 8 },
      ],
    },
  ];
  const fadeMod = device.createShaderModule({ code: FADE });
  frame.state.fadePipe = device.createRenderPipeline({
    layout: "auto",
    vertex: { module: fadeMod, entryPoint: "vs_main", buffers: quadLayout },
    fragment: {
      module: fadeMod,
      entryPoint: "fs_main",
      targets: [{ format: "rgba16float" }],
    },
    primitive: { topology: "triangle-list" },
  });
  frame.state.compMod = device.createShaderModule({ code: COMPOSITE });
  frame.state.compPipe = null;
  frame.state.compFormat = null;
  frame.state.quadLayout = quadLayout;
  frame.state.quad = device.createBuffer({
    size: 6 * 4 * 4,
    usage: GPUBufferUsage.VERTEX,
    mappedAtCreation: true,
  });
  new Float32Array(frame.state.quad.getMappedRange()).set([
    -1, -1, 0, 1, 1, -1, 1, 1, -1, 1, 0, 0, -1, 1, 0, 0, 1, -1, 1, 1, 1, 1, 1,
    0,
  ]);
  frame.state.quad.unmap();
  frame.state.drops = [
    device.createBuffer({
      size: NMAX * 32,
      usage: GPUBufferUsage.STORAGE | GPUBufferUsage.VERTEX,
    }),
    device.createBuffer({
      size: NMAX * 32,
      usage: GPUBufferUsage.STORAGE | GPUBufferUsage.VERTEX,
    }),
  ];
  frame.state.mergeBuf = device.createBuffer({
    size: NMAX * 4,
    usage: GPUBufferUsage.STORAGE,
  });
  frame.state.simU = device.createBuffer({
    size: 48,
    usage: GPUBufferUsage.UNIFORM | GPUBufferUsage.COPY_DST,
  });
  frame.state.compU = device.createBuffer({
    size: 96,
    usage: GPUBufferUsage.UNIFORM | GPUBufferUsage.COPY_DST,
  });
  frame.state.fadeU = device.createBuffer({
    size: 16,
    usage: GPUBufferUsage.UNIFORM | GPUBufferUsage.COPY_DST,
  });
  frame.state.sampler = device.createSampler({
    magFilter: "linear",
    minFilter: "linear",
    addressModeU: "clamp-to-edge",
    addressModeV: "clamp-to-edge",
  });
  frame.state.flip = 0;
  frame.state.trailFlip = 0;
  frame.state.frameIdx = 0;
  frame.state.initialized = false;
  frame.state.lastTime = -1;
  frame.state.texW = 0;
  frame.state.texH = 0;
}
function render(device: any, frame: any) {
  const { GPUTextureUsage } = window as any;
  if (frame.input == null) {
    return;
  }
  const st = frame.state;
  const params = frame.params || {};
  function num(name: string, fallback: number) {
    const v = Number(params[name]);
    return Number.isFinite(v) ? v : fallback;
  }
  function fin(v: unknown, fallback: number) {
    const n = Number(v);
    return Number.isFinite(n) ? n : fallback;
  }
  const out = frame.output;
  const w = Math.max(1, Math.round(fin(out.physicalWidth, fin(out.width, 1))));
  const h = Math.max(1, Math.round(fin(out.physicalHeight, fin(out.height, 1))));
  if (st.texW !== w || st.texH !== h) {
    if (st.heightTex) {
      st.heightTex.destroy();
    }
    if (st.trailTex) {
      st.trailTex[0].destroy();
      st.trailTex[1].destroy();
    }
    const usage =
      GPUTextureUsage.RENDER_ATTACHMENT | GPUTextureUsage.TEXTURE_BINDING;
    st.heightTex = device.createTexture({
      size: [w, h, 1],
      format: "rgba16float",
      usage: usage,
    });
    const tw = Math.max(1, Math.ceil(w / 2));
    const th = Math.max(1, Math.ceil(h / 2));
    st.trailTex = [
      device.createTexture({
        size: [tw, th, 1],
        format: "rgba16float",
        usage: usage,
      }),
      device.createTexture({
        size: [tw, th, 1],
        format: "rgba16float",
        usage: usage,
      }),
    ];
    st.texW = w;
    st.texH = h;
  }
  const time = fin(frame.time, 0) * 0.001;
  let dt = 0;
  if (st.lastTime >= 0) {
    dt = Math.min(Math.max(time - st.lastTime, 0), 0.05);
  }
  st.lastTime = time;
  const aspect = w / h;
  const density = Math.min(Math.max(num("density", 0.75), 0), 1);
  const count = Math.round(150 + (st.NMAX - 150) * density);
  const rMax = Math.max(num("dropSize", 1.4), 0.05) / 100;
  const windOn = params.wind === true;
  const windX = windOn ? num("windStrength", 0.5) * num("windDirection", 0.6) : 0;
  const isInit = st.initialized ? 0 : 1;
  st.initialized = true;
  st.frameIdx = (st.frameIdx + 1) % 8000000;
  device.queue.writeBuffer(
    st.simU,
    0,
    new Float32Array([
      dt,
      time,
      aspect,
      count,
      rMax,
      num("fallSpeed", 1),
      windX,
      st.frameIdx,
      isInit,
      h,
      num("gustInterval", 9),
      num("speedVariation", 0.7),
    ]),
  );
  const tint = params.tintColor || {};
  const vc = params.vignetteColor || {};
  device.queue.writeBuffer(
    st.compU,
    0,
    new Float32Array([
      time,
      w,
      h,
      fin(frame.renderScale, 1),
      density,
      num("refraction", 1),
      rMax,
      num("highlight", 0.6),
      num("frostBlur", 16),
      num("frostHaze", 0.12),
      num("tintAmount", 0.1),
      aspect,
      fin(tint.r, 0.02),
      fin(tint.g, 0.03),
      fin(tint.b, 0.06),
      fin(tint.a, 1),
      params.vignette === true ? num("vignetteAmount", 0.6) : 0,
      num("vignetteSize", 0.5),
      num("vignetteSoftness", 0.6),
      aspect,
      fin(vc.r, 0),
      fin(vc.g, 0),
      fin(vc.b, 0),
      fin(vc.a, 1),
    ]),
  );
  const trailL = Math.min(Math.max(num("trailLength", 0.5), 0), 1);
  const tau = 0.4 + trailL * trailL * 14;
  device.queue.writeBuffer(
    st.fadeU,
    0,
    new Float32Array([trailL <= 0 ? 0 : Math.exp(-dt / tau), 0, 0, 0]),
  );
  const cur = st.drops[st.flip];
  const next = st.drops[1 - st.flip];
  st.flip = 1 - st.flip;
  const trailPrev = st.trailTex[st.trailFlip];
  const trailNext = st.trailTex[1 - st.trailFlip];
  st.trailFlip = 1 - st.trailFlip;
  const encoder = device.createCommandEncoder();
  const cpass = encoder.beginComputePass();
  cpass.setPipeline(st.mergePipe);
  cpass.setBindGroup(
    0,
    device.createBindGroup({
      layout: st.mergePipe.getBindGroupLayout(0),
      entries: [
        { binding: 0, resource: { buffer: st.simU } },
        { binding: 1, resource: { buffer: cur } },
        { binding: 2, resource: { buffer: st.mergeBuf } },
      ],
    }),
  );
  cpass.dispatchWorkgroups(Math.ceil(st.NMAX / 64));
  cpass.setPipeline(st.updatePipe);
  cpass.setBindGroup(
    0,
    device.createBindGroup({
      layout: st.updatePipe.getBindGroupLayout(0),
      entries: [
        { binding: 0, resource: { buffer: st.simU } },
        { binding: 1, resource: { buffer: cur } },
        { binding: 2, resource: { buffer: st.mergeBuf } },
        { binding: 3, resource: { buffer: next } },
      ],
    }),
  );
  cpass.dispatchWorkgroups(Math.ceil(st.NMAX / 64));
  cpass.end();
  const hpass = encoder.beginRenderPass({
    colorAttachments: [
      {
        view: st.heightTex.createView(),
        loadOp: "clear",
        clearValue: { r: 0, g: 0, b: 0, a: 0 },
        storeOp: "store",
      },
    ],
  });
  hpass.setPipeline(st.heightPipe);
  hpass.setBindGroup(
    0,
    device.createBindGroup({
      layout: st.heightPipe.getBindGroupLayout(0),
      entries: [{ binding: 0, resource: { buffer: st.simU } }],
    }),
  );
  hpass.setVertexBuffer(0, st.quad);
  hpass.setVertexBuffer(1, next);
  hpass.draw(6, st.NMAX);
  hpass.end();
  const tpass = encoder.beginRenderPass({
    colorAttachments: [
      {
        view: trailNext.createView(),
        loadOp: "clear",
        clearValue: { r: 0, g: 0, b: 0, a: 0 },
        storeOp: "store",
      },
    ],
  });
  tpass.setPipeline(st.fadePipe);
  tpass.setBindGroup(
    0,
    device.createBindGroup({
      layout: st.fadePipe.getBindGroupLayout(0),
      entries: [
        { binding: 0, resource: { buffer: st.fadeU } },
        { binding: 1, resource: st.sampler },
        { binding: 2, resource: trailPrev.createView() },
      ],
    }),
  );
  tpass.setVertexBuffer(0, st.quad);
  tpass.draw(6);
  tpass.setPipeline(st.trailPipe);
  tpass.setBindGroup(
    0,
    device.createBindGroup({
      layout: st.trailPipe.getBindGroupLayout(0),
      entries: [{ binding: 0, resource: { buffer: st.simU } }],
    }),
  );
  tpass.setVertexBuffer(0, st.quad);
  tpass.setVertexBuffer(1, next);
  tpass.draw(6, st.NMAX);
  tpass.end();
  if (st.compPipe == null || st.compFormat !== out.format) {
    st.compPipe = device.createRenderPipeline({
      layout: "auto",
      vertex: {
        module: st.compMod,
        entryPoint: "vs_main",
        buffers: st.quadLayout,
      },
      fragment: {
        module: st.compMod,
        entryPoint: "fs_main",
        targets: [{ format: out.format }],
      },
      primitive: { topology: "triangle-list" },
    });
    st.compFormat = out.format;
  }
  const opass = encoder.beginRenderPass({
    colorAttachments: [
      {
        view: out.createView(),
        loadOp: "clear",
        clearValue: { r: 0, g: 0, b: 0, a: 0 },
        storeOp: "store",
      },
    ],
  });
  opass.setPipeline(st.compPipe);
  opass.setBindGroup(
    0,
    device.createBindGroup({
      layout: st.compPipe.getBindGroupLayout(0),
      entries: [
        { binding: 0, resource: { buffer: st.compU } },
        { binding: 1, resource: st.sampler },
        { binding: 2, resource: frame.input.createView() },
        { binding: 3, resource: st.heightTex.createView() },
        { binding: 4, resource: trailNext.createView() },
      ],
    }),
  );
  opass.setVertexBuffer(0, st.quad);
  opass.draw(6);
  opass.end();
  device.queue.submit([encoder.finish()]);
}


