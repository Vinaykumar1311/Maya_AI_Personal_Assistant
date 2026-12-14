import { useEffect, useRef } from "react";

type OrbState =
  | "idle"
  | "ready"
  | "listening"
  | "thinking"
  | "processing"
  | "speaking"
  | "muted"
  | "tool"
  | "error"
  | "offline";

const STATE_LABEL: Record<OrbState, string> = {
  idle: "READY",
  ready: "READY",
  listening: "LISTENING",
  thinking: "THINKING",
  processing: "PROCESSING",
  speaking: "SPEAKING",
  muted: "MUTED",
  tool: "EXECUTING",
  error: "ERROR",
  offline: "OFFLINE",
};

const PALETTE: Record<OrbState, string[]> = {
  idle: ["#22d3ee", "#a78bfa"],
  ready: ["#22d3ee", "#a78bfa"],
  listening: ["#34e0a1", "#22d3ee"],
  thinking: ["#a78bfa", "#e879f9"],
  processing: ["#a78bfa", "#e879f9"],
  speaking: ["#67e8f9", "#22d3ee"],
  muted: ["#64748b", "#94a3b8"],
  tool: ["#fbbf24", "#22d3ee"],
  error: ["#ff5d6c", "#a78bfa"],
  offline: ["#64748b", "#94a3b8"],
};

const BASE_AMP: Record<OrbState, number> = {
  idle: 0.06,
  ready: 0.06,
  listening: 0.08,
  thinking: 0.16,
  processing: 0.16,
  speaking: 0.3,
  muted: 0.03,
  tool: 0.14,
  error: 0.1,
  offline: 0.03,
};

type Props = {
  state?: OrbState;
  detail?: string;
  activity?: string;
  activityStatus?: "ok" | "error";
};

function hexToRgba(hex: string, alpha: number): string {
  const value = (hex || "#22d3ee").replace("#", "");
  const full =
    value.length === 3
      ? value[0] + value[0] + value[1] + value[1] + value[2] + value[2]
      : value;
  const num = parseInt(full, 16);
  const r = (num >> 16) & 255;
  const g = (num >> 8) & 255;
  const b = num & 255;
  return `rgba(${r},${g},${b},${alpha})`;
}

