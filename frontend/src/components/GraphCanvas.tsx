import { useEffect, useRef } from 'react';
import cytoscape, { type Core, type ElementDefinition } from 'cytoscape';
// @ts-expect-error cytoscape-dagre has no bundled TS declarations
import dagre from 'cytoscape-dagre';
import { Download, Expand, Maximize2, RotateCcw, ZoomIn, ZoomOut } from 'lucide-react';
import type { GraphEdge, GraphNode } from '../types/graph';

cytoscape.use(dagre);

export type LayoutMode = 'dagre' | 'cose' | 'concentric';
export type GroupMode = 'none' | 'system' | 'program';
export type ThemeMode = 'light' | 'dark';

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
  onPrevPage?: () => void;
  onNextPage?: () => void;
  onLayoutChange: (mode: LayoutMode) => void;
  onGroupChange: (mode: GroupMode) => void;
  onSelectNode: (nodeId: string) => void;
  onExpandNode: (nodeId: string) => void;
  onResetView: () => void;
  truncated?: boolean;
}

interface NodeStyleCfg {
  bg: string;
  border: string;
  shape: string;
  text: string;
}

const LIGHT_PALETTE: Record<string, NodeStyleCfg> = {
  Enterprise: { bg: '#111827', border: '#030712', shape: 'round-hexagon', text: '#ffffff' },
  System: { bg: '#ede9e0', border: '#78716c', shape: 'round-rectangle', text: '#1c1917' },
  Application: { bg: '#e0f2fe', border: '#0369a1', shape: 'round-rectangle', text: '#0c4a6e' },
  Program: { bg: '#b91c1c', border: '#7f1d1d', shape: 'round-rectangle', text: '#ffffff' },
  Section: { bg: '#1d4ed8', border: '#1e3a8a', shape: 'diamond', text: '#ffffff' },
  Paragraph: { bg: '#0f766e', border: '#134e4a', shape: 'round-tag', text: '#ffffff' },
  Function: { bg: '#0e7490', border: '#155e75', shape: 'round-tag', text: '#ffffff' },
  Copybook: { bg: '#4338ca', border: '#312e81', shape: 'cut-rectangle', text: '#ffffff' },
  File: { bg: '#b45309', border: '#78350f', shape: 'barrel', text: '#ffffff' },
  Table: { bg: '#c2410c', border: '#7c2d12', shape: 'barrel', text: '#ffffff' },
  Column: { bg: '#64748b', border: '#334155', shape: 'ellipse', text: '#ffffff' },
  StoredProcedure: { bg: '#0369a1', border: '#0c4a6e', shape: 'round-rectangle', text: '#ffffff' },
  View: { bg: '#0d9488', border: '#115e59', shape: 'round-diamond', text: '#ffffff' },
  BusinessRule: { bg: '#6d28d9', border: '#4c1d95', shape: 'hexagon', text: '#ffffff' },
  Rule: { bg: '#6d28d9', border: '#4c1d95', shape: 'hexagon', text: '#ffffff' },
  Variable: { bg: '#475569', border: '#1e293b', shape: 'ellipse', text: '#ffffff' },
};

