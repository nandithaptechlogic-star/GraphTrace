export type ThemeMode = 'light' | 'dark';

export interface NodeStyleCfg {
  bg: string;
  border: string;
  shape: string;
  text: string;
}

export const LIGHT_PALETTE: Record<string, NodeStyleCfg> = {
  Enterprise: { bg: '#111827', border: '#030712', shape: 'round-hexagon', text: '#ffffff' },
  System: { bg: '#ede9e0', border: '#78716c', shape: 'round-rectangle', text: '#1c1917' },
  Application: { bg: '#e0f2fe', border: '#0369a1', shape: 'round-rectangle', text: '#0c4a6e' },
  Program: { bg: '#b91c1c', border: '#7f1d1d', shape: 'round-rectangle', text: '#ffffff' },
  Module: { bg: '#991b1b', border: '#450a0a', shape: 'round-rectangle', text: '#ffffff' },
  Class: { bg: '#1d4ed8', border: '#1e3a8a', shape: 'diamond', text: '#ffffff' },
  Section: { bg: '#1d4ed8', border: '#1e3a8a', shape: 'diamond', text: '#ffffff' },
  Paragraph: { bg: '#0f766e', border: '#134e4a', shape: 'round-tag', text: '#ffffff' },
  Function: { bg: '#0e7490', border: '#155e75', shape: 'round-tag', text: '#ffffff' },
  Endpoint: { bg: '#047857', border: '#064e3b', shape: 'round-pentagon', text: '#ffffff' },
  Copybook: { bg: '#4338ca', border: '#312e81', shape: 'cut-rectangle', text: '#ffffff' },
  DynamicCallTarget: { bg: '#be185d', border: '#831843', shape: 'octagon', text: '#ffffff' },
  File: { bg: '#b45309', border: '#78350f', shape: 'barrel', text: '#ffffff' },
  Table: { bg: '#c2410c', border: '#7c2d12', shape: 'barrel', text: '#ffffff' },
  Column: { bg: '#64748b', border: '#334155', shape: 'ellipse', text: '#ffffff' },
  StoredProcedure: { bg: '#0369a1', border: '#0c4a6e', shape: 'round-rectangle', text: '#ffffff' },
  View: { bg: '#0d9488', border: '#115e59', shape: 'round-diamond', text: '#ffffff' },
  Trigger: { bg: '#9333ea', border: '#581c87', shape: 'hexagon', text: '#ffffff' },
  BusinessRule: { bg: '#6d28d9', border: '#4c1d95', shape: 'hexagon', text: '#ffffff' },
  Rule: { bg: '#6d28d9', border: '#4c1d95', shape: 'hexagon', text: '#ffffff' },
  Variable: { bg: '#475569', border: '#1e293b', shape: 'ellipse', text: '#ffffff' },
};

export const DARK_PALETTE: Record<string, NodeStyleCfg> = {
  Enterprise: { bg: '#f8fafc', border: '#cbd5e1', shape: 'round-hexagon', text: '#0f172a' },
  System: { bg: '#334155', border: '#94a3b8', shape: 'round-rectangle', text: '#f8fafc' },
  Application: { bg: '#0284c7', border: '#7dd3fc', shape: 'round-rectangle', text: '#ffffff' },
  Program: { bg: '#ef4444', border: '#fca5a5', shape: 'round-rectangle', text: '#ffffff' },
  Module: { bg: '#dc2626', border: '#fecaca', shape: 'round-rectangle', text: '#ffffff' },
  Class: { bg: '#3b82f6', border: '#93c5fd', shape: 'diamond', text: '#ffffff' },
  Section: { bg: '#3b82f6', border: '#93c5fd', shape: 'diamond', text: '#ffffff' },
  Paragraph: { bg: '#14b8a6', border: '#5eead4', shape: 'round-tag', text: '#042f2e' },
  Function: { bg: '#06b6d4', border: '#67e8f9', shape: 'round-tag', text: '#083344' },
  Endpoint: { bg: '#10b981', border: '#a7f3d0', shape: 'round-pentagon', text: '#022c22' },
  Copybook: { bg: '#6366f1', border: '#a5b4fc', shape: 'cut-rectangle', text: '#ffffff' },
  DynamicCallTarget: { bg: '#db2777', border: '#f9a8d4', shape: 'octagon', text: '#ffffff' },
  File: { bg: '#f59e0b', border: '#fde68a', shape: 'barrel', text: '#1c1917' },
  Table: { bg: '#fb923c', border: '#fed7aa', shape: 'barrel', text: '#1c1917' },
  Column: { bg: '#64748b', border: '#cbd5e1', shape: 'ellipse', text: '#f8fafc' },
  StoredProcedure: { bg: '#0ea5e9', border: '#bae6fd', shape: 'round-rectangle', text: '#082f49' },
  View: { bg: '#2dd4bf', border: '#99f6e4', shape: 'round-diamond', text: '#042f2e' },
  Trigger: { bg: '#a855f7', border: '#e9d5ff', shape: 'hexagon', text: '#ffffff' },
  BusinessRule: { bg: '#8b5cf6', border: '#c4b5fd', shape: 'hexagon', text: '#ffffff' },
  Rule: { bg: '#8b5cf6', border: '#c4b5fd', shape: 'hexagon', text: '#ffffff' },
  Variable: { bg: '#475569', border: '#94a3b8', shape: 'ellipse', text: '#f8fafc' },
};

