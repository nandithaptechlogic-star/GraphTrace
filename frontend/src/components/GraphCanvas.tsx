import { useEffect, useRef } from 'react';
import cytoscape, { type Core, type ElementDefinition } from 'cytoscape';
// @ts-expect-error cytoscape-dagre has no bundled TS declarations
import dagre from 'cytoscape-dagre';
import { Expand, Maximize2, RotateCcw, ZoomIn, ZoomOut } from 'lucide-react';
import type { GraphEdge, GraphNode } from '../types/graph';

cytoscape.use(dagre);

export type LayoutMode = 'dagre' | 'cose' | 'concentric';
export type GroupMode = 'none' | 'system' | 'program';

interface GraphCanvasProps {
  nodes: GraphNode[];
  edges: GraphEdge[];
  selectedId: string | null;
  upstreamIds: Set<string>;
  downstreamIds: Set<string>;
  highlightedIds: Set<string>;
  layoutMode: LayoutMode;
  groupMode: GroupMode;
  onLayoutChange: (mode: LayoutMode) => void;
  onGroupChange: (mode: GroupMode) => void;
  onSelectNode: (nodeId: string) => void;
  onExpandNode: (nodeId: string) => void;
  onResetView: () => void;
  truncated?: boolean;
}

const NODE_COLORS: Record<string, { bg: string; border: string; shape: string; text: string }> = {
  Enterprise: { bg: '#18181b', border: '#18181b', shape: 'round-hexagon', text: '#ffffff' },
  System: { bg: '#f5f0e8', border: '#78716c', shape: 'round-rectangle', text: '#1c1917' },
  Program: { bg: '#b91c1c', border: '#7f1d1d', shape: 'round-rectangle', text: '#ffffff' },
  Section: { bg: '#1d4ed8', border: '#1e3a8a', shape: 'diamond', text: '#ffffff' },
  Paragraph: { bg: '#0f766e', border: '#134e4a', shape: 'round-tag', text: '#ffffff' },
  File: { bg: '#b45309', border: '#78350f', shape: 'barrel', text: '#ffffff' },
  BusinessRule: { bg: '#6d28d9', border: '#4c1d95', shape: 'hexagon', text: '#ffffff' },
  Variable: { bg: '#475569', border: '#1e293b', shape: 'ellipse', text: '#ffffff' },
};

export function GraphCanvas({
  nodes,
  edges,
  selectedId,
  upstreamIds,
  downstreamIds,
  highlightedIds,
  layoutMode,
  groupMode,
  onLayoutChange,
  onGroupChange,
  onSelectNode,
  onExpandNode,
  onResetView,
  truncated,
}: GraphCanvasProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const cyRef = useRef<Core | null>(null);

  useEffect(() => {
    if (!containerRef.current) return;

    const cy = cytoscape({
      container: containerRef.current,
      wheelSensitivity: 0.25,
      minZoom: 0.15,
      maxZoom: 2.8,
      style: [
        {
          selector: ':parent',
          style: {
            'background-color': '#f5f2eb',
            'background-opacity': 0.55,
            'border-color': '#a8a29e',
            'border-width': 1.5,
            'border-style': 'dashed',
            'text-valign': 'top',
            'text-halign': 'center',
            'font-size': '11px',
            'font-weight': 700,
            color: '#44403c',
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
            'text-max-width': '110px',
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
            color: '#57534e',
            'text-background-color': '#faf9f5',
            'text-background-opacity': 0.9,
            'text-background-padding': '2px',
            width: 1.8,
            'line-color': '#a8a29e',
            'target-arrow-color': '#a8a29e',
            'target-arrow-shape': 'triangle',
            'curve-style': 'bezier',
            'arrow-scale': 0.9,
          },
        },
        {
          selector: 'node.dimmed, edge.dimmed',
          style: { opacity: 0.22 },
        },
        {
          selector: 'node.upstream',
          style: {
            'border-color': '#d97706',
            'border-width': 4,
            opacity: 1,
          },
        },
        {
          selector: 'node.downstream',
          style: {
            'border-color': '#dc2626',
            'border-width': 4,
            opacity: 1,
          },
        },
        {
          selector: 'node.ai-hit',
          style: {
            'border-color': '#0284c7',
            'border-width': 4,
            opacity: 1,
          },
        },
        {
          selector: 'edge.impact-edge',
          style: {
            'line-color': '#dc2626',
            'target-arrow-color': '#dc2626',
            width: 2.8,
            opacity: 1,
          },
        },
        {
          selector: 'node:selected, node.active-node',
          style: {
            'border-color': '#111827',
            'border-width': 4,
            'underlay-color': '#b91c1c',
            'underlay-opacity': 0.22,
            'underlay-padding': 6,
            opacity: 1,
          },
        },
      ],
    });

    cy.on('tap', 'node', (evt) => {
      const id = evt.target.id();
      if (!id.startsWith('group:')) {
        onSelectNode(id);
      }
    });

    cy.on('dbltap', 'node', (evt) => {
      const id = evt.target.id();
      if (!id.startsWith('group:')) {
        onExpandNode(id);
      }
    });

    cyRef.current = cy;
    return () => {
      cy.destroy();
      cyRef.current = null;
    };
  }, [onExpandNode, onSelectNode]);

  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;

    const hasImpact = upstreamIds.size > 0 || downstreamIds.size > 0;

    // Build compound parent containers when grouping by System or Program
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
        const style = NODE_COLORS[n.nodeType] ?? {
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
        if (
          hasImpact &&
          n.id !== selectedId &&
          !upstreamIds.has(n.id) &&
          !downstreamIds.has(n.id)
        ) {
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
      const effectiveLayout = groupMode !== 'none' && layoutMode === 'dagre' ? 'cose' : layoutMode;
      const layoutOptions =
        effectiveLayout === 'dagre'
          ? { name: 'dagre', rankDir: 'LR', nodeSep: 42, rankSep: 85, animate: false }
          : effectiveLayout === 'concentric'
            ? { name: 'concentric', minNodeSpacing: 36, animate: false }
            : { name: 'cose', animate: false, nodeRepulsion: 7500, idealEdgeLength: 95 };

      cy.layout(layoutOptions as cytoscape.LayoutOptions).run();
      cy.fit(undefined, 36);
    }
  }, [nodes, edges, selectedId, upstreamIds, downstreamIds, highlightedIds, layoutMode, groupMode]);

  const handleZoom = (factor: number) => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.zoom({
      level: cy.zoom() * factor,
      renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 },
    });
  };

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
          <label className="toolbar-label" style={{ marginLeft: 6 }}>Group</label>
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
        </div>
      </div>

      {truncated && (
        <div className="canvas-banner">
          Showing bounded subgraph to keep rendering fast. Use filters, search, or double-click a node to expand.
        </div>
      )}

      <div ref={containerRef} className="cy-container" />

      <div className="canvas-legend">
        {Object.entries(NODE_COLORS).map(([type, cfg]) => (
          <span key={type} className="legend-item">
            <span className="legend-dot" style={{ background: cfg.bg }} />
            {type}
          </span>
        ))}
        <span className="legend-hint">Tip: Click to inspect • Double-click to expand neighbors</span>
      </div>
    </div>
  );
}
