export type ThemeMode = 'light' | 'dark';

export interface NodeStyleCfg {
  bg: string;
  border: string;
  shape: string;
  text: string;
}

export const LIGHT_PALETTE: Record<string, NodeStyleCfg> = {
  Enterprise: { bg: '#0f172a', border: '#020617', shape: 'round-hexagon', text: '#ffffff' },
  System: { bg: '#e2e8f0', border: '#94a3b8', shape: 'round-rectangle', text: '#0f172a' },
  Application: { bg: '#5b4dff', border: '#4338ca', shape: 'round-rectangle', text: '#ffffff' },
  Program: { bg: '#4f46e5', border: '#3730a3', shape: 'round-rectangle', text: '#ffffff' },
  Module: { bg: '#059669', border: '#047857', shape: 'round-rectangle', text: '#ffffff' },
  Class: { bg: '#7c3aed', border: '#5b21b6', shape: 'diamond', text: '#ffffff' },
  Section: { bg: '#7c3aed', border: '#5b21b6', shape: 'diamond', text: '#ffffff' },
  Paragraph: { bg: '#0d9488', border: '#115e59', shape: 'ellipse', text: '#ffffff' },
  Function: { bg: '#0284c7', border: '#0369a1', shape: 'ellipse', text: '#ffffff' },
  Endpoint: { bg: '#ea580c', border: '#c2410c', shape: 'hexagon', text: '#ffffff' },
  Copybook: { bg: '#64748b', border: '#475569', shape: 'cut-rectangle', text: '#ffffff' },
  DynamicCallTarget: { bg: '#db2777', border: '#9d174d', shape: 'octagon', text: '#ffffff' },
  File: { bg: '#059669', border: '#065f46', shape: 'round-rectangle', text: '#ffffff' },
  Table: { bg: '#ea580c', border: '#9a3412', shape: 'barrel', text: '#ffffff' },
  Column: { bg: '#64748b', border: '#475569', shape: 'ellipse', text: '#ffffff' },
  StoredProcedure: { bg: '#0891b2', border: '#155e75', shape: 'round-rectangle', text: '#ffffff' },
  View: { bg: '#14b8a6', border: '#0f766e', shape: 'round-diamond', text: '#ffffff' },
  Trigger: { bg: '#9333ea', border: '#6b21a8', shape: 'hexagon', text: '#ffffff' },
  BusinessRule: { bg: '#9333ea', border: '#6b21a8', shape: 'hexagon', text: '#ffffff' },
  Rule: { bg: '#9333ea', border: '#6b21a8', shape: 'hexagon', text: '#ffffff' },
  Variable: { bg: '#475569', border: '#334155', shape: 'ellipse', text: '#ffffff' },
};

export const DARK_PALETTE: Record<string, NodeStyleCfg> = {
  Enterprise: { bg: '#f8fafc', border: '#cbd5e1', shape: 'round-hexagon', text: '#0f172a' },
  System: { bg: '#334155', border: '#64748b', shape: 'round-rectangle', text: '#f8fafc' },
  Application: { bg: '#818cf8', border: '#c7d2fe', shape: 'round-rectangle', text: '#0f172a' },
  Program: { bg: '#6366f1', border: '#a5b4fc', shape: 'round-rectangle', text: '#ffffff' },
  Module: { bg: '#00d4a0', border: '#6ee7b7', shape: 'round-rectangle', text: '#022c22' },
  Class: { bg: '#a78bfa', border: '#ddd6fe', shape: 'diamond', text: '#1e1b4b' },
  Section: { bg: '#8b5cf6', border: '#c4b5fd', shape: 'diamond', text: '#ffffff' },
  Paragraph: { bg: '#2dd4bf', border: '#99f6e4', shape: 'ellipse', text: '#042f2e' },
  Function: { bg: '#38bdf8', border: '#bae6fd', shape: 'ellipse', text: '#082f49' },
  Endpoint: { bg: '#fb923c', border: '#fed7aa', shape: 'hexagon', text: '#431407' },
  Copybook: { bg: '#94a3b8', border: '#cbd5e1', shape: 'cut-rectangle', text: '#0f172a' },
  DynamicCallTarget: { bg: '#f472b6', border: '#fbcfe8', shape: 'octagon', text: '#500724' },
  File: { bg: '#00d4a0', border: '#6ee7b7', shape: 'round-rectangle', text: '#022c22' },
  Table: { bg: '#fb923c', border: '#fed7aa', shape: 'barrel', text: '#1c1917' },
  Column: { bg: '#64748b', border: '#94a3b8', shape: 'ellipse', text: '#f8fafc' },
  StoredProcedure: { bg: '#22d3ee', border: '#a5f3fc', shape: 'round-rectangle', text: '#083344' },
  View: { bg: '#2dd4bf', border: '#99f6e4', shape: 'round-diamond', text: '#042f2e' },
  Trigger: { bg: '#c084fc', border: '#e9d5ff', shape: 'hexagon', text: '#2e1065' },
  BusinessRule: { bg: '#c084fc', border: '#e9d5ff', shape: 'hexagon', text: '#2e1065' },
  Rule: { bg: '#c084fc', border: '#e9d5ff', shape: 'hexagon', text: '#2e1065' },
  Variable: { bg: '#475569', border: '#64748b', shape: 'ellipse', text: '#f8fafc' },
};

export function getEdgeColor(relType: string, theme: ThemeMode): string {
  const isDark = theme === 'dark';
  switch (relType) {
    case 'CALLS':
    case 'PERFORMS':
      return isDark ? '#38bdf8' : '#0284c7';
    case 'DEFINES':
    case 'DEFINED_IN':
    case 'CONTAINS':
    case 'CONTAINS_PROGRAM':
    case 'HAS_COLUMN':
    case 'HAS_SYSTEM':
      return isDark ? '#00d4a0' : '#059669';
    case 'IMPORTS':
    case 'EXPOSES':
    case 'INCLUDES':
      return isDark ? '#fb923c' : '#ea580c';
    case 'READS':
    case 'WRITES':
    case 'USES':
      return isDark ? '#fbbf24' : '#d97706';
    case 'APPLIES':
    case 'CHILD_OF':
    case 'BELONGS_TO':
    case 'HAS_TRIGGER':
      return isDark ? '#a78bfa' : '#7c3aed';
    case 'DYNAMIC_CALLS':
    case 'INHERITS_FROM':
    case 'EXTENDS':
      return isDark ? '#f472b6' : '#db2777';
    default:
      return isDark ? '#64748b' : '#94a3b8';
  }
}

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