const DARK_PALETTE: Record<string, NodeStyleCfg> = {
  Enterprise: { bg: '#f8fafc', border: '#cbd5e1', shape: 'round-hexagon', text: '#0f172a' },
  System: { bg: '#334155', border: '#94a3b8', shape: 'round-rectangle', text: '#f8fafc' },
  Application: { bg: '#0284c7', border: '#7dd3fc', shape: 'round-rectangle', text: '#ffffff' },
  Program: { bg: '#ef4444', border: '#fca5a5', shape: 'round-rectangle', text: '#ffffff' },
  Section: { bg: '#3b82f6', border: '#93c5fd', shape: 'diamond', text: '#ffffff' },
  Paragraph: { bg: '#14b8a6', border: '#5eead4', shape: 'round-tag', text: '#042f2e' },
  Function: { bg: '#06b6d4', border: '#67e8f9', shape: 'round-tag', text: '#083344' },
  Copybook: { bg: '#6366f1', border: '#a5b4fc', shape: 'cut-rectangle', text: '#ffffff' },
  File: { bg: '#f59e0b', border: '#fde68a', shape: 'barrel', text: '#1c1917' },
  Table: { bg: '#fb923c', border: '#fed7aa', shape: 'barrel', text: '#1c1917' },
  Column: { bg: '#64748b', border: '#cbd5e1', shape: 'ellipse', text: '#f8fafc' },
  StoredProcedure: { bg: '#0ea5e9', border: '#bae6fd', shape: 'round-rectangle', text: '#082f49' },
  View: { bg: '#2dd4bf', border: '#99f6e4', shape: 'round-diamond', text: '#042f2e' },
  BusinessRule: { bg: '#8b5cf6', border: '#c4b5fd', shape: 'hexagon', text: '#ffffff' },
  Rule: { bg: '#8b5cf6', border: '#c4b5fd', shape: 'hexagon', text: '#ffffff' },
  Variable: { bg: '#475569', border: '#94a3b8', shape: 'ellipse', text: '#f8fafc' },
};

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
        'font-size': '11px',
        'font-family': 'Inter, system-ui, sans-serif',
        'font-weight': 600,
        'text-valign': 'center',
        'text-halign': 'center',
        'text-wrap': 'wrap',
        'text-max-width': '112px',
        width: 'label',
        height: 'label',
        padding: '10px',
        'background-color': 'data(bg)',
        'border-color': 'data(border)',
        'border-width': 2,
        color: 'data(textColor)',
        shape: 'data(shape)' as unknown as cytoscape.Css.NodeShape,
        'transition-property': 'border-width, border-color, opacity',
        'transition-duration': 150,
      },
    },
    {
      selector: 'edge',
      style: {
        label: 'data(type)',
        'font-size': '9px',
        'font-weight': 600,
        color: isDark ? '#cbd5e1' : '#475569',
        'text-background-color': isDark ? '#0d1320' : '#f8f9fc',
        'text-background-opacity': 0.92,
        'text-background-padding': '2px',
        width: 1.8,
        'line-color': isDark ? '#475569' : '#94a3b8',
        'target-arrow-color': isDark ? '#64748b' : '#64748b',
        'target-arrow-shape': 'triangle',
        'curve-style': 'bezier',
        'arrow-scale': 0.9,
      },
    },
    {
      selector: 'edge[type = "READS"], edge[type = "WRITES"]',
      style: {
        'line-style': 'dashed',
        'line-color': isDark ? '#f59e0b' : '#b45309',
        'target-arrow-color': isDark ? '#f59e0b' : '#b45309',
      },
    },
    {
      selector: 'edge[type = "CALLS"], edge[type = "PERFORMS"]',
      style: {
        width: 2.2,
        'line-color': isDark ? '#60a5fa' : '#2563eb',
        'target-arrow-color': isDark ? '#60a5fa' : '#2563eb',
      },
    },
    {
      selector: 'edge[type = "APPLIES"]',
      style: {
        'line-color': isDark ? '#a78bfa' : '#7c3aed',
        'target-arrow-color': isDark ? '#a78bfa' : '#7c3aed',
      },
    },
    {
      selector: 'node.dimmed, edge.dimmed',
      style: { opacity: 0.2 },
    },
    {
      selector: 'node.upstream',
      style: {
        'border-color': '#f59e0b',
        'border-width': 4,
        opacity: 1,
      },
    },
    {
      selector: 'node.downstream',
      style: {
        'border-color': '#ef4444',
        'border-width': 4,
        opacity: 1,
      },
    },
    {
      selector: 'node.ai-hit',
      style: {
        'border-color': '#38bdf8',
        'border-width': 4,
        opacity: 1,
      },
    },
    {
      selector: 'edge.impact-edge',
      style: {
        'line-color': '#ef4444',
        'target-arrow-color': '#ef4444',
        width: 2.8,
        opacity: 1,
      },
    },
    {
      selector: 'node:selected, node.active-node',
      style: {
        'border-color': isDark ? '#f8fafc' : '#0f172a',
        'border-width': 4,
        'underlay-color': '#ef4444',
        'underlay-opacity': 0.28,
        'underlay-padding': 6,
        opacity: 1,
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
  onPrevPage,
  onNextPage,
  onLayoutChange,
  onGroupChange,
  onSelectNode,
  onExpandNode,
  onResetView,
  truncated,
}: GraphCanvasProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const cyRef = useRef<Core | null>(null);
  const onSelectRef = useRef(onSelectNode);
  const onExpandRef = useRef(onExpandNode);
  onSelectRef.current = onSelectNode;
  onExpandRef.current = onExpandNode;

  useEffect(() => {
    if (!containerRef.current) return;

    const cy = cytoscape({
      container: containerRef.current,
      wheelSensitivity: 0.25,
      minZoom: 0.15,
      maxZoom: 2.8,
      style: buildCytoscapeStyles(theme),
    });

    cy.on('tap', 'node', (evt) => {
      const id = evt.target.id();
      if (!id.startsWith('group:')) {
        onSelectRef.current(id);
      }
    });

    cy.on('dbltap', 'node', (evt) => {
      const id = evt.target.id();
      if (!id.startsWith('group:')) {
        onExpandRef.current(id);
      }
    });

    const observer = new ResizeObserver(() => {
      cy.resize();
      if (cy.nodes().length > 0) {
        cy.fit(undefined, 36);
      }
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
    cy.style(buildCytoscapeStyles(theme));
  }, [theme]);

  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;

    const palette = theme === 'dark' ? DARK_PALETTE : LIGHT_PALETTE;
    const hasImpact = upstreamIds.size > 0 || downstreamIds.size > 0;

    const groupContainers = new Map<string, ElementDefinition>();
    const nodeParents = new Map<string, string>();
    if (groupMode !== 'none') {
      for (const n of nodes) {
        if (groupMode === 'system' && typeof n.properties.systemName === 'string' && n.nodeType !== 'System') {
          const gid = `group:sys:${n.properties.systemName}`;
          nodeParents.set(n.id, gid);
          if (!groupContainers.has(gid)) {
            groupContainers.set(gid, { data: { id: gid, label: `System: ${n.properties.systemName}` } });
          }
        } else if (groupMode === 'program' && typeof n.properties.programId === 'string' && n.nodeType !== 'Program') {
          const gid = `group:prog:${n.properties.programId}`;
          nodeParents.set(n.id, gid);
          if (!groupContainers.has(gid)) {
            groupContainers.set(gid, { data: { id: gid, label: `Program: ${n.properties.programId}` } });
          }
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

        const shortLabel = n.label.length > 26 ? `${n.label.slice(0, 23)}...` : n.label;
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
          },
          classes: classes.join(' '),
        };
      }),
    ];

    cy.elements().remove();
    cy.add(elements);

    if (nodes.length > 0) {
      const effectiveLayout =
        (groupMode !== 'none' || nodes.length > 45) && layoutMode === 'dagre' ? 'concentric' : layoutMode;
      const layoutOptions =
        effectiveLayout === 'dagre'
          ? { name: 'dagre', rankDir: 'LR', nodeSep: 46, rankSep: 92, animate: false }
          : effectiveLayout === 'concentric'
            ? { name: 'concentric', minNodeSpacing: 34, animate: false, padding: 28, avoidOverlap: true }
            : {
                name: 'cose',
                animate: false,
                nodeRepulsion: 5500,
                idealEdgeLength: 75,
                gravity: 1.8,
                nodeOverlap: 18,
                padding: 28,
              };

      cy.layout(layoutOptions as cytoscape.LayoutOptions).run();
      cy.fit(undefined, 36);
    }
  }, [nodes, edges, selectedId, upstreamIds, downstreamIds, highlightedIds, layoutMode, groupMode, theme]);

  const handleZoom = (factor: number) => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.zoom({
      level: cy.zoom() * factor,
      renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 },
    });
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
    const str = val == null ? '' : String(val);
    return /[",\r\n]/.test(str) ? `"${str.replace(/"/g, '""')}"` : str;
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

    const positions = new Map<string, { x: number; y: number }>();
    let minX = Infinity;
    let minY = Infinity;
    let maxX = -Infinity;
    let maxY = -Infinity;
    cyNodes.forEach((n) => {
      const p = n.position();
      positions.set(n.id(), p);
      minX = Math.min(minX, p.x);
      minY = Math.min(minY, p.y);
      maxX = Math.max(maxX, p.x);
      maxY = Math.max(maxY, p.y);
    });

    const pad = 90;
    const width = Math.max(480, Math.round(maxX - minX + pad * 2));
    const height = Math.max(320, Math.round(maxY - minY + pad * 2));
    const shiftX = pad - minX;
    const shiftY = pad - minY;
    const bg = theme === 'dark' ? '#0b1120' : '#f8fafc';
    const edgeColor = theme === 'dark' ? '#64748b' : '#475569';
    const edgeText = theme === 'dark' ? '#cbd5e1' : '#334155';
    const escXml = (s: string) =>
      s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

    const edgeEls: string[] = [];
    cy.edges().forEach((e) => {
      const sp = positions.get(e.source().id());
      const tp = positions.get(e.target().id());
      if (!sp || !tp) return;
      const x1 = Math.round(sp.x + shiftX);
      const y1 = Math.round(sp.y + shiftY);
      const x2 = Math.round(tp.x + shiftX);
      const y2 = Math.round(tp.y + shiftY);
      const mx = Math.round((x1 + x2) / 2);
      const my = Math.round((y1 + y2) / 2);
      edgeEls.push(
        `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${edgeColor}" stroke-width="1.6" marker-end="url(#arrow)" />`,
      );
      edgeEls.push(
        `<text x="${mx}" y="${my - 4}" fill="${edgeText}" font-size="9" font-family="sans-serif" text-anchor="middle">${escXml(String(e.data('label') ?? ''))}</text>`,
      );
    });

    const nodeEls: string[] = [];
    cyNodes.forEach((n) => {
      const p = positions.get(n.id());
      if (!p) return;
      const cx = Math.round(p.x + shiftX);
      const cyPos = Math.round(p.y + shiftY);
      const nType = String(n.data('nodeType') ?? 'Program');
      const style = activePalette[nType] ?? activePalette.Program;
      const lbl = String(n.data('label') ?? n.id()).slice(0, 26);
      const boxW = Math.max(88, Math.min(180, lbl.length * 7 + 20));
      const boxH = 30;
      nodeEls.push(
        `<rect x="${cx - boxW / 2}" y="${cyPos - boxH / 2}" width="${boxW}" height="${boxH}" rx="6" fill="${style.bg}" stroke="${style.border}" stroke-width="1.8" />`,
      );
      nodeEls.push(
        `<text x="${cx}" y="${cyPos + 4}" fill="${style.text}" font-size="10.5" font-weight="600" font-family="sans-serif" text-anchor="middle">${escXml(lbl)}</text>`,
      );
    });

    const svg = [
      `<?xml version="1.0" encoding="UTF-8"?>`,
      `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}">`,
      `<defs><marker id="arrow" viewBox="0 0 10 10" refX="20" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M 0 1 L 10 5 L 0 9 z" fill="${edgeColor}" /></marker></defs>`,
      `<rect width="100%" height="100%" fill="${bg}" />`,
      `<g>${edgeEls.join('')}</g>`,
      `<g>${nodeEls.join('')}</g>`,
      `</svg>`,
    ].join('\n');
    downloadBlob(svg, 'image/svg+xml;charset=utf-8', 'svg');
  };

  const activeLegendTypes = ['Enterprise', 'System', 'Program', 'Section', 'Paragraph', 'File', 'Table', 'BusinessRule', 'Variable'];
  const activePalette = theme === 'dark' ? DARK_PALETTE : LIGHT_PALETTE;
  const effectiveLayoutLabel =
    (groupMode !== 'none' || nodes.length > 45) && layoutMode === 'dagre' ? 'Auto Concentric' : layoutMode;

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
            <option value="dagre">Hierarchical (Dagre)</option>
            <option value="cose">Force-Directed (COSE)</option>
            <option value="concentric">Concentric</option>
          </select>
          <label className="toolbar-label" style={{ marginLeft: 4 }}>Group</label>
          <select
            aria-label="Group nodes"
            value={groupMode}
            onChange={(e) => onGroupChange(e.target.value as GroupMode)}
            className="select-compact"
          >
            <option value="none">No Grouping</option>
            <option value="system">Group by System</option>
            <option value="program">Group by Program</option>
          </select>
        </div>

        <div className="toolbar-group">
          <button type="button" className="icon-btn" title="Zoom in" onClick={() => handleZoom(1.25)}>
            <ZoomIn size={15} />
          </button>
          <button type="button" className="icon-btn" title="Zoom out" onClick={() => handleZoom(0.8)}>
            <ZoomOut size={15} />
          </button>
          <button type="button" className="icon-btn" title="Fit graph" onClick={() => cyRef.current?.fit(undefined, 36)}>
            <Maximize2 size={15} />
          </button>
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
          <button type="button" className="btn-secondary-sm" onClick={onResetView}>
            <RotateCcw size={14} /> Reset
          </button>
          <span className="export-group" title="Export visible graph">
            <Download size={13} className="muted-icon" />
            <button type="button" className="btn-export-sm" disabled={nodes.length === 0} onClick={handleExportJson}>
              JSON
            </button>
            <button type="button" className="btn-export-sm" disabled={nodes.length === 0} onClick={handleExportCsv}>
              CSV
            </button>
            <button type="button" className="btn-export-sm" disabled={nodes.length === 0} onClick={handleExportPng}>
              PNG
            </button>
            <button type="button" className="btn-export-sm" disabled={nodes.length === 0} onClick={handleExportSvg}>
              SVG
            </button>
          </span>
        </div>
      </div>

      <div className="workspace-kpi-bar">
        <span>
          View: <strong>{levelLabel ?? 'Graph'}</strong> ({effectiveLayoutLabel})
        </span>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
          <span>
            Showing <strong>{nodes.length}</strong> nodes &bull; <strong>{edges.length}</strong> edges
            {typeof totalDbNodes === 'number' ? ` (of ${totalDbNodes} in Neo4j)` : ''}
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
        </span>
      </div>

      {truncated && (
        <div className="canvas-banner">
          Showing bounded subgraph to keep rendering fast. Use filters, search, or double-click a node to expand.
        </div>
      )}

      <div ref={containerRef} className="cy-container" />

      <div className="canvas-legend">
        {activeLegendTypes.map((type) => (
          <span key={type} className="legend-item">
            <span className="legend-dot" style={{ background: activePalette[type].bg }} />
            {type}
          </span>
        ))}
        <span className="legend-hint">Click to inspect &bull; Double-click to expand</span>
      </div>
    </div>
  );
}
