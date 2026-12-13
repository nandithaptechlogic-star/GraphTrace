import { useCallback, useEffect, useRef, useState } from 'react';
import cytoscape, { type Core, type ElementDefinition } from 'cytoscape';
// @ts-expect-error cytoscape-dagre has no bundled TS declarations
import dagre from 'cytoscape-dagre';
// @ts-expect-error cytoscape-fcose has no bundled TS declarations
import fcose from 'cytoscape-fcose';
import {
  ChevronDown,
  Download,
  Expand,
  FileCode2,
  FileJson,
  FileSpreadsheet,
  Image as ImageIcon,
  Map as MapIcon,
  Maximize2,
  Minimize2,
  RotateCcw,
  X,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import type { GraphEdge, GraphNode, GroupClusterItem } from '../types/graph';
import {
  buildGraphSvgString,
  DARK_PALETTE,
  getEdgeColor,
  LIGHT_PALETTE,
  type ThemeMode,
} from '../utils/exportSvg';

cytoscape.use(dagre);
cytoscape.use(fcose);

export type LayoutMode = 'cose' | 'fcose' | 'breadthfirst' | 'concentric' | 'dagre';
export type GroupMode = 'none' | 'system' | 'program';
export type { ThemeMode };

interface GraphCanvasProps {
  nodes: GraphNode[];
  edges: GraphEdge[];
  selectedId: string | null;
  upstreamIds: Set<string>;
  downstreamIds: Set<string>;
  highlightedIds: Set<string>;
  layoutMode: LayoutMode;
  groupMode: GroupMode;
  theme: ThemeMode;
  totalDbNodes?: number;
  levelLabel?: string;
  offset?: number;
  hasMore?: boolean;
  serverGroups?: GroupClusterItem[];
  activeClusterKey?: string;
  clusterMapActive?: boolean;
  expandHasMore?: boolean;
  canCollapseSelected?: boolean;
  onPrevPage?: () => void;
  onNextPage?: () => void;
  onLayoutChange: (mode: LayoutMode) => void;
  onGroupChange: (mode: GroupMode) => void;
  onSelectCluster?: (key: string) => void;
  onToggleClusterMap?: () => void;
  onSelectNode: (nodeId: string) => void;
  onClearSelection?: () => void;
  onExpandNode: (nodeId: string) => void;
  onExpandMore?: () => void;
  onCollapseExpanded?: () => void;
  onResetView: () => void;
  truncated?: boolean;
}

function formatNodeDisplayLabel(rawLabel: string): string {
  const cleaned = rawLabel.trim();
  if (!cleaned) return rawLabel;
  // Use concise leaf segment for file paths or dotted module namespaces while keeping full label in hover/inspector.
  const slashParts = cleaned.split(/[\\/]/).filter(Boolean);
  const tail = slashParts.length > 1 ? slashParts[slashParts.length - 1] : cleaned;
  const dotParts = tail.split('.').filter(Boolean);
  const compact =
    dotParts.length >= 3 && !/\.(js|jsx|ts|tsx|mjs|cjs|py|rs|cbl|cob|cpy|sql|json)$/i.test(tail)
      ? dotParts[dotParts.length - 1]
      : tail;
  return compact.length > 18 ? `${compact.slice(0, 16)}..` : compact;
}

function buildCytoscapeStyles(theme: ThemeMode): cytoscape.StylesheetJson {
  const isDark = theme === 'dark';
  return [
    {
      selector: ':parent',
      style: {
        'background-color': isDark ? '#172033' : '#eceef4',
        'background-opacity': isDark ? 0.65 : 0.6,
        'border-color': isDark ? '#475569' : '#94a3b8',
        'border-width': 1.5,
        'border-style': 'dashed',
        'text-valign': 'top',
        'text-halign': 'center',
        'font-size': '11px',
        'font-weight': 700,
        color: isDark ? '#e2e8f0' : '#334155',
        padding: '18px',
        shape: 'round-rectangle',
      },
    },
    {
      selector: 'node',
      style: {
        label: 'data(label)',
        'font-size': '8.5px',
        'font-family': "'IBM Plex Sans', system-ui, sans-serif",
        'font-weight': 500,
        'text-valign': 'bottom',
        'text-halign': 'center',
        'text-margin-y': 4,
        'text-wrap': 'ellipsis',
        'text-max-width': '78px',
        'min-zoomed-font-size': 7,
        'text-outline-color': isDark ? '#070a11' : '#fafbfd',
        'text-outline-width': 2.2,
        width: 20,
        height: 20,
        'background-color': 'data(bg)',
        'border-color': 'data(border)',
        'border-width': 1.25,
        'border-opacity': 0.85,
        color: isDark ? '#d8e1ee' : '#1e293b',
        shape: 'data(shape)' as unknown as cytoscape.Css.NodeShape,
        'transition-property': 'border-width, border-color, opacity',
        'transition-duration': 150,
      },
    },
    {
      selector: 'node[nodeType = "Enterprise"], node[nodeType = "System"], node[nodeType = "Application"], node[nodeType = "Program"], node[nodeType = "Module"]',
      style: {
        width: 24,
        height: 24,
        'font-weight': 600,
        'font-size': '9px',
      },
    },
    {
      selector: 'node[nodeType = "Function"], node[nodeType = "Paragraph"], node[nodeType = "Section"], node[nodeType = "Class"], node[nodeType = "Rule"], node[nodeType = "BusinessRule"]',
      style: {
        width: 15,
        height: 15,
        'font-size': '8px',
      },
    },
    {
      selector: 'node[nodeType = "Variable"], node[nodeType = "Column"]',
      style: {
        width: 12,
        height: 12,
        'font-size': '7.5px',
      },
    },
    {
      selector: 'edge',
      style: {
        width: 1.2,
        opacity: 0.52,
        'line-color': 'data(edgeColor)',
        'target-arrow-color': 'data(edgeColor)',
        'target-arrow-shape': 'triangle',
        'curve-style': 'bezier',
        'arrow-scale': 0.65,
        'transition-property': 'opacity, width',
        'transition-duration': 150,
      },
    },
    {
      selector: 'edge[type = "READS"], edge[type = "WRITES"]',
      style: {
        'line-style': 'dashed',
      },
    },
    {
      selector: 'edge[type = "DYNAMIC_CALLS"]',
      style: {
        'line-style': 'dotted',
        width: 1.6,
      },
    },
    {
      selector: 'node.dimmed, edge.dimmed',
      style: { opacity: 0.16 },
    },
    {
      selector: 'node.neighbor-node',
      style: {
        opacity: 1,
        'border-width': 2.2,
      },
    },
    {
      selector: 'edge.neighbor-edge',
      style: {
        opacity: 0.96,
        width: 2.1,
        'z-index': 400,
      },
    },
    {
      selector: 'node.upstream',
      style: {
        'border-color': '#f59e0b',
        'border-width': 3.5,
        opacity: 1,
      },
    },
    {
      selector: 'node.downstream',
      style: {
        'border-color': '#f43f5e',
        'border-width': 3.5,
        opacity: 1,
      },
    },
    {
      selector: 'node.ai-hit',
      style: {
        'border-color': '#22d3ee',
        'border-width': 3.5,
        opacity: 1,
      },
    },
    {
      selector: 'edge.impact-edge',
      style: {
        'line-color': '#f43f5e',
        'target-arrow-color': '#f43f5e',
        width: 2.5,
        opacity: 1,
      },
    },
    {
      selector: 'edge.hovered-edge, edge:selected',
      style: {
        label: 'data(type)',
        'font-size': '8.5px',
        'font-weight': 600,
        color: isDark ? '#e2e8f0' : '#0f172a',
        'text-outline-color': isDark ? '#070a11' : '#fafbfd',
        'text-outline-width': 2,
        'line-color': isDark ? '#818cf8' : '#4f46e5',
        'target-arrow-color': isDark ? '#818cf8' : '#4f46e5',
        width: 2.6,
        opacity: 1,
        'z-index': 999,
      },
    },
    {
      selector: 'node:selected, node.active-node',
      style: {
        'border-color': isDark ? '#f8fafc' : '#0f172a',
        'border-width': 3,
        'underlay-color': '#5b4dff',
        'underlay-opacity': 0.34,
        'underlay-padding': 7,
        opacity: 1,
        'z-index': 600,
      },
    },
  ];
}

export function GraphCanvas({
  nodes,
  edges,
  selectedId,
  upstreamIds,
  downstreamIds,
  highlightedIds,
  layoutMode,
  groupMode,
  theme,
  totalDbNodes,
  levelLabel,
  offset = 0,
  hasMore = false,
  serverGroups = [],
  activeClusterKey = '',
  clusterMapActive = false,
  expandHasMore = false,
  canCollapseSelected = false,
  onPrevPage,
  onNextPage,
  onLayoutChange,
  onGroupChange,
  onSelectCluster,
  onToggleClusterMap,
  onSelectNode,
  onClearSelection,
  onExpandNode,
  onExpandMore,
  onCollapseExpanded,
  onResetView,
  truncated,
}: GraphCanvasProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const cyRef = useRef<Core | null>(null);
  const onSelectRef = useRef(onSelectNode);
  const onClearRef = useRef(onClearSelection);
  const onExpandRef = useRef(onExpandNode);
  const edgesMapRef = useRef<Map<string, GraphEdge>>(new Map());
  const nodesMapRef = useRef<Map<string, GraphNode>>(new Map());
  const topologySigRef = useRef<string>('');
  const activeLayoutRef = useRef<{ stop?: () => void } | null>(null);
  onSelectRef.current = onSelectNode;
  onClearRef.current = onClearSelection;
  onExpandRef.current = onExpandNode;

  const [zoomPercent, setZoomPercent] = useState(100);
  const [selectedEdge, setSelectedEdge] = useState<GraphEdge | null>(null);
  const [hoveredInfo, setHoveredInfo] = useState<{
    title: string;
    badge: string;
    color?: string;
    meta?: string;
    hint: string;
  } | null>(null);
  const [showMinimap, setShowMinimap] = useState(true);
  const [exportMenuOpen, setExportMenuOpen] = useState(false);
  const exportMenuRef = useRef<HTMLDivElement | null>(null);
  const minimapRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    if (!exportMenuOpen) return;
    const onMouseDown = (e: MouseEvent) => {
      if (exportMenuRef.current && !exportMenuRef.current.contains(e.target as Node)) {
        setExportMenuOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setExportMenuOpen(false);
    };
    window.addEventListener('mousedown', onMouseDown);
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('mousedown', onMouseDown);
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [exportMenuOpen]);
  const minimapBoundsRef = useRef<{ minX: number; minY: number; scale: number; padX: number; padY: number } | null>(
    null,
  );
  const themeRef = useRef<ThemeMode>(theme);
  themeRef.current = theme;

  const drawMinimap = useCallback(() => {
    const canvas = minimapRef.current;
    const cy = cyRef.current;
    if (!canvas || !cy || !showMinimap) return;
    const ctx = canvas.getContext?.('2d');
    if (!ctx) return;

    const w = canvas.width;
    const h = canvas.height;
    ctx.clearRect(0, 0, w, h);

    const nodesCol = cy.nodes().filter((n) => !(n as cytoscape.NodeSingular).isParent());
    if (nodesCol.length === 0) return;

    let minX = Infinity;
    let minY = Infinity;
    let maxX = -Infinity;
    let maxY = -Infinity;
    const coords: Array<{ id: string; x: number; y: number; bg: string }> = [];
    nodesCol.forEach((item) => {
      const n = item as cytoscape.NodeSingular;
      const pos = n.position();
      if (!Number.isFinite(pos.x) || !Number.isFinite(pos.y)) return;
      minX = Math.min(minX, pos.x);
      minY = Math.min(minY, pos.y);
      maxX = Math.max(maxX, pos.x);
      maxY = Math.max(maxY, pos.y);
      coords.push({ id: n.id(), x: pos.x, y: pos.y, bg: String(n.data('bg') || '#64748b') });
    });
    if (coords.length === 0) return;

    const spanX = Math.max(120, maxX - minX + 80);
    const spanY = Math.max(90, maxY - minY + 80);
    const scale = Math.min((w - 14) / spanX, (h - 14) / spanY);
    const padX = (w - spanX * scale) / 2;
    const padY = (h - spanY * scale) / 2;
    const normMinX = minX - 40;
    const normMinY = minY - 40;
    minimapBoundsRef.current = { minX: normMinX, minY: normMinY, scale, padX, padY };

    const mapX = (x: number) => padX + (x - normMinX) * scale;
    const mapY = (y: number) => padY + (y - normMinY) * scale;

    const isDark = themeRef.current === 'dark';
    ctx.strokeStyle = isDark ? 'rgba(148, 163, 184, 0.28)' : 'rgba(100, 116, 139, 0.28)';
    ctx.lineWidth = 0.8;
    const coordMap = new Map(coords.map((c) => [c.id, c]));
    cy.edges().forEach((item) => {
      const e = item as cytoscape.EdgeSingular;
      const s = coordMap.get(e.source().id());
      const t = coordMap.get(e.target().id());
      if (s && t) {
        ctx.beginPath();
        ctx.moveTo(mapX(s.x), mapY(s.y));
        ctx.lineTo(mapX(t.x), mapY(t.y));
        ctx.stroke();
      }
    });

    coords.forEach((c) => {
      ctx.fillStyle = c.bg;
      ctx.beginPath();
      ctx.arc(mapX(c.x), mapY(c.y), coords.length > 80 ? 2 : 3, 0, Math.PI * 2);
      ctx.fill();
    });

    const extentFn = (cy as unknown as { extent?: () => { x1: number; y1: number; x2: number; y2: number } }).extent;
    if (typeof extentFn === 'function') {
      const ext = extentFn.call(cy);
      if (ext && Number.isFinite(ext.x1)) {
        const vx1 = Math.max(1, mapX(ext.x1));
        const vy1 = Math.max(1, mapY(ext.y1));
        const vx2 = Math.min(w - 1, mapX(ext.x2));
        const vy2 = Math.min(h - 1, mapY(ext.y2));
        ctx.strokeStyle = isDark ? '#ef4444' : '#c81e1e';
        ctx.lineWidth = 1.4;
        ctx.strokeRect(vx1, vy1, Math.max(6, vx2 - vx1), Math.max(6, vy2 - vy1));
      }
    }
  }, [showMinimap]);

  useEffect(() => {
    edgesMapRef.current = new Map(edges.map((e) => [e.id, e]));
    nodesMapRef.current = new Map(nodes.map((n) => [n.id, n]));
    setSelectedEdge((prev) => (prev ? edgesMapRef.current.get(prev.id) ?? null : null));
  }, [nodes, edges]);

  const drawMinimapRef = useRef<() => void>(() => {});

  useEffect(() => {
    drawMinimapRef.current = drawMinimap;
  }, [drawMinimap]);

  useEffect(() => {
    if (!containerRef.current) return;

    const cy = cytoscape({
      container: containerRef.current,
      wheelSensitivity: 0.25,
      minZoom: 0.04,
      maxZoom: 4.5,
      style: buildCytoscapeStyles(theme),
    });

    cy.on('tap', (evt) => {
      if (evt.target === cy) {
        setSelectedEdge(null);
        onClearRef.current?.();
      }
    });

    cy.on('tap', 'node', (evt) => {
      const id = evt.target.id();
      if (!id.startsWith('group:')) {
        setSelectedEdge(null);
        onSelectRef.current(id);
      }
    });

    cy.on('tap', 'edge', (evt) => {
      const id = evt.target.id();
      const edgeObj = edgesMapRef.current.get(id) ?? null;
      setSelectedEdge(edgeObj);
    });

    cy.on('dbltap', 'node', (evt) => {
      const id = evt.target.id();
      if (!id.startsWith('group:')) {
        onExpandRef.current(id);
      }
    });

    cy.on('mouseover', 'node', (evt) => {
      const id = evt.target.id();
      if (id.startsWith('group:')) return;
      const n = nodesMapRef.current.get(id);
      if (!n) return;
      const src = n.properties?.sourceFile ? String(n.properties.sourceFile) : '';
      const line = n.properties?.startLine ? `:${String(n.properties.startLine)}` : '';
      setHoveredInfo({
        title: n.label,
        badge: n.nodeType,
        color: String(evt.target.data('bg') ?? '#6366f1'),
        meta: src ? `${src}${line}` : undefined,
        hint: 'Click to inspect · Double-click to expand',
      });
    });

    cy.on('mouseout', 'node', () => {
      setHoveredInfo(null);
    });

    cy.on('mouseover', 'edge', (evt) => {
      evt.target.addClass('hovered-edge');
      const e = edgesMapRef.current.get(evt.target.id());
      if (!e) return;
      const srcLbl = nodesMapRef.current.get(e.source)?.label ?? e.source;
      const tgtLbl = nodesMapRef.current.get(e.target)?.label ?? e.target;
      setHoveredInfo({
        title: `${srcLbl} → ${tgtLbl}`,
        badge: e.type,
        meta: e.properties?.sourceFile
          ? `${String(e.properties.sourceFile)}${e.properties?.startLine ? `:${String(e.properties.startLine)}` : ''}`
          : undefined,
        hint: 'Click relationship to inspect provenance',
      });
    });

    cy.on('mouseout', 'edge', (evt) => {
      evt.target.removeClass('hovered-edge');
      setHoveredInfo(null);
    });

    cy.on('zoom', () => {
      setZoomPercent(Math.max(1, Math.round(cy.zoom() * 100)));
      drawMinimapRef.current();
    });

    cy.on('pan', () => {
      drawMinimapRef.current();
    });

    const observer = new ResizeObserver(() => {
      cy.resize();
    });
    observer.observe(containerRef.current);

    cyRef.current = cy;
    return () => {
      observer.disconnect();
      cy.destroy();
      cyRef.current = null;
    };
  }, []);

  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;

    const palette = themeRef.current === 'dark' ? DARK_PALETTE : LIGHT_PALETTE;
    const hasImpact = upstreamIds.size > 0 || downstreamIds.size > 0;

    const groupContainers = new Map<string, ElementDefinition>();
    const groupLoadedCounts = new Map<string, number>();
    const groupTotals = new Map<string, number>();
    for (const g of serverGroups) {
      groupTotals.set(g.key.toUpperCase(), g.nodeCount);
    }
    const nodeParents = new Map<string, string>();
    if (groupMode !== 'none' && !clusterMapActive) {
      for (const n of nodes) {
        if (n.id.startsWith('cluster:')) continue;
        const sysProp =
          typeof n.properties.systemName === 'string'
            ? n.properties.systemName
            : typeof n.properties.system === 'string'
              ? n.properties.system
              : '';
        if (groupMode === 'system' && sysProp && n.nodeType !== 'System') {
          const sysKey = sysProp.toUpperCase();
          const gid = `group:sys:${sysKey}`;
          nodeParents.set(n.id, gid);
          const cnt = (groupLoadedCounts.get(gid) ?? 0) + 1;
          groupLoadedCounts.set(gid, cnt);
          const dbTotal = groupTotals.get(sysKey);
          const suffix = dbTotal && dbTotal > cnt ? ` (${cnt}/${dbTotal} total)` : ` (${cnt})`;
          groupContainers.set(gid, { data: { id: gid, label: `System: ${sysKey}${suffix}` } });
        } else if (groupMode === 'program' && typeof n.properties.programId === 'string' && n.nodeType !== 'Program') {
          const progKey = n.properties.programId.toUpperCase();
          const gid = `group:prog:${progKey}`;
          nodeParents.set(n.id, gid);
          const cnt = (groupLoadedCounts.get(gid) ?? 0) + 1;
          groupLoadedCounts.set(gid, cnt);
          const dbTotal = groupTotals.get(progKey);
          const suffix = dbTotal && dbTotal > cnt ? ` (${cnt}/${dbTotal} total)` : ` (${cnt})`;
          groupContainers.set(gid, { data: { id: gid, label: `Program: ${progKey}${suffix}` } });
        }
      }
    }

    const elements: ElementDefinition[] = [
      ...Array.from(groupContainers.values()),
      ...nodes.map((n) => {
        const style = palette[n.nodeType] ?? {
          bg: '#64748b',
          border: '#334155',
          shape: 'round-rectangle',
          text: '#ffffff',
        };
        const classes: string[] = [];
        if (n.id === selectedId) classes.push('active-node');
        if (upstreamIds.has(n.id)) classes.push('upstream');
        if (downstreamIds.has(n.id)) classes.push('downstream');
        if (highlightedIds.has(n.id)) classes.push('ai-hit');
        if (hasImpact && n.id !== selectedId && !upstreamIds.has(n.id) && !downstreamIds.has(n.id)) {
          classes.push('dimmed');
        }

        const shortLabel = formatNodeDisplayLabel(n.label);
        const parent = nodeParents.get(n.id);
        return {
          data: {
            id: n.id,
            ...(parent ? { parent } : {}),
            label: shortLabel,
            nodeType: n.nodeType,
            bg: style.bg,
            border: style.border,
            shape: style.shape,
            textColor: style.text,
          },
          classes: classes.join(' '),
        };
      }),
      ...edges.map((e) => {
        const isImpactEdge =
          (upstreamIds.has(e.source) || downstreamIds.has(e.source) || e.source === selectedId) &&
          (upstreamIds.has(e.target) || downstreamIds.has(e.target) || e.target === selectedId);
        const classes: string[] = [];
        if (hasImpact && isImpactEdge) {
          classes.push('impact-edge');
        } else if (hasImpact) {
          classes.push('dimmed');
        }
        return {
          data: {
            id: e.id,
            source: e.source,
            target: e.target,
            type: e.type,
            edgeColor: getEdgeColor(e.type, themeRef.current),
          },
          classes: classes.join(' '),
        };
      }),
    ];

    const topologySig = `${nodes.map((n) => n.id).join(',')}::${edges.map((e) => e.id).join(',')}::${groupMode}::${clusterMapActive ? 1 : 0}::${serverGroups.length}`;
    const isLayoutOnlySwitch = topologySig === topologySigRef.current && cy.nodes().length > 0;
    topologySigRef.current = topologySig;

    if (!isLayoutOnlySwitch) {
      cy.elements().remove();
      cy.add(elements);
    }

    if (nodes.length > 0) {
      activeLayoutRef.current?.stop?.();
      const prefersReducedMotion =
        typeof window !== 'undefined' &&
        typeof window.matchMedia === 'function' &&
        window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      const shouldAnimate =
        !prefersReducedMotion && (isLayoutOnlySwitch ? nodes.length <= 350 : nodes.length <= 180);
      const animOpts = shouldAnimate
        ? { animate: true, animationDuration: isLayoutOnlySwitch ? 620 : 480, animationEasing: 'ease-out-cubic' }
        : { animate: false };

      const effectiveLayout =
        groupMode !== 'none' && layoutMode === 'dagre'
          ? 'concentric'
          : nodes.length > 45 && layoutMode === 'dagre'
            ? 'fcose'
            : layoutMode;
      const layoutOptions =
        effectiveLayout === 'dagre'
          ? { name: 'dagre', rankDir: 'LR', nodeSep: 70, rankSep: 140, edgeSep: 25, fit: true, padding: 40, ...animOpts }
          : effectiveLayout === 'fcose'
            ? {
                name: 'fcose',
                quality: 'default',
                randomize: !isLayoutOnlySwitch,
                fit: true,
                nodeRepulsion: 22000,
                idealEdgeLength: 118,
                nodeSeparation: 110,
                edgeElasticity: 0.4,
                numIter: 2500,
                tile: true,
                tilingPaddingVertical: 44,
                tilingPaddingHorizontal: 64,
                gravity: 0.22,
                padding: 48,
                ...animOpts,
              }
            : effectiveLayout === 'breadthfirst'
              ? {
                  name: 'breadthfirst',
                  directed: true,
                  circle: false,
                  grid: true,
                  spacingFactor: 1.35,
                  avoidOverlap: true,
                  nodeDimensionsIncludeLabels: true,
                  fit: true,
                  padding: 44,
                  ...animOpts,
                }
              : effectiveLayout === 'concentric'
                ? {
                    name: 'concentric',
                    minNodeSpacing: 56,
                    padding: 40,
                    avoidOverlap: true,
                    fit: true,
                    ...animOpts,
                  }
                : {
                    name: 'cose',
                    randomize: !isLayoutOnlySwitch,
                    fit: true,
                    padding: 44,
                    componentSpacing: 85,
                    nodeRepulsion: 28000,
                    nodeOverlap: 22,
                    idealEdgeLength: 96,
                    edgeElasticity: 120,
                    nestingFactor: 1.2,
                    gravity: 0.35,
                    numIter: 1200,
                    initialTemp: 1000,
                    coolingFactor: 0.99,
                    minTemp: 1.0,
                    ...animOpts,
                  };

      const layoutRunner = cy.layout(layoutOptions as cytoscape.LayoutOptions) as unknown as {
        run: () => void;
        one?: (evt: string, cb: () => void) => void;
        stop?: () => void;
      };
      activeLayoutRef.current = layoutRunner;
      const syncViewport = () => {
        setZoomPercent(Math.max(1, Math.round(cy.zoom() * 100)));
        drawMinimapRef.current();
      };
      layoutRunner.one?.('layoutstop', syncViewport);
      layoutRunner.run();
      if (!shouldAnimate) {
        cy.fit(undefined, 36);
        syncViewport();
      } else {
        drawMinimapRef.current();
      }
    }
  }, [nodes, edges, layoutMode, groupMode, serverGroups, clusterMapActive]);

  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    const palette = theme === 'dark' ? DARK_PALETTE : LIGHT_PALETTE;
    cy.batch(() => {
      cy.nodes().forEach((item) => {
        const nodeEl = item as cytoscape.NodeSingular;
        const ntype = nodeEl.data('nodeType') as string | undefined;
        if (!ntype) return;
        const st = palette[ntype] ?? {
          bg: '#64748b',
          border: '#334155',
          text: '#ffffff',
        };
        nodeEl.data('bg', st.bg);
        nodeEl.data('border', st.border);
        nodeEl.data('textColor', st.text);
      });
      cy.edges().forEach((item) => {
        const edgeEl = item as cytoscape.EdgeSingular;
        const rtype = String(edgeEl.data('type') ?? '');
        edgeEl.data('edgeColor', getEdgeColor(rtype, theme));
      });
    });
    const styleApi = (cy as unknown as { style: (s?: unknown) => { update?: () => void } }).style;
    if (typeof styleApi === 'function') {
      const res = styleApi.call(cy, buildCytoscapeStyles(theme));
      res?.update?.();
    }
  }, [theme]);

  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    const hasImpact = upstreamIds.size > 0 || downstreamIds.size > 0;
    const hasSelected = Boolean(selectedId) && nodes.some((n) => n.id === selectedId);
    const neighborIds = new Set<string>();
    if (!hasImpact && hasSelected && selectedId) {
      for (const e of edges) {
        if (e.source === selectedId) neighborIds.add(e.target);
        else if (e.target === selectedId) neighborIds.add(e.source);
      }
    }

    cy.batch(() => {
      cy.nodes().forEach((item) => {
        const nodeEl = item as cytoscape.NodeSingular;
        const id = nodeEl.id();
        if (id.startsWith('group:')) return;
        nodeEl.removeClass('active-node neighbor-node upstream downstream ai-hit dimmed');
        if (id === selectedId) nodeEl.addClass('active-node');
        if (upstreamIds.has(id)) nodeEl.addClass('upstream');
        if (downstreamIds.has(id)) nodeEl.addClass('downstream');
        if (highlightedIds.has(id)) nodeEl.addClass('ai-hit');
        if (hasImpact) {
          if (id !== selectedId && !upstreamIds.has(id) && !downstreamIds.has(id)) {
            nodeEl.addClass('dimmed');
          }
        } else if (hasSelected && id !== selectedId) {
          if (neighborIds.has(id)) {
            nodeEl.addClass('neighbor-node');
          } else {
            nodeEl.addClass('dimmed');
          }
        }
      });
      cy.edges().forEach((item) => {
        const edgeEl = item as cytoscape.EdgeSingular;
        const src = edgeEl.source().id();
        const dst = edgeEl.target().id();
        edgeEl.removeClass('impact-edge neighbor-edge dimmed');
        const isImpactEdge =
          (upstreamIds.has(src) || downstreamIds.has(src) || src === selectedId) &&
          (upstreamIds.has(dst) || downstreamIds.has(dst) || dst === selectedId);
        if (hasImpact) {
          if (isImpactEdge) edgeEl.addClass('impact-edge');
          else edgeEl.addClass('dimmed');
        } else if (hasSelected && selectedId) {
          if (src === selectedId || dst === selectedId) edgeEl.addClass('neighbor-edge');
          else edgeEl.addClass('dimmed');
        }
      });
    });
  }, [selectedId, nodes, edges, upstreamIds, downstreamIds, highlightedIds]);

  const handleZoom = (factor: number) => {
    const cy = cyRef.current;
    if (!cy) return;
    const nextZoom = Math.min(16, Math.max(0.02, cy.zoom() * factor));
    cy.zoom({
      level: nextZoom,
      renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 },
    });
    setZoomPercent(Math.max(1, Math.round(cy.zoom() * 100)));
  };

  const downloadBlob = (content: BlobPart, mime: string, ext: string) => {
    const slug = (levelLabel ?? 'graph').toLowerCase().replace(/[^a-z0-9]+/g, '-');
    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `cognivex-${slug}.${ext}`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  };

  const csvCell = (val: unknown): string => {
    const raw = val == null ? '' : String(val);
    const safe =
      /^[=+\-@\t\r]/.test(raw) && !/^-\d+(\.\d+)?$/.test(raw) ? `'${raw}` : raw;
    return /[",\r\n]/.test(safe) ? `"${safe.replace(/"/g, '""')}"` : safe;
  };

  const handleExportJson = () => {
    const payload = {
      exportedAt: new Date().toISOString(),
      view: levelLabel ?? 'Graph',
      layout: layoutMode,
      theme,
      nodeCount: nodes.length,
      edgeCount: edges.length,
      nodes,
      edges,
    };
    downloadBlob(JSON.stringify(payload, null, 2), 'application/json', 'json');
  };

  const handleExportCsv = () => {
    const header = ['kind', 'id', 'label', 'type', 'source', 'target', 'sourceFile', 'startLine', 'extractionMethod'];
    const lines = [header.join(',')];
    for (const n of nodes) {
      lines.push(
        [
          'node',
          n.id,
          n.label,
          n.nodeType,
          '',
          '',
          n.properties?.sourceFile ?? '',
          n.properties?.startLine ?? '',
          n.properties?.extractionMethod ?? '',
        ]
          .map(csvCell)
          .join(','),
      );
    }
    for (const e of edges) {
      lines.push(
        [
          'edge',
          e.id,
          e.type,
          e.type,
          e.source,
          e.target,
          e.properties?.sourceFile ?? '',
          e.properties?.startLine ?? '',
          e.properties?.relationshipOrigin ?? e.properties?.extractionMethod ?? '',
        ]
          .map(csvCell)
          .join(','),
      );
    }
    downloadBlob(lines.join('\r\n'), 'text/csv;charset=utf-8', 'csv');
  };

  const handleExportPng = () => {
    const cy = cyRef.current;
    if (!cy) return;
    const dataUrl = cy.png({
      full: true,
      scale: 2,
      bg: theme === 'dark' ? '#0b1120' : '#f8fafc',
    });
    const slug = (levelLabel ?? 'graph').toLowerCase().replace(/[^a-z0-9]+/g, '-');
    const a = document.createElement('a');
    a.href = dataUrl;
    a.download = `cognivex-${slug}.png`;
    document.body.appendChild(a);
    a.click();
    a.remove();
  };

  const handleExportSvg = () => {
    const cy = cyRef.current;
    if (!cy) return;
    const cyNodes = cy.nodes().filter((n) => !n.isParent());
    if (cyNodes.length === 0) return;

    const svgNodes = cyNodes.map((item) => {
      const n = item as cytoscape.NodeSingular;
      const p = n.position();
      return {
        id: n.id(),
        label: String(n.data('label') ?? n.id()),
        nodeType: String(n.data('nodeType') ?? 'Program'),
        x: p.x,
        y: p.y,
      };
    });
    const svgGroups = cy
      .nodes(':parent')
      .map((item) => {
        const g = item as cytoscape.NodeSingular;
        const bb = g.boundingBox({ includeLabels: true });
        return {
          id: g.id(),
          label: String(g.data('label') ?? g.id()),
          x1: bb.x1,
          y1: bb.y1,
          x2: bb.x2,
          y2: bb.y2,
        };
      });
    const svgEdges = cy.edges().map((item) => {
      const e = item as cytoscape.EdgeSingular;
      return {
        source: e.source().id(),
        target: e.target().id(),
        label: String(e.data('label') ?? ''),
      };
    });
    const svg = buildGraphSvgString({
      theme,
      nodes: svgNodes,
      edges: svgEdges,
      groups: svgGroups,
    });
    if (svg) {
      downloadBlob(svg, 'image/svg+xml;charset=utf-8', 'svg');
    }
  };

  const effectiveLayoutLabel =
    groupMode !== 'none' && layoutMode === 'dagre'
      ? 'Auto Concentric'
      : nodes.length > 45 && layoutMode === 'dagre'
        ? 'Auto fCoSE'
        : layoutMode;

  return (
    <div className="canvas-shell">
      <div className="canvas-toolbar">
        <div className="toolbar-group">
          <label className="toolbar-label">Layout</label>
          <select
            aria-label="Graph layout"
            value={layoutMode}
            onChange={(e) => onLayoutChange(e.target.value as LayoutMode)}
            className="select-compact"
          >
            <option value="cose">Force-Directed (COSE)</option>
            <option value="fcose">Smart Force (fCoSE)</option>
            <option value="breadthfirst">Breadth-First (BFS)</option>
            <option value="concentric">Concentric</option>
            <option value="dagre">Hierarchical (Dagre)</option>
          </select>
          <label className="toolbar-label" style={{ marginLeft: 4 }}>Group</label>
          <select
            aria-label="Group nodes"
            value={groupMode}
            onChange={(e) => onGroupChange(e.target.value as GroupMode)}
            className="select-compact"
          >
            <option value="none">No Grouping</option>
            <option value="system">Group by Project</option>
            <option value="program">Group by Unit / Module</option>
          </select>
        </div>

        <div className="toolbar-group">
          {selectedId && (
            <button
              type="button"
              className="btn-secondary-sm"
              onClick={() => onExpandNode(selectedId)}
              title="Lazy-load connected neighbors"
            >
              <Expand size={14} /> Expand Selected
            </button>
          )}
          {selectedId && expandHasMore && onExpandMore && (
            <button
              type="button"
              className="btn-secondary-sm"
              onClick={onExpandMore}
              title="Load next 50 connected neighbors from Neo4j"
            >
              Expand More (+50)
            </button>
          )}
          {canCollapseSelected && onCollapseExpanded && (
            <button
              type="button"
              className="btn-secondary-sm"
              data-testid="collapse-expanded-btn"
              onClick={onCollapseExpanded}
              title="Collapse expanded subtree back to previous view"
            >
              <Minimize2 size={14} /> Collapse
            </button>
          )}
          <button
            type="button"
            className="btn-secondary-sm"
            onClick={() => {
              setSelectedEdge(null);
              onResetView();
            }}
          >
            <RotateCcw size={14} /> Reset
          </button>
          <button
            type="button"
            className={`icon-btn ${showMinimap ? 'active-chip' : ''}`}
            title="Toggle graph minimap"
            aria-label="Toggle graph minimap"
            onClick={() => setShowMinimap((prev) => !prev)}
          >
            <MapIcon size={15} />
          </button>
          <div className="download-menu-wrap" ref={exportMenuRef}>
            <button
              type="button"
              className="btn-secondary-sm"
              disabled={nodes.length === 0}
              aria-haspopup="menu"
              aria-expanded={exportMenuOpen}
              title="Download graph as image or data"
              onClick={() => setExportMenuOpen((prev) => !prev)}
            >
              <Download size={14} /> <span>Download as</span> <ChevronDown size={13} />
            </button>
            {exportMenuOpen && (
              <div className="download-menu" role="menu" aria-label="Download graph format">
                <button
                  type="button"
                  role="menuitem"
                  className="download-menu-item"
                  onClick={() => {
                    setExportMenuOpen(false);
                    handleExportPng();
                  }}
                >
                  <ImageIcon size={14} />
                  <span>Image (PNG)</span>
                  <span className="menu-ext">PNG</span>
                </button>
                <button
                  type="button"
                  role="menuitem"
                  className="download-menu-item"
                  onClick={() => {
                    setExportMenuOpen(false);
                    handleExportSvg();
                  }}
                >
                  <FileCode2 size={14} />
                  <span>Vector (SVG)</span>
                  <span className="menu-ext">SVG</span>
                </button>
                <button
                  type="button"
                  role="menuitem"
                  className="download-menu-item"
                  onClick={() => {
                    setExportMenuOpen(false);
                    handleExportJson();
                  }}
                >
                  <FileJson size={14} />
                  <span>Graph Data (JSON)</span>
                  <span className="menu-ext">JSON</span>
                </button>
                <button
                  type="button"
                  role="menuitem"
                  className="download-menu-item"
                  onClick={() => {
                    setExportMenuOpen(false);
                    handleExportCsv();
                  }}
                >
                  <FileSpreadsheet size={14} />
                  <span>Table (CSV)</span>
                  <span className="menu-ext">CSV</span>
                </button>
              </div>
            )}
          </div>
        </div>
      </div>

      <div className="workspace-kpi-bar">
        <span className="kpi-left">
          <strong>{levelLabel === 'system' ? 'Overview' : levelLabel ?? 'Graph'}</strong> &middot; {effectiveLayoutLabel}
          {truncated ? (
            <span
              className="muted-tag"
              style={{ marginLeft: 8 }}
              title="Showing bounded subgraph to keep rendering fast. Filter, search, or double-click a node to expand."
            >
              (Bounded)
            </span>
          ) : null}
        </span>
        <div style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
          <span>
            Showing <strong>{nodes.length}</strong> nodes &bull; <strong>{edges.length}</strong> edges
            {typeof totalDbNodes === 'number' ? ` (of ${totalDbNodes})` : ''}
          </span>
          {(offset > 0 || hasMore) && (
            <span style={{ display: 'inline-flex', gap: 4 }}>
              <button type="button" className="btn-secondary-sm" disabled={offset <= 0} onClick={onPrevPage}>
                Prev
              </button>
              <button type="button" className="btn-secondary-sm" disabled={!hasMore} onClick={onNextPage}>
                Next
              </button>
            </span>
          )}
        </div>
      </div>

      {groupMode !== 'none' && serverGroups.length > 0 && (
        <div className="cluster-strip" data-testid="server-clusters-bar">
          <span className="muted-text" style={{ whiteSpace: 'nowrap' }}>
            All Neo4j {groupMode === 'system' ? 'Systems' : 'Programs'} ({serverGroups.length}):
          </span>
          {onToggleClusterMap && (
            <button
              type="button"
              className={`filter-chip ${clusterMapActive ? 'on' : ''}`}
              onClick={onToggleClusterMap}
              title="Visualize cross-page server-side clusters and aggregated edges"
            >
              Cluster Map
            </button>
          )}
          {serverGroups.slice(0, 18).map((g) => (
            <button
              key={g.id}
              type="button"
              className={`filter-chip ${activeClusterKey === g.key ? 'on' : ''}`}
              onClick={() => onSelectCluster?.(activeClusterKey === g.key ? '' : g.key)}
              title={`Filter across all pages by ${g.key} (${g.nodeCount} nodes)`}
            >
              {g.key} ({g.nodeCount})
            </button>
          ))}
        </div>
      )}

      {selectedEdge && (
        <div className="edge-inspector-bar" data-testid="selected-edge-bar">
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <span className="rel-pill">{selectedEdge.type}</span>
            <strong>
              {nodesMapRef.current.get(selectedEdge.source)?.label ?? selectedEdge.source} &rarr;{' '}
              {nodesMapRef.current.get(selectedEdge.target)?.label ?? selectedEdge.target}
            </strong>
            {Boolean(selectedEdge.properties?.sourceFile) && (
              <span className="muted-text">
                {String(selectedEdge.properties.sourceFile)}
                {selectedEdge.properties?.startLine ? `:${String(selectedEdge.properties.startLine)}` : ''}
              </span>
            )}
            {Boolean(selectedEdge.properties?.evidence) && (
              <span className="muted-text">&bull; {String(selectedEdge.properties.evidence)}</span>
            )}
          </div>
          <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <button type="button" className="btn-secondary-sm" onClick={() => onSelectNode(selectedEdge.source)}>
              Source
            </button>
            <button type="button" className="btn-secondary-sm" onClick={() => onSelectNode(selectedEdge.target)}>
              Target
            </button>
            <button
              type="button"
              className="icon-btn"
              aria-label="Clear selected relationship"
              onClick={() => setSelectedEdge(null)}
            >
              <X size={13} />
            </button>
          </div>
        </div>
      )}

      <div className="cy-stage-wrap">
        <div ref={containerRef} className="cy-container" />
        {hoveredInfo && (
          <div className="cy-hover-tooltip" role="status" aria-live="polite">
            <div className="cy-hover-title">
              {hoveredInfo.color && (
                <span className="entity-filter-dot" style={{ background: hoveredInfo.color }} />
              )}
              <span className="truncate">{hoveredInfo.title}</span>
              <span className="badge-type">{hoveredInfo.badge}</span>
            </div>
            {hoveredInfo.meta && <div className="cy-hover-meta">{hoveredInfo.meta}</div>}
            <div className="cy-hover-hint">{hoveredInfo.hint}</div>
          </div>
        )}
        <div className="cy-floating-hud" role="toolbar" aria-label="Canvas zoom controls">
          <button type="button" className="hud-icon-btn" title="Zoom out" onClick={() => handleZoom(0.8)}>
            <ZoomOut size={14} />
          </button>
          <span className="hud-zoom-readout" data-testid="zoom-percent" title="Current canvas zoom">
            Zoom: {zoomPercent}%
          </span>
          <button type="button" className="hud-icon-btn" title="Zoom in" onClick={() => handleZoom(1.25)}>
            <ZoomIn size={14} />
          </button>
          <span className="hud-divider" aria-hidden="true" />
          <button
            type="button"
            className="hud-icon-btn"
            title="Fit graph"
            onClick={() => {
              const cy = cyRef.current;
              if (!cy) return;
              cy.fit(undefined, 36);
              setZoomPercent(Math.max(1, Math.round(cy.zoom() * 100)));
            }}
          >
            <Maximize2 size={14} />
          </button>
        </div>
        {showMinimap && nodes.length > 0 && (
          <div
            className="cy-minimap-box"
            data-testid="graph-minimap"
            title="Overview minimap — click to pan"
          >
            <canvas
              ref={minimapRef}
              width={164}
              height={96}
              className="cy-minimap-canvas"
              onClick={(e) => {
                const cy = cyRef.current;
                const bounds = minimapBoundsRef.current;
                const rect = e.currentTarget.getBoundingClientRect();
                if (!cy || !bounds || !rect.width) return;
                const cx = e.clientX - rect.left;
                const cyPx = e.clientY - rect.top;
                const gx = (cx - bounds.padX) / bounds.scale + bounds.minX;
                const gy = (cyPx - bounds.padY) / bounds.scale + bounds.minY;
                const z = cy.zoom();
                const panFn = (cy as unknown as { pan?: (p: { x: number; y: number }) => void }).pan;
                if (typeof panFn === 'function') {
                  panFn.call(cy, {
                    x: cy.width() / 2 - gx * z,
                    y: cy.height() / 2 - gy * z,
                  });
                  drawMinimap();
                }
              }}
            />
          </div>
        )}
      </div>
    </div>
  );
}
