"use client";

import {
  forceCenter,
  forceCollide,
  forceLink,
  forceManyBody,
  forceSimulation,
  forceX,
  forceY,
  type Simulation,
  type SimulationLinkDatum,
  type SimulationNodeDatum,
} from "d3-force";
import { select } from "d3-selection";
import { zoom, zoomIdentity, type ZoomBehavior, type ZoomTransform } from "d3-zoom";
import { useEffect, useRef } from "react";

/** Categorical slots in fixed order (validated reference palette). Communities past the
 * eighth fold into a neutral "other" gray instead of generating new hues. */
const SERIES_LIGHT = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"];
const SERIES_DARK = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"];
const OTHER = { light: "#a8a29e", dark: "#57534e" };

export function seriesColor(group: number, dark: boolean): string {
  if (group < 0 || group >= SERIES_LIGHT.length) return dark ? OTHER.dark : OTHER.light;
  return (dark ? SERIES_DARK : SERIES_LIGHT)[group];
}

export type GraphNode = {
  id: string;
  label: string;
  group: number; // community slot 0..7, or -1 for "other"
  size: number; // mentions
  emphasis?: "seed" | "path" | "dim";
};

export type GraphLink = { source: string; target: string; weight: number; emphasis?: boolean };

type SimNode = GraphNode & SimulationNodeDatum;
type SimLink = SimulationLinkDatum<SimNode> & { weight: number; emphasis?: boolean };

type Props = {
  nodes: GraphNode[];
  links: GraphLink[];
  selectedId?: string | null;
  onSelect?: (id: string | null) => void;
  height?: number;
};

function radius(node: GraphNode): number {
  return 4 + Math.sqrt(Math.max(node.size, 1)) * 2.2;
}

/** A force-directed graph on a canvas: d3-force lays it out, d3-zoom pans and zooms,
 * nodes can be dragged and clicked. Canvas keeps hundreds of nodes smooth. */
