import { describe, expect, it } from 'vitest';
import { buildGraphSvgString } from '../utils/exportSvg';

describe('buildGraphSvgString', () => {
  it('includes compound parent group rectangles and theme-appropriate colors', () => {
    const svg = buildGraphSvgString({
      theme: 'dark',
      groups: [
        {
          id: 'group:BANKING_CORE',
          label: 'BANKING_CORE',
          x1: 50,
          y1: 40,
          x2: 360,
          y2: 260,
        },
      ],
      nodes: [
        { id: 'prog:BATCHSET', label: 'BATCHSET', nodeType: 'Program', x: 140, y: 140 },
        { id: 'prog:ACCTMGR', label: 'ACCTMGR', nodeType: 'Program', x: 280, y: 180 },
      ],
      edges: [{ source: 'prog:BATCHSET', target: 'prog:ACCTMGR', label: 'CALLS' }],
    });

    expect(svg).toContain('<svg xmlns="http://www.w3.org/2000/svg"');
    expect(svg).toContain('fill="#0b1120"');
    expect(svg).toContain('data-layer="groups"');
    expect(svg).toContain('class="svg-group"');
    expect(svg).toContain('data-group-id="group:BANKING_CORE"');
    expect(svg).toContain('BANKING_CORE');
    expect(svg).toContain('BATCHSET');
    expect(svg).toContain('ACCTMGR');
    expect(svg).toContain('CALLS');
  });

  it('uses light theme canvas and group styling when theme is light', () => {
    const svg = buildGraphSvgString({
      theme: 'light',
      groups: [{ id: 'g1', label: 'SYS', x1: 0, y1: 0, x2: 200, y2: 120 }],
      nodes: [{ id: 'n1', label: 'PROG1', nodeType: 'Program', x: 100, y: 60 }],
      edges: [],
    });
    expect(svg).toContain('fill="#f8fafc"');
    expect(svg).toContain('fill="#eceef4"');
    expect(svg).toContain('PROG1');
  });
});