export default function MayaOrb({ state = "idle", detail, activity, activityStatus }: Props) {
  const coreRef = useRef<HTMLCanvasElement | null>(null);
  const waveRef = useRef<HTMLCanvasElement | null>(null);
  const stageRef = useRef<HTMLDivElement | null>(null);
  const stateElRef = useRef<HTMLDivElement | null>(null);
  const activityElRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const core = coreRef.current;
    const wave = waveRef.current;
    if (!core) return;
    const ctx = core.getContext("2d");
    if (!ctx) return;
    const wctx = wave ? wave.getContext("2d") : null;

    let currentState: OrbState = state;
    let level = 0;
    let amp = 0;
    let pulses = 0;
    let active = true;
    let reduced = false;
    let raf = 0;
    let lastTs = 0;
    let elapsed = 0;
    let frames = 0;
    let windowFrames = 0;
    let windowStart = 0;
    let dpr = 1;
    const particles: { angle: number; radius: number; speed: number; size: number; depth: number }[] = [];
    for (let i = 0; i < 46; i += 1) {
      particles.push({
        angle: Math.random() * Math.PI * 2,
        radius: 1.12 + Math.random() * 0.95,
        speed: (0.05 + Math.random() * 0.16) * (Math.random() < 0.5 ? -1 : 1),
        size: 0.6 + Math.random() * 1.5,
        depth: 0.35 + Math.random() * 0.65,
      });
    }

    const approach = (current: number, target: number, rate: number) =>
      current + (target - current) * Math.min(1, rate);

    const ring = (cx: number, cy: number, radius: number, start: number, span: number, color: string, width: number, alpha: number) => {
      ctx.beginPath();
      ctx.strokeStyle = color;
      ctx.globalAlpha = alpha;
      ctx.lineWidth = width;
      ctx.arc(cx, cy, radius, start, start + span);
      ctx.stroke();
      ctx.globalAlpha = 1;
    };

    const resize = () => {
      if (!core || !ctx) return;
      const rect = core.getBoundingClientRect();
      dpr = Math.min(2, window.devicePixelRatio || 1);
      const w = Math.max(120, Math.round(rect.width));
      const h = Math.max(120, Math.round(rect.height));
      core.width = Math.round(w * dpr);
      core.height = Math.round(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      if (wave && wctx) {
        const wr = wave.getBoundingClientRect();
        const ww = Math.max(80, Math.round(wr.width));
        const wh = Math.max(20, Math.round(wr.height));
        wave.width = Math.round(ww * dpr);
        wave.height = Math.round(wh * dpr);
        wctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      }
      if (reduced) drawFrame(0);
    };

    const drawFrame = (dt: number) => {
      if (!ctx || !core) return;
      const w = core.width / dpr;
      const h = core.height / dpr;
      ctx.clearRect(0, 0, w, h);
      const cx = w / 2;
      const cy = h * 0.46;
      const palette = PALETTE[currentState] || PALETTE.idle;
      const main = palette[0];
      const second = palette[1];
      const base = BASE_AMP[currentState] || 0.06;
      const target = Math.max(level * 0.9, base) + pulses;
      amp = approach(amp, Math.min(1, target), dt * 7);
      pulses = Math.max(0, pulses - dt * 1.8);

      const size = Math.min(w, h);
      let radius = size * 0.155 * (1 + amp * 0.1 + 0.018 * Math.sin(elapsed * 1.1));
      if (currentState === "speaking") radius *= 1 + amp * 0.16;

      const glow = ctx.createRadialGradient(cx, cy, radius * 0.4, cx, cy, radius * 2.4);
      glow.addColorStop(0, hexToRgba(main, 0.22 + amp * 0.18));
      glow.addColorStop(0.55, hexToRgba(second, 0.07 + amp * 0.06));
      glow.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = glow;
      ctx.beginPath();
      ctx.arc(cx, cy, radius * 2.4, 0, Math.PI * 2);
      ctx.fill();

      const ticks = 56;
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(elapsed * 0.08);
      for (let t = 0; t < ticks; t += 1) {
        const a = (t / ticks) * Math.PI * 2;
        const inner = radius * 1.95;
        const outer = inner + (t % 7 === 0 ? radius * 0.16 : radius * 0.07);
        ctx.beginPath();
        ctx.strokeStyle = hexToRgba(main, t % 7 === 0 ? 0.35 : 0.14);
        ctx.lineWidth = 1;
        ctx.moveTo(Math.cos(a) * inner, Math.sin(a) * inner);
        ctx.lineTo(Math.cos(a) * outer, Math.sin(a) * outer);
        ctx.stroke();
      }
      ctx.restore();

      const speed =
        currentState === "thinking" ? 1.7 : currentState === "speaking" ? 1.25 : 0.55;
      ring(cx, cy, radius * 1.28, elapsed * speed * 0.6, Math.PI * 0.9, main, 1.6, 0.75);
      ring(cx, cy, radius * 1.28, elapsed * speed * 0.6 + Math.PI, Math.PI * 0.42, second, 1.2, 0.5);
      ring(cx, cy, radius * 1.55, -elapsed * speed * 0.4, Math.PI * 0.65, second, 1.2, 0.45);
      ring(cx, cy, radius * 1.86, elapsed * speed * 0.25, Math.PI * 1.25, main, 1, 0.25);

      if (currentState === "listening") {
        for (let r = 0; r < 2; r += 1) {
          const phase = (elapsed * 0.55 + r * 0.5) % 1;
          const rr = radius * (1.15 + phase * 1.1);
          ring(cx, cy, rr, 0, Math.PI * 2, main, 1.2, (1 - phase) * (0.18 + amp * 0.35));
        }
      }

      const grad = ctx.createRadialGradient(
        cx - radius * 0.35,
        cy - radius * 0.4,
        radius * 0.1,
        cx,
        cy,
        radius,
      );
      grad.addColorStop(0, "#f0feff");
      grad.addColorStop(0.35, hexToRgba(main, 0.95));
      grad.addColorStop(0.75, hexToRgba(second, 0.85));
      grad.addColorStop(1, hexToRgba(second, 0.35));
      ctx.beginPath();
      ctx.fillStyle = grad;
      ctx.arc(cx, cy, radius, 0, Math.PI * 2);
      ctx.fill();

      ctx.beginPath();
      ctx.strokeStyle = "rgba(255,255,255,0.5)";
      ctx.lineWidth = 1.2;
      ctx.arc(cx, cy, radius * 0.62, 0, Math.PI * 2);
      ctx.stroke();
      ctx.beginPath();
      ctx.fillStyle = "rgba(255,255,255,0.85)";
      ctx.arc(cx - radius * 0.28, cy - radius * 0.32, radius * 0.13, 0, Math.PI * 2);
      ctx.fill();

      for (let i = 0; i < particles.length; i += 1) {
        const p = particles[i];
        const angle = p.angle + elapsed * p.speed;
        const dist = radius * p.radius * (1 + amp * 0.12);
        const px = cx + Math.cos(angle) * dist;
        const py = cy + Math.sin(angle) * dist * 0.86;
        ctx.beginPath();
        ctx.fillStyle =
          i % 3 === 0 ? "rgba(255,255,255,0.75)" : hexToRgba(main, 0.4 + p.depth * 0.45);
        ctx.arc(px, py, p.size * (1 + amp * 0.4), 0, Math.PI * 2);
        ctx.fill();
      }
    };

    const drawWave = () => {
      if (!wctx || !wave) return;
      const w = wave.width / dpr;
      const h = wave.height / dpr;
      wctx.clearRect(0, 0, w, h);
      const bars = 40;
      const gap = w / bars;
      const mid = (bars - 1) / 2;
      const palette = PALETTE[currentState] || PALETTE.idle;
      for (let i = 0; i < bars; i += 1) {
        const env = Math.pow(1 - Math.abs(i - mid) / mid, 0.75);
        const shimmer = 0.55 + 0.45 * Math.sin(elapsed * 4 + i * 0.7);
        const idle = currentState === "offline" ? 1 : 2.4 + 1.6 * Math.sin(elapsed * 1.4 + i * 0.5);
        const bar = Math.max(1.5, Math.min(h - 2, idle + amp * (h - 6) * env * shimmer));
        wctx.fillStyle = hexToRgba(i % 4 === 0 ? palette[1] : palette[0], 0.35 + env * 0.55);
        wctx.beginPath();
        if (typeof (wctx as CanvasRenderingContext2D).roundRect === "function") {
          (wctx as CanvasRenderingContext2D).roundRect(i * gap + 1, h / 2 - bar / 2, Math.max(2, gap - 2.4), bar, 2);
        } else {
          wctx.rect(i * gap + 1, h / 2 - bar / 2, Math.max(2, gap - 2.4), bar);
        }
        wctx.fill();
      }
    };

    const loop = (ts: number) => {
      raf = window.requestAnimationFrame(loop);
      if (!lastTs) lastTs = ts;
      const dt = Math.min(0.05, (ts - lastTs) / 1000) || 0.016;
      lastTs = ts;
      elapsed += dt;
      frames += 1;
      windowFrames += 1;
      if (!windowStart) windowStart = ts;
      if (ts - windowStart >= 1000) {
        windowFrames = 0;
        windowStart = ts;
      }
      drawFrame(dt);
      drawWave();
    };

    const syncLoop = () => {
      if (reduced || !active || document.hidden) {
        if (raf) {
          window.cancelAnimationFrame(raf);
          raf = 0;
          lastTs = 0;
        }
        if (reduced) {
          drawFrame(0.016);
          drawWave();
        }
      } else {
        if (!raf) {
          lastTs = 0;
          raf = window.requestAnimationFrame(loop);
        }
      }
    };

    const media = window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : null;
    reduced = !!(media && media.matches);
    if (media && media.addEventListener) {
      media.addEventListener("change", (event) => {
        reduced = !!event.matches;
        syncLoop();
      });
    }

    resize();
    let observer: ResizeObserver | null = null;
    if (window.ResizeObserver && core) {
      observer = new ResizeObserver(() => resize());
      observer.observe(core);
    } else {
      window.addEventListener("resize", resize);
    }
    const onVisibility = () => syncLoop();
    document.addEventListener("visibilitychange", onVisibility);

    currentState = state;
    if (stageRef.current) stageRef.current.dataset.state = state;
    if (stateElRef.current) stateElRef.current.textContent = STATE_LABEL[state] || state.toUpperCase();
    syncLoop();

    return () => {
      active = false;
      if (raf) window.cancelAnimationFrame(raf);
      if (observer) observer.disconnect();
      else window.removeEventListener("resize", resize);
      document.removeEventListener("visibilitychange", onVisibility);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Update state when prop changes
  useEffect(() => {
    const stage = stageRef.current;
    const stateEl = stateElRef.current;
    const s = state as OrbState;
    if (stage) stage.dataset.state = s;
    if (stateEl) stateEl.textContent = STATE_LABEL[s] || s.toUpperCase();
  }, [state]);

  useEffect(() => {
    if (activityElRef.current) {
      const el = activityElRef.current;
      if (!activity) {
        el.hidden = true;
        el.textContent = "";
        el.className = "presence-activity";
      } else {
        el.hidden = false;
        el.textContent = activity;
        el.className = "presence-activity" + (activityStatus === "error" ? " error" : "");
      }
    }
  }, [activity, activityStatus]);

  useEffect(() => {
    const status = document.getElementById("orbStatus");
    if (status && detail) status.textContent = detail;
  }, [detail]);

  return (
    <div
      ref={stageRef}
      data-state={state}
      className="presence-stage relative min-h-[300px] overflow-hidden rounded-3xl border border-cyan-400/20 bg-gradient-to-b from-ink-900 to-ink-950"
    >
      <canvas ref={coreRef} className="maya-core absolute inset-0 h-full w-full" aria-hidden="true" />
      <div className="presence-hud pointer-events-none absolute inset-x-0 bottom-0 flex flex-col items-center gap-1 px-5 py-4 text-center">
        <div ref={stateElRef} className="presence-state text-[11px] uppercase tracking-[0.42em] text-cyan-300">
          {STATE_LABEL[state as OrbState]}
        </div>
        <p id="orbStatus" className="presence-line text-[15px] font-semibold text-white">
          {detail ?? "Maya is ready."}
        </p>
        <p className="presence-mode-line text-[11px] text-mist-400">Private mode · local processing only</p>
        <div ref={activityElRef} className="presence-activity hidden" />
        <div className="presence-wave-wrap mt-1 h-9 w-[min(320px,72%)]">
          <canvas ref={waveRef} id="voiceWave" className="h-full w-full" aria-hidden="true" />
        </div>
      </div>
    </div>
  );
}