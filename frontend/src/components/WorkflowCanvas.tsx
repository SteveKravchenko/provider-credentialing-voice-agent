import {
  Background,
  BackgroundVariant,
  Handle,
  MarkerType,
  Position,
  ReactFlow,
  useReactFlow,
  type Edge,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { clsx } from "clsx";
import { Bot, CheckCircle2, CircleDashed, Hand, ListChecks, LoaderCircle, PauseCircle, PhoneCall, SkipForward, XCircle } from "lucide-react";
import { memo, useEffect, useMemo, useRef, useState } from "react";

import type { Step, WorkflowNode } from "../api/types";
import { formatDuration } from "../lib/format";

type StepNodeData = { node: WorkflowNode; step?: Step; selected: boolean };
type StepNode = Node<StepNodeData, "step">;

const KIND_ICON = { task: ListChecks, agent: Bot, gate: Hand, voice: PhoneCall };
const STATUS: Record<string, { icon: typeof CheckCircle2; className: string; label: string }> = {
  pending: { icon: CircleDashed, className: "border-slate-200 bg-white text-slate-400", label: "Not started" },
  running: { icon: LoaderCircle, className: "border-sky-300 bg-sky-50 text-sky-700 ring-2 ring-sky-200", label: "Running" },
  done: { icon: CheckCircle2, className: "border-emerald-300 bg-white text-emerald-600", label: "Done" },
  waiting: { icon: PauseCircle, className: "border-amber-300 bg-amber-50 text-amber-700 ring-2 ring-amber-200", label: "Waiting" },
  skipped: { icon: SkipForward, className: "border-slate-200 bg-slate-50 text-slate-400", label: "Skipped" },
  failed: { icon: XCircle, className: "border-red-300 bg-red-50 text-red-600", label: "Failed" },
};

const StepCard = memo(function StepCard({ data }: NodeProps<StepNode>) {
  const status = STATUS[data.step?.status ?? "pending"]!;
  const KindIcon = KIND_ICON[data.node.kind] ?? ListChecks;
  return (
    <div
      className={clsx(
        "w-52 cursor-pointer rounded-lg border px-3 py-2.5 shadow-sm transition-shadow",
        status.className,
        data.selected && "outline-2 outline-offset-2 outline-brand-600",
      )}
    >
      <Handle type="target" position={Position.Left} className="!size-2 !border-0 !bg-slate-300" />
      <div className="flex items-center gap-2">
        <KindIcon className="size-4 shrink-0" aria-hidden />
        <span className="truncate text-sm font-semibold text-slate-900">{data.node.title}</span>
      </div>
      <p className="mt-1 line-clamp-2 text-xs text-slate-500">{data.node.description}</p>
      <div className="mt-2 flex items-center justify-between text-xs">
        <span className="inline-flex items-center gap-1">
          <status.icon className={clsx("size-3.5", data.step?.status === "running" && "animate-spin")} aria-hidden />
          {status.label}
        </span>
        {data.step?.duration_ms != null && <span className="text-slate-400 tabular-nums">{formatDuration(data.step.duration_ms)}</span>}
      </div>
      <Handle type="source" position={Position.Right} className="!size-2 !border-0 !bg-slate-300" />
    </div>
  );
});

const nodeTypes = { step: StepCard };

/** Refit when the canvas is resized (layout changes, sidebar, window). */
function AutoFit({ width }: { width: number }) {
  const { fitView } = useReactFlow();
  useEffect(() => {
    if (width) void fitView({ padding: 0.12 });
  }, [width, fitView]);
  return null;
}

export function WorkflowCanvas({
  nodes,
  steps,
  selected,
  onSelect,
}: {
  nodes: WorkflowNode[];
  steps: Step[];
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  const flowNodes = useMemo<StepNode[]>(
    () =>
      nodes.map((node, i) => ({
        id: node.id,
        type: "step",
        position: { x: i * 250, y: 0 },
        data: { node, step: steps.find((s) => s.node === node.id), selected: node.id === selected },
        draggable: false,
        connectable: false,
      })),
    [nodes, steps, selected],
  );
  const edges = useMemo<Edge[]>(
    () =>
      nodes.slice(1).map((node, i) => {
        const from = steps.find((s) => s.node === nodes[i]!.id);
        const reached = from && ["done", "skipped"].includes(from.status);
        return {
          id: `${nodes[i]!.id}-${node.id}`,
          source: nodes[i]!.id,
          target: node.id,
          animated: from?.status === "running",
          markerEnd: { type: MarkerType.ArrowClosed, color: reached ? "#0d9488" : "#cbd5e1" },
          style: { stroke: reached ? "#0d9488" : "#cbd5e1", strokeWidth: 2 },
        };
      }),
    [nodes, steps],
  );

  const container = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const element = container.current;
    if (!element || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.round(entry?.contentRect.width ?? 0)));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  return (
    <div ref={container} className="h-56 w-full" aria-label="Workflow canvas">
      <ReactFlow
        nodes={flowNodes}
        edges={edges}
        nodeTypes={nodeTypes}
        fitView
        fitViewOptions={{ padding: 0.15 }}
        nodesConnectable={false}
        elementsSelectable={false}
        onNodeClick={(_, node) => onSelect(node.id)}
        proOptions={{ hideAttribution: true }}
        minZoom={0.4}
        maxZoom={1.5}
        zoomOnScroll={false}
        preventScrolling={false}
      >
        <AutoFit width={width} />
        <Background variant={BackgroundVariant.Dots} gap={16} size={1} color="#e2e8f0" />
      </ReactFlow>
    </div>
  );
}