export interface SvgGroupInput {
  id: string;
  label: string;
  x1: number;
  y1: number;
  x2: number;
  y2: number;
}

export interface SvgNodeInput {
  id: string;
  label: string;
  nodeType: string;
  x: number;
  y: number;
}

export interface SvgEdgeInput {
  source: string;
  target: string;
  label: string;
}

function escXml(s: string): string {
  return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

/** Build standalone SVG markup from positioned graph nodes, edges, and compound parent group boxes. */
export function buildGraphSvgString(params: {
  theme: ThemeMode;
  nodes: SvgNodeInput[];
  edges: SvgEdgeInput[];
  groups?: SvgGroupInput[];
  pad?: number;
}): string {
  const { theme, nodes, edges, groups = [], pad = 90 } = params;
  if (nodes.length === 0) return '';

  const palette = theme === 'dark' ? DARK_PALETTE : LIGHT_PALETTE;
  const positions = new Map<string, { x: number; y: number }>();
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;

  for (const n of nodes) {
    positions.set(n.id, { x: n.x, y: n.y });
    minX = Math.min(minX, n.x);
    minY = Math.min(minY, n.y);
    maxX = Math.max(maxX, n.x);
    maxY = Math.max(maxY, n.y);
  }
  for (const g of groups) {
    minX = Math.min(minX, g.x1);
    minY = Math.min(minY, g.y1);
    maxX = Math.max(maxX, g.x2);
    maxY = Math.max(maxY, g.y2);
  }

  const width = Math.max(480, Math.round(maxX - minX + pad * 2));
  const height = Math.max(320, Math.round(maxY - minY + pad * 2));
  const shiftX = pad - minX;
  const shiftY = pad - minY;
  const bg = theme === 'dark' ? '#0b1120' : '#f8fafc';
  const edgeColor = theme === 'dark' ? '#64748b' : '#475569';
  const edgeText = theme === 'dark' ? '#cbd5e1' : '#334155';
  const groupBg = theme === 'dark' ? '#172033' : '#eceef4';
  const groupBorder = theme === 'dark' ? '#475569' : '#94a3b8';
  const groupText = theme === 'dark' ? '#e2e8f0' : '#334155';

  const groupEls: string[] = [];
  for (const g of groups) {
    const gx = Math.round(g.x1 + shiftX);
    const gy = Math.round(g.y1 + shiftY);
    const gw = Math.max(120, Math.round(g.x2 - g.x1));
    const gh = Math.max(60, Math.round(g.y2 - g.y1));
    groupEls.push(
      `<rect class="svg-group" data-group-id="${escXml(g.id)}" x="${gx}" y="${gy}" width="${gw}" height="${gh}" rx="10" fill="${groupBg}" fill-opacity="0.65" stroke="${groupBorder}" stroke-width="1.5" stroke-dasharray="6,4" />`,
    );
    groupEls.push(
      `<text class="svg-group-label" x="${Math.round(gx + gw / 2)}" y="${gy + 16}" fill="${groupText}" font-size="11" font-weight="700" font-family="sans-serif" text-anchor="middle">${escXml(g.label)}</text>`,
    );
  }

  const edgeEls: string[] = [];
  for (const e of edges) {
    const sp = positions.get(e.source);
    const tp = positions.get(e.target);
    if (!sp || !tp) continue;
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
      `<text x="${mx}" y="${my - 4}" fill="${edgeText}" font-size="9" font-family="sans-serif" text-anchor="middle">${escXml(e.label)}</text>`,
    );
  }

  const nodeEls: string[] = [];
  for (const n of nodes) {
    const cx = Math.round(n.x + shiftX);
    const cyPos = Math.round(n.y + shiftY);
    const style = palette[n.nodeType] ?? palette.Program;
    const lbl = n.label.slice(0, 26);
    const boxW = Math.max(88, Math.min(180, lbl.length * 7 + 20));
    const boxH = 30;
    nodeEls.push(
      `<rect class="svg-node" x="${cx - boxW / 2}" y="${cyPos - boxH / 2}" width="${boxW}" height="${boxH}" rx="6" fill="${style.bg}" stroke="${style.border}" stroke-width="1.8" />`,
    );
    nodeEls.push(
      `<text x="${cx}" y="${cyPos + 4}" fill="${style.text}" font-size="10.5" font-weight="600" font-family="sans-serif" text-anchor="middle">${escXml(lbl)}</text>`,
    );
  }

  return [
    `<?xml version="1.0" encoding="UTF-8"?>`,
    `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}">`,
    `<defs><marker id="arrow" viewBox="0 0 10 10" refX="20" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M 0 1 L 10 5 L 0 9 z" fill="${edgeColor}" /></marker></defs>`,
    `<rect width="100%" height="100%" fill="${bg}" />`,
    groupEls.length > 0 ? `<g data-layer="groups">${groupEls.join('')}</g>` : '',
    `<g data-layer="edges">${edgeEls.join('')}</g>`,
    `<g data-layer="nodes">${nodeEls.join('')}</g>`,
    `</svg>`,
  ]
    .filter(Boolean)
    .join('\n');
}