export function GraphCanvas({ nodes, links, selectedId = null, onSelect, height = 560 }: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const state = useRef<{
    sim: Simulation<SimNode, SimLink> | null;
    nodes: SimNode[];
    links: SimLink[];
    transform: ZoomTransform;
    hover: SimNode | null;
    selected: string | null;
    draw: () => void;
    zoomer: ZoomBehavior<HTMLCanvasElement, unknown> | null;
  }>({
    sim: null,
    nodes: [],
    links: [],
    transform: zoomIdentity,
    hover: null,
    selected: null,
    draw: () => undefined,
    zoomer: null,
  });
  // Emphasis (seeds, a highlighted community) changes only the drawing; the layout is
  // rebuilt only when the set of nodes or links changes.
  const emphasis = useRef(new Map<string, GraphNode["emphasis"]>());
  const linkEmphasis = useRef(new Set<string>());
  useEffect(() => {
    emphasis.current = new Map(nodes.map((n) => [n.id, n.emphasis]));
    linkEmphasis.current = new Set(links.filter((l) => l.emphasis).map((l) => `${l.source}|${l.target}`));
    state.current.draw();
  }, [nodes, links]);
  const nodeKey = nodes.map((n) => `${n.id}:${n.group}:${n.size}`).join(",");
  const linkKey = links.map((l) => `${l.source}|${l.target}|${l.weight}`).join(",");
  const latest = useRef({ nodes, links });
  useEffect(() => {
    latest.current = { nodes, links };
  }, [nodes, links]);
  const onSelectRef = useRef(onSelect);
  useEffect(() => {
    onSelectRef.current = onSelect;
  }, [onSelect]);

  useEffect(() => {
    state.current.selected = selectedId;
    state.current.draw();
  }, [selectedId]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const s = state.current;
    const dark = window.matchMedia("(prefers-color-scheme: dark)").matches;
    // Read the design tokens so the canvas always matches the page around it.
    const tokens = getComputedStyle(canvas);
    const token = (name: string, fallback: string) => tokens.getPropertyValue(name).trim() || fallback;
    const ink = token("--foreground", dark ? "#ededeb" : "#1b1b1a");
    const muted = dark ? "rgba(155,154,149,0.3)" : "rgba(107,106,102,0.24)";
    const accent = token("--accent", dark ? "#8d8ef4" : "#5b5bd6");
    const surface = token("--surface", dark ? "#141414" : "#ffffff");

    const previous = new Map(s.nodes.map((n) => [n.id, n]));
    const structure = latest.current;
    s.nodes = structure.nodes.map(({ id, label, group, size }) => {
      const old = previous.get(id);
      return { id, label, group, size, x: old?.x, y: old?.y, vx: old?.vx, vy: old?.vy };
    });
    const ids = new Set(s.nodes.map((n) => n.id));
    s.links = structure.links
      .filter((l) => ids.has(l.source) && ids.has(l.target))
      .map(({ source, target, weight }) => ({ source, target, weight }));
    const maxWeight = Math.max(1, ...s.links.map((l) => l.weight));

    let width = canvas.clientWidth;
    const ratio = window.devicePixelRatio || 1;
    function resize() {
      if (!canvas || !ctx) return;
      width = canvas.clientWidth;
      canvas.width = Math.floor(width * ratio);
      canvas.height = Math.floor(height * ratio);
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
      s.draw();
    }

    s.draw = () => {
      if (!ctx) return;
      ctx.save();
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
      ctx.clearRect(0, 0, width, height);
      const t = s.transform;
      ctx.translate(t.x, t.y);
      ctx.scale(t.k, t.k);
      const neighbours = new Set<string>();
      const focus = s.hover?.id ?? s.selected;
      if (focus) {
        for (const l of s.links) {
          const a = (l.source as SimNode).id;
          const b = (l.target as SimNode).id;
          if (a === focus) neighbours.add(b);
          if (b === focus) neighbours.add(a);
        }
      }
      for (const l of s.links) {
        const a = l.source as SimNode;
        const b = l.target as SimNode;
        if (a.x == null || b.x == null || a.y == null || b.y == null) continue;
        const touches = focus && (a.id === focus || b.id === focus);
        const strong = linkEmphasis.current.has(`${a.id}|${b.id}`);
        ctx.strokeStyle = strong || touches ? accent : muted;
        ctx.lineWidth = (0.6 + (2 * l.weight) / maxWeight) / Math.sqrt(t.k) + (strong ? 1 : 0);
        ctx.beginPath();
        ctx.moveTo(a.x, a.y);
        ctx.lineTo(b.x, b.y);
        ctx.stroke();
      }
      for (const n of s.nodes) {
        if (n.x == null || n.y == null) continue;
        const r = radius(n);
        const mark = emphasis.current.get(n.id);
        const dimmed = mark === "dim" || (focus && n.id !== focus && !neighbours.has(n.id));
        ctx.globalAlpha = dimmed ? 0.25 : 1;
        ctx.beginPath();
        ctx.arc(n.x, n.y, r, 0, Math.PI * 2);
        ctx.fillStyle = seriesColor(n.group, dark);
        ctx.fill();
        ctx.lineWidth = 2 / t.k;
        ctx.strokeStyle = surface; // 2px surface ring keeps overlapping nodes apart
        ctx.stroke();
        if (n.id === s.selected || mark === "seed") {
          ctx.beginPath();
          ctx.arc(n.x, n.y, r + 3 / t.k, 0, Math.PI * 2);
          ctx.strokeStyle = accent;
          ctx.lineWidth = 2 / t.k;
          ctx.stroke();
        }
        ctx.globalAlpha = 1;
      }
      // Labels: hovered, selected, seeds, neighbours of the focus, and big nodes. They are
      // placed in priority order and a label that would overlap one already placed is
      // skipped, so a dense cluster stays readable (zooming in reveals the rest).
      ctx.font = `${12 / t.k}px ui-sans-serif, system-ui, sans-serif`;
      ctx.textAlign = "center";
      ctx.textBaseline = "top";
      const candidates: { n: SimNode; rank: number }[] = [];
      for (const n of s.nodes) {
        if (n.x == null || n.y == null) continue;
        const mark = emphasis.current.get(n.id);
        if (focus && mark === "dim" && n.id !== focus) continue;
        let rank = -1;
        if (n.id === focus || n.id === s.selected) rank = 0;
        else if (mark === "seed" || mark === "path") rank = 1;
        else if (neighbours.has(n.id)) rank = 2;
        else if (radius(n) * t.k > 11) rank = 3;
        if (rank >= 0) candidates.push({ n, rank });
      }
      candidates.sort((a, b) => a.rank - b.rank || b.n.size - a.n.size);
      const placed: [number, number, number, number][] = [];
      const lineHeight = 14 / t.k;
      const gap = 2 / t.k;
      for (const { n, rank } of candidates) {
        const x = n.x as number;
        const y = (n.y as number) + radius(n) + gap;
        const half = ctx.measureText(n.label).width / 2 + gap;
        const box: [number, number, number, number] = [x - half, y, x + half, y + lineHeight];
        const clash = placed.some(
          ([x0, y0, x1, y1]) => box[0] < x1 && box[2] > x0 && box[1] < y1 && box[3] > y0,
        );
        if (clash && rank > 0) continue;
        placed.push(box);
        ctx.lineWidth = 3 / t.k;
        ctx.strokeStyle = surface;
        ctx.strokeText(n.label, x, y);
        ctx.fillStyle = ink;
        ctx.fillText(n.label, x, y);
      }
      ctx.restore();
    };

    s.sim?.stop();
    const sim = forceSimulation<SimNode, SimLink>(s.nodes)
      .force(
        "link",
        forceLink<SimNode, SimLink>(s.links)
          .id((d) => d.id)
          .distance(70)
          .strength((l) => 0.2 + (0.6 * l.weight) / maxWeight),
      )
      .force("charge", forceManyBody().strength(-240))
      .force("center", forceCenter(width / 2, height / 2))
      // Gentle gravity keeps disconnected pieces from drifting off; it pulls harder along
      // the short side so the layout takes the shape of the box.
      .force("x", forceX(width / 2).strength(0.07 * Math.max(1, height / width)))
      .force("y", forceY(height / 2).strength(0.07 * Math.max(1, width / height)))
      .force("collide", forceCollide<SimNode>().radius((d) => radius(d) + 12))
      .on("tick", () => s.draw())
      .on("end", () => {
        if (!interacted) fit();
      });
    s.sim = sim;

    // Once the layout settles, frame the whole graph (until the reader pans or zooms).
    let interacted = false;
    function fit() {
      const placed = s.nodes.filter((n) => n.x != null && n.y != null);
      if (!placed.length || !s.zoomer) return;
      const xs = placed.map((n) => n.x as number);
      const ys = placed.map((n) => n.y as number);
      const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
      const pad = 40;
      const k = Math.min(4, (width - pad * 2) / Math.max(x1 - x0, 1), (height - pad * 2) / Math.max(y1 - y0, 1));
      const t = zoomIdentity
        .translate(width / 2 - (k * (x0 + x1)) / 2, height / 2 - (k * (y0 + y1)) / 2)
        .scale(k);
      select(canvas!).call(s.zoomer.transform, t);
    }

    const zoomer = zoom<HTMLCanvasElement, unknown>()
      .scaleExtent([0.2, 6])
      .filter((event: Event) => {
        // Let a press on a node drag the node instead of panning the view.
        if (event.type === "mousedown" || event.type === "touchstart") {
          return !nodeAt(event as MouseEvent);
        }
        return !(event as MouseEvent).button;
      })
      .on("zoom", (event) => {
        if (event.sourceEvent) interacted = true;
        s.transform = event.transform;
        s.draw();
      });
    s.zoomer = zoomer;
    const selection = select(canvas);
    selection.call(zoomer);

    function point(event: MouseEvent | PointerEvent): [number, number] {
      const rect = canvas!.getBoundingClientRect();
      return s.transform.invert([event.clientX - rect.left, event.clientY - rect.top]);
    }
    function nodeAt(event: MouseEvent | PointerEvent): SimNode | null {
      const [x, y] = point(event);
      for (let i = s.nodes.length - 1; i >= 0; i--) {
        const n = s.nodes[i];
        if (n.x == null || n.y == null) continue;
        const r = radius(n) + 4; // hit target bigger than the mark
        if ((n.x - x) ** 2 + (n.y - y) ** 2 <= r * r) return n;
      }
      return null;
    }

    let dragging: SimNode | null = null;
    let moved = false;
    function down(event: PointerEvent) {
      const n = nodeAt(event);
      moved = false;
      if (!n) return;
      dragging = n;
      canvas!.setPointerCapture(event.pointerId);
      sim.alphaTarget(0.25).restart();
    }
    function move(event: PointerEvent) {
      if (dragging) {
        const [x, y] = point(event);
        dragging.fx = x;
        dragging.fy = y;
        moved = true;
        return;
      }
      const n = nodeAt(event);
      if (n !== s.hover) {
        s.hover = n;
        canvas!.style.cursor = n ? "pointer" : "grab";
        s.draw();
      }
    }
    function up(event: PointerEvent) {
      const n = dragging ?? nodeAt(event);
      if (dragging) {
        dragging.fx = null;
        dragging.fy = null;
        sim.alphaTarget(0);
      }
      dragging = null;
      if (!moved) onSelectRef.current?.(n ? n.id : null);
    }
    function leave() {
      s.hover = null;
      s.draw();
    }
    canvas.addEventListener("pointerdown", down);
    canvas.addEventListener("pointermove", move);
    canvas.addEventListener("pointerup", up);
    canvas.addEventListener("pointerleave", leave);
    const observer = new ResizeObserver(resize);
    observer.observe(canvas);
    resize();

    return () => {
      sim.stop();
      observer.disconnect();
      selection.on(".zoom", null);
      canvas.removeEventListener("pointerdown", down);
      canvas.removeEventListener("pointermove", move);
      canvas.removeEventListener("pointerup", up);
      canvas.removeEventListener("pointerleave", leave);
    };
  }, [nodeKey, linkKey, height]);

  return (
    <canvas
      ref={canvasRef}
      style={{ height, width: "100%", cursor: "grab", touchAction: "none" }}
      className="block rounded-2xl bg-surface bg-[radial-gradient(var(--border-strong)_0.75px,transparent_0.75px)] bg-[size:16px_16px] shadow-card"
      role="img"
      aria-label={`Knowledge graph with ${nodes.length} entities and ${links.length} relations`}
    />
  );
}
