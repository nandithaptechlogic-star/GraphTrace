import '@testing-library/jest-dom/vitest';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AUTH_TOKEN_STORAGE_KEY, api } from '../api/client';
import App from '../App';
import type {
  AIQueryResponse,
  AuthUser,
  GraphNode,
  ImpactResponse,
  NodeDetails,
  SubgraphResponse,
} from '../types/graph';

const cyHandlers: Record<string, ((evt: { target: { id: () => string } }) => void)[]> = {};
let mockZoomLevel = 1;
let lastAddedElements: Array<{ data?: Record<string, unknown> }> = [];

const mockCyNodes: Array<{
  id: () => string;
  isParent: () => boolean;
  position: () => { x: number; y: number };
  boundingBox: () => { x1: number; y1: number; x2: number; y2: number };
  data: (k: string) => unknown;
  removeClass: () => void;
  addClass: () => void;
}> = [
  {
    id: () => 'group:BANKING_CORE',
    isParent: () => true,
    position: () => ({ x: 180, y: 120 }),
    boundingBox: () => ({ x1: 40, y1: 30, x2: 320, y2: 210 }),
    data: (k: string) => (k === 'label' ? 'BANKING_CORE' : undefined),
    removeClass: vi.fn(),
    addClass: vi.fn(),
  },
  {
    id: () => 'prog:BATCHSET',
    isParent: () => false,
    position: () => ({ x: 120, y: 100 }),
    boundingBox: () => ({ x1: 80, y1: 80, x2: 160, y2: 120 }),
    data: (k: string) => (k === 'label' ? 'BATCHSET' : k === 'nodeType' ? 'Program' : undefined),
    removeClass: vi.fn(),
    addClass: vi.fn(),
  },
  {
    id: () => 'prog:ACCTMGR',
    isParent: () => false,
    position: () => ({ x: 240, y: 140 }),
    boundingBox: () => ({ x1: 200, y1: 120, x2: 280, y2: 160 }),
    data: (k: string) => (k === 'label' ? 'ACCTMGR' : k === 'nodeType' ? 'Program' : undefined),
    removeClass: vi.fn(),
    addClass: vi.fn(),
  },
];

vi.mock('cytoscape', () => {
  const mkCollection = (items: typeof mockCyNodes) => ({
    length: items.length,
    filter: (fn: ((item: (typeof mockCyNodes)[number]) => boolean) | string) => {
      if (typeof fn === 'string') {
        if (fn === ':parent') return mkCollection(items.filter((x) => x.isParent()));
        return mkCollection(items);
      }
      return mkCollection(items.filter(fn));
    },
    map: <T,>(fn: (item: (typeof mockCyNodes)[number]) => T) => items.map(fn),
    forEach: (fn: (item: (typeof mockCyNodes)[number]) => void) => items.forEach(fn),
  });

  const cyFactory = () => ({
    on: (event: string, selectorOrCb: string | ((evt: { target: { id: () => string } }) => void), cb?: (evt: { target: { id: () => string } }) => void) => {
      const key = typeof selectorOrCb === 'string' ? `${event}:${selectorOrCb}` : event;
      const fn = typeof selectorOrCb === 'function' ? selectorOrCb : cb;
      if (fn) {
        cyHandlers[key] = cyHandlers[key] ?? [];
        cyHandlers[key].push(fn);
      }
    },
    destroy: vi.fn(),
    resize: vi.fn(),
    fit: vi.fn(() => {
      mockZoomLevel = 1;
    }),
    zoom: vi.fn((arg?: { level: number }) => {
      if (arg && typeof arg === 'object' && 'level' in arg) {
        mockZoomLevel = arg.level;
      }
      return mockZoomLevel;
    }),
    width: () => 800,
    height: () => 600,
    batch: (cb: () => void) => cb(),
    elements: () => ({ remove: vi.fn() }),
    add: vi.fn((els: Array<{ data?: Record<string, unknown> }>) => {
      lastAddedElements = Array.isArray(els) ? els : [];
    }),
    layout: () => ({ run: vi.fn() }),
    style: () => ({ update: vi.fn() }),
    nodes: (selector?: string) =>
      selector === ':parent'
        ? mkCollection(mockCyNodes.filter((n) => n.isParent()))
        : mkCollection(mockCyNodes),
    edges: () => ({
      map: <T,>(fn: (e: { source: () => { id: () => string }; target: () => { id: () => string }; data: (k: string) => string }) => T) =>
        [
          {
            source: () => ({ id: () => 'prog:BATCHSET' }),
            target: () => ({ id: () => 'prog:ACCTMGR' }),
            data: () => 'CALLS',
          },
        ].map(fn),
      forEach: vi.fn(),
    }),
    png: () => 'data:image/png;base64,AAAA',
    $id: () => ({ addClass: vi.fn(), empty: false }),
  });
  (cyFactory as unknown as { use: () => void }).use = vi.fn();
  return { default: cyFactory };
});

vi.mock('cytoscape-dagre', () => ({ default: {} }));
vi.mock('cytoscape-fcose', () => ({ default: {} }));

if (typeof globalThis.ResizeObserver === 'undefined') {
  globalThis.ResizeObserver = class ResizeObserver {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
}

const NODE_BATCHSET: GraphNode = {
  id: 'prog:BATCHSET',
  label: 'BATCHSET',
  nodeType: 'Program',
  properties: {
    programId: 'BATCHSET',
    system: 'BANKING_CORE',
    sourceFile: 'BATCHSET.cbl',
    startLine: 1,
  },
};

const NODE_ACCTMGR: GraphNode = {
  id: 'prog:ACCTMGR',
  label: 'ACCTMGR',
  nodeType: 'Program',
  properties: {
    programId: 'ACCTMGR',
    system: 'BANKING_CORE',
    sourceFile: 'ACCTMGR.cbl',
    startLine: 1,
    expandedStartLine: 1,
  },
};

const BASE_OVERVIEW: SubgraphResponse = {
  nodes: [NODE_BATCHSET, NODE_ACCTMGR],
  edges: [
    {
      id: 'e1',
      source: 'prog:BATCHSET',
      target: 'prog:ACCTMGR',
      type: 'CALLS',
      properties: { sourceFile: 'BATCHSET.cbl', startLine: 72 },
    },
  ],
  truncated: false,
  hasMore: false,
  offset: 0,
  limit: 140,
};

const DETAILS_BATCHSET: NodeDetails = {
  node: NODE_BATCHSET,
  outgoing: [{ relType: 'CALLS', relProps: {}, node: NODE_ACCTMGR }],
  incoming: [],
  sourceSnippet: { file: 'BATCHSET.cbl', lines: [{ line: 1, text: '       PROGRAM-ID. BATCHSET.' }] },
};

const DETAILS_ACCTMGR: NodeDetails = {
  node: NODE_ACCTMGR,
  outgoing: [],
  incoming: [{ relType: 'CALLS', relProps: {}, node: NODE_BATCHSET }],
  sourceSnippet: { file: 'ACCTMGR.cbl', lines: [{ line: 1, text: '       PROGRAM-ID. ACCTMGR.' }] },
};

const TEST_ADMIN_USER: AuthUser = {
  username: 'admin',
  displayName: 'System Administrator',
  role: 'admin',
  allowedProjects: ['*'],
  permissions: ['graph:read', 'ai:query', 'impact:read', 'ingest:write', 'project:delete', 'admin:manage'],
};

describe('CogniVex App UI & State Regression Suite', () => {
  beforeEach(() => {
    localStorage.clear();
    localStorage.setItem(AUTH_TOKEN_STORAGE_KEY, 'test-jwt-token');
    window.location.hash = '';
    document.documentElement.dataset.theme = 'light';
    vi.restoreAllMocks();

    vi.spyOn(api, 'me').mockResolvedValue({ user: TEST_ADMIN_USER });

    vi.spyOn(api, 'health').mockResolvedValue({
      status: 'ok',
      service: 'cognivex',
      ai_provider: 'ollama',
      neo4j: { connected: true, database: 'neo4j', uri_scheme: 'bolt' },
    });
    vi.spyOn(api, 'stats').mockResolvedValue({
      totalNodes: 217,
      totalEdges: 320,
      isEmpty: false,
      nodesByType: { Program: 4, File: 3 },
      edgesByType: { CALLS: 5, READS: 4 },
    });
    vi.spyOn(api, 'overview').mockResolvedValue(BASE_OVERVIEW);
    vi.spyOn(api, 'groups').mockImplementation(async (groupBy: 'system' | 'program') => ({
      groupBy,
      offset: 0,
      limit: 80,
      hasMore: false,
      nextOffset: null,
      groups: [
        {
          id: `cluster:${groupBy}:BANKING_CORE`,
          key: groupBy === 'system' ? 'BANKING_CORE' : 'BATCHSET',
          label: groupBy === 'system' ? 'BANKING_CORE (12)' : 'BATCHSET (18)',
          groupBy,
          nodeCount: groupBy === 'system' ? 12 : 18,
          programCount: groupBy === 'system' ? 3 : 1,
          unitCount: 5,
          systemName: 'BANKING_CORE',
          sampleTypes: ['Program', 'Paragraph'],
        },
      ],
      clusterSubgraph: {
        nodes: [
          {
            id: `cluster:${groupBy}:BANKING_CORE`,
            label: groupBy === 'system' ? 'BANKING_CORE (12)' : 'BATCHSET (18)',
            nodeType: groupBy === 'system' ? 'System' : 'Program',
            properties: { nodeCount: 12 },
          },
        ],
        edges: [],
        truncated: false,
      },
    }));
    vi.spyOn(api, 'nodeDetails').mockImplementation(async (id: string) =>
      id === NODE_ACCTMGR.id ? DETAILS_ACCTMGR : DETAILS_BATCHSET,
    );
    vi.spyOn(api, 'search').mockImplementation(async (q: string) => ({
      query: q,
      count: q.includes('NOPE') ? 0 : 1,
      results: q.includes('NOPE') ? [] : [NODE_ACCTMGR],
    }));
    vi.spyOn(api, 'expand').mockResolvedValue({
      nodes: [NODE_ACCTMGR, NODE_BATCHSET],
      edges: BASE_OVERVIEW.edges,
      truncated: false,
      hasMore: false,
      offset: 0,
      nextOffset: null,
    });
  });

  afterEach(() => {
    cleanup();
  });

  it('switches themes and persists preference to localStorage', async () => {
    render(<App />);
    await waitFor(() => expect(api.overview).toHaveBeenCalled());

    const themeBtn = screen.getByRole('button', { name: /Switch to dark theme/i });
    fireEvent.click(themeBtn);

    expect(document.documentElement.dataset.theme).toBe('dark');
    expect(localStorage.getItem('cognivex-theme')).toBe('dark');
  });

  it('shows search results, no-match feedback, and expands picked node', async () => {
    render(<App />);
    await waitFor(() => expect(api.overview).toHaveBeenCalled());

    const searchInput = screen.getByPlaceholderText(/Search file, function, table/i);
    fireEvent.change(searchInput, { target: { value: 'NOPE_ENTITY' } });
    fireEvent.click(screen.getByRole('button', { name: 'Find' }));

    await waitFor(() => {
      expect(screen.getByText(/No matching entities found/i)).toBeInTheDocument();
    });

    fireEvent.change(searchInput, { target: { value: 'ACCTMGR' } });
    fireEvent.click(screen.getByRole('button', { name: 'Find' }));

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Program\s*ACCTMGR/i })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: /Program\s*ACCTMGR/i }));
    await waitFor(() => {
      expect(api.expand).toHaveBeenCalledWith(NODE_ACCTMGR.id, 50, 0);
      expect(screen.getByRole('heading', { name: 'ACCTMGR' })).toBeInTheDocument();
    });
  });

  it('synchronizes Details inspector when AI resolves an entity and shows provider badge', async () => {
    const aiRes: AIQueryResponse = {
      question: 'What does BATCHSET call and read?',
      status: 'ok',
      intent: 'program_combined',
      approvedTemplate: 'PROGRAM_CAPABILITIES_AND_DEPENDENCIES',
      resolvedEntities: [NODE_BATCHSET],
      answer: 'BATCHSET calls ACCTMGR and reads DAILYTXN.DAT.',
      evidencePaths: [{ programId: 'BATCHSET', calls: ['ACCTMGR'], reads: ['DAILYTXN.DAT'] }],
      citations: [{ entity: 'BATCHSET', nodeType: 'Program', sourceFile: 'BATCHSET.cbl', startLine: 72 }],
      subgraph: BASE_OVERVIEW,
      providerUsed: 'ollama:qwen2.5:1.5b',
    };
    vi.spyOn(api, 'askAI').mockResolvedValue(aiRes);

    render(<App />);
    await waitFor(() => expect(api.overview).toHaveBeenCalled());

    const askInput = screen.getByPlaceholderText(/Ask in plain English/i);
    fireEvent.change(askInput, { target: { value: 'What does BATCHSET call and read?' } });
    fireEvent.click(screen.getByRole('button', { name: /Ask AI/i }));

    await waitFor(() => {
      expect(screen.getByTestId('ai-provider-badge')).toHaveTextContent('Provider: ollama:qwen2.5:1.5b');
      expect(screen.getByText(/AI Interpretation \(grounded in 1 Neo4j rows\)/i)).toBeInTheDocument();
    });

    // Switch to Details tab: inspector must already be synchronized to BATCHSET without clicking again
    fireEvent.click(screen.getByRole('button', { name: /Details/i }));
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'BATCHSET' })).toBeInTheDocument();
    });
  });

  it('displays truncation banner when impactData.truncated is true and handles out-of-order node selection', async () => {
    let resolveSlow!: (d: NodeDetails) => void;
    const slowPromise = new Promise<NodeDetails>((res) => {
      resolveSlow = res;
    });
    vi.spyOn(api, 'nodeDetails').mockImplementation(async (id: string) => {
      if (id === NODE_BATCHSET.id) return slowPromise;
      return DETAILS_ACCTMGR;
    });

    const truncatedImpact: ImpactResponse = {
      target: NODE_ACCTMGR,
      direction: 'both',
      maxDepth: 4,
      cycleDetected: false,
      truncated: true,
      directCount: 1,
      indirectCount: 2,
      upstream: [],
      downstream: [],
      subgraph: { ...BASE_OVERVIEW, truncated: false },
      disclaimer: 'Static dependency notice',
    };
    vi.spyOn(api, 'impact').mockResolvedValue(truncatedImpact);

    render(<App />);
    await waitFor(() => expect(api.overview).toHaveBeenCalled());

    // Select BATCHSET (slow) then pick ACCTMGR (fast) via search
    const searchInput = screen.getByPlaceholderText(/Search file, function, table/i);
    fireEvent.change(searchInput, { target: { value: 'ACCTMGR' } });
    fireEvent.click(screen.getByRole('button', { name: 'Find' }));
    await waitFor(() => screen.getByRole('button', { name: /Program\s*ACCTMGR/i }));
    fireEvent.click(screen.getByRole('button', { name: /Program\s*ACCTMGR/i }));
    await waitFor(() => expect(screen.getByRole('heading', { name: 'ACCTMGR' })).toBeInTheDocument());

    // Resolve slow promise late; UI must remain on ACCTMGR
    resolveSlow(DETAILS_BATCHSET);
    await waitFor(() => expect(screen.getByRole('heading', { name: 'ACCTMGR' })).toBeInTheDocument());

    // Switch to Impact tab and run impact -> truncated banner renders
    fireEvent.click(screen.getByRole('button', { name: 'Impact' }));
    fireEvent.click(screen.getByRole('button', { name: /Run Impact on ACCTMGR/i }));
    await waitFor(() => {
      expect(screen.getByTestId('impact-truncated-banner')).toBeInTheDocument();
    });
  });

  it('clears search, selection, filters, and grouping on Reset and triggers JSON/CSV/SVG exports', async () => {
    const createObjectUrlMock = vi.fn(() => 'blob:cognivex-test');
    const revokeObjectUrlMock = vi.fn();
    Object.defineProperty(URL, 'createObjectURL', { value: createObjectUrlMock, writable: true });
    Object.defineProperty(URL, 'revokeObjectURL', { value: revokeObjectUrlMock, writable: true });
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});

    render(<App />);
    await waitFor(() => expect(api.overview).toHaveBeenCalled());

    const searchInput = screen.getByPlaceholderText(/Search file, function, table/i) as HTMLInputElement;
    fireEvent.change(searchInput, { target: { value: 'ACCTMGR' } });
    fireEvent.click(screen.getByRole('button', { name: 'Find' }));
    await waitFor(() => expect(screen.getByRole('button', { name: /Program\s*ACCTMGR/i })).toBeInTheDocument());

    // Toggle a filter chip & trigger Reset
    const programChip = screen.getByRole('button', { name: /^Program \(4\)$/i });
    fireEvent.click(programChip);
    expect(programChip).not.toHaveClass('on');
    fireEvent.click(screen.getByRole('button', { name: /Reset/i }));
    expect(searchInput.value).toBe('');
    expect(screen.getByRole('button', { name: /^Program \(4\)$/i })).toHaveClass('on');

    // Downloads JSON, CSV, SVG cleanly via the Download as menu
    fireEvent.click(screen.getByRole('button', { name: /Download as/i }));
    fireEvent.click(screen.getByRole('menuitem', { name: /Graph Data \(JSON\)/i }));
    fireEvent.click(screen.getByRole('button', { name: /Download as/i }));
    fireEvent.click(screen.getByRole('menuitem', { name: /Table \(CSV\)/i }));
    fireEvent.click(screen.getByRole('button', { name: /Download as/i }));
    fireEvent.click(screen.getByRole('menuitem', { name: /Vector \(SVG\)/i }));
    expect(createObjectUrlMock).toHaveBeenCalledTimes(3);
    expect(clickSpy).toHaveBeenCalledTimes(3);
  });

  it('keeps critical controls visible and dismisses modals with Escape at mobile viewport width', async () => {
    Object.defineProperty(window, 'innerWidth', { value: 390, writable: true });
    Object.defineProperty(window, 'innerHeight', { value: 844, writable: true });
    window.dispatchEvent(new Event('resize'));

    render(<App />);
    await waitFor(() => expect(api.overview).toHaveBeenCalled());

    const ingestBtn = screen.getByRole('button', { name: /Ingest Project/i });
    expect(ingestBtn).toBeVisible();
    expect(screen.getByRole('button', { name: /Neo4j Live/i })).toBeVisible();

    fireEvent.click(ingestBtn);
    await waitFor(() => expect(screen.getByRole('dialog')).toBeInTheDocument());

    fireEvent.keyDown(window, { key: 'Escape' });
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });

  it('loads cross-page server clusters for Group by System and supports paginated Expand More', async () => {
    vi.spyOn(api, 'expand').mockImplementation(async (_id, _limit, offset = 0) => ({
      nodes: [NODE_ACCTMGR, NODE_BATCHSET],
      edges: BASE_OVERVIEW.edges,
      truncated: offset === 0,
      hasMore: offset === 0,
      offset,
      nextOffset: offset === 0 ? 50 : null,
    }));

    render(<App />);
    await waitFor(() => expect(api.overview).toHaveBeenCalled());

    const groupSelect = screen.getByLabelText('Group nodes');
    fireEvent.change(groupSelect, { target: { value: 'system' } });

    await waitFor(() => {
      expect(screen.getByTestId('server-clusters-bar')).toBeInTheDocument();
      expect(screen.getByRole('button', { name: 'BANKING_CORE (12)' })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: 'BANKING_CORE (12)' }));
    await waitFor(() => {
      expect(api.overview).toHaveBeenCalledWith('system', 140, undefined, 0, 'BANKING_CORE');
    });

    const searchInput = screen.getByPlaceholderText(/Search file, function, table/i);
    fireEvent.change(searchInput, { target: { value: 'ACCTMGR' } });
    fireEvent.click(screen.getByRole('button', { name: 'Find' }));
    await waitFor(() => screen.getByRole('button', { name: /Program\s*ACCTMGR/i }));
    fireEvent.click(screen.getByRole('button', { name: /Program\s*ACCTMGR/i }));

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Expand More \(\+50\)/i })).toBeInTheDocument();
      expect(screen.getByTestId('collapse-expanded-btn')).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole('button', { name: /Expand More \(\+50\)/i }));
    await waitFor(() => {
      expect(api.expand).toHaveBeenCalledWith(NODE_ACCTMGR.id, 50, 50);
    });

    fireEvent.click(screen.getByTestId('collapse-expanded-btn'));
    await waitFor(() => {
      expect(screen.queryByTestId('collapse-expanded-btn')).not.toBeInTheDocument();
    });
  });

  it('supports unrestricted continuous zoom buttons and edge selection bar', async () => {
    Object.keys(cyHandlers).forEach((k) => delete cyHandlers[k]);
    mockZoomLevel = 1;

    render(<App />);
    await waitFor(() => expect(api.overview).toHaveBeenCalled());

    const zoomInBtn = screen.getByTitle('Zoom in');
    const zoomOutBtn = screen.getByTitle('Zoom out');
    // Repeated ZoomIn past old 2.8x cap
    for (let i = 0; i < 6; i++) fireEvent.click(zoomInBtn);
    expect(mockZoomLevel).toBeGreaterThan(3.0);
    expect(screen.getByTestId('zoom-percent')).toHaveTextContent(/Zoom: [3-9]\d{2}%/);

    // Repeated ZoomOut past old 0.15x cap
    for (let i = 0; i < 18; i++) fireEvent.click(zoomOutBtn);
    expect(mockZoomLevel).toBeLessThan(0.15);

    // Simulate clicking edge e1
    const edgeHandlers = cyHandlers['tap:edge'] ?? [];
    expect(edgeHandlers.length).toBeGreaterThan(0);
    edgeHandlers.forEach((fn) => fn({ target: { id: () => 'e1' } }));

    await waitFor(() => {
      expect(screen.getByTestId('selected-edge-bar')).toBeInTheDocument();
      expect(screen.getByTestId('selected-edge-bar')).toHaveTextContent('CALLS');
    });
  });

  it('collapses expanded subtree back to previous graph even after inspecting a newly expanded neighbor', async () => {
    const NODE_TIER: GraphNode = {
      id: 'var:ACCTMGR:TIER-LOW',
      label: 'TIER-LOW',
      nodeType: 'Variable',
      properties: { programId: 'ACCTMGR', systemName: 'LOAN-ORIGINATION' },
    };
    const DETAILS_TIER: NodeDetails = {
      node: NODE_TIER,
      outgoing: [],
      incoming: [{ relType: 'DEFINES', relProps: {}, node: NODE_ACCTMGR }],
      sourceSnippet: { file: 'LOANCOPY.cpy', lines: [{ line: 10, text: '88 TIER-LOW VALUE \'A1\'.' }] },
    };

    vi.spyOn(api, 'nodeDetails').mockImplementation(async (id: string) => {
      if (id === NODE_ACCTMGR.id) {
        return {
          ...DETAILS_ACCTMGR,
          outgoing: [{ relType: 'DEFINES', relProps: {}, node: NODE_TIER }],
        };
      }
      if (id === NODE_TIER.id) return DETAILS_TIER;
      return DETAILS_BATCHSET;
    });
    vi.spyOn(api, 'expand').mockResolvedValue({
      nodes: [NODE_ACCTMGR, NODE_TIER],
      edges: [
        { id: 'e-tier', source: NODE_ACCTMGR.id, target: NODE_TIER.id, type: 'DEFINES', properties: {} },
      ],
      hasMore: false,
      nextOffset: null,
      truncated: false,
    });

    render(<App />);
    await waitFor(() => expect(api.overview).toHaveBeenCalled());

    const searchInput = screen.getByPlaceholderText(/Search file, function, table/i);
    fireEvent.change(searchInput, { target: { value: 'ACCTMGR' } });
    fireEvent.click(screen.getByRole('button', { name: 'Find' }));
    await waitFor(() => screen.getByRole('button', { name: /Program\s*ACCTMGR/i }));
    fireEvent.click(screen.getByRole('button', { name: /Program\s*ACCTMGR/i }));

    await waitFor(() => {
      expect(screen.getByTestId('collapse-expanded-btn')).toBeInTheDocument();
      expect(
        screen.getByText((_, el) => el?.tagName === 'SPAN' && /^Showing 3 nodes/i.test(el.textContent ?? '')),
      ).toBeInTheDocument();
    });

    // Click neighbor TIER-LOW in inspector
    await waitFor(() => expect(screen.getByRole('button', { name: /TIER-LOW/i })).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: /TIER-LOW/i }));

    await waitFor(() => expect(screen.getByRole('heading', { name: 'TIER-LOW' })).toBeInTheDocument());
    expect(screen.getByTestId('collapse-expanded-btn')).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('collapse-expanded-btn'));
    await waitFor(() => {
      expect(screen.queryByTestId('collapse-expanded-btn')).not.toBeInTheDocument();
      expect(
        screen.getByText((_, el) => el?.tagName === 'SPAN' && /^Showing 2 nodes/i.test(el.textContent ?? '')),
      ).toBeInTheDocument();
      expect(screen.queryByRole('heading', { name: 'TIER-LOW' })).not.toBeInTheDocument();
    });
  });

  it('requires authentication when signed out and enforces role-based UI controls', async () => {
    localStorage.removeItem(AUTH_TOKEN_STORAGE_KEY);
    const loginSpy = vi.spyOn(api, 'login').mockResolvedValue({
      accessToken: 'viewer-token',
      tokenType: 'bearer',
      expiresIn: 3600,
      user: {
        username: 'explorer',
        displayName: 'Explorer (Viewer)',
        role: 'viewer',
        allowedProjects: ['*'],
        permissions: ['graph:read', 'ai:query', 'impact:read'],
      },
    });

    render(<App />);
    const loginBtns = await screen.findAllByRole('button', { name: /^Login$/i });
    fireEvent.click(loginBtns[0]);
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Sign In to CogniVex' })).toBeInTheDocument());
    expect(api.overview).not.toHaveBeenCalled();

    const dialog = screen.getByRole('dialog');
    fireEvent.change(within(dialog).getByPlaceholderText('Enter username'), { target: { value: 'explorer' } });
    fireEvent.change(within(dialog).getByPlaceholderText('Enter password'), { target: { value: 'viewer-pass' } });
    fireEvent.click(within(dialog).getByRole('button', { name: /^Sign In$/i }));

    await waitFor(() => expect(loginSpy).toHaveBeenCalledWith('explorer', 'viewer-pass'));
    await waitFor(() => expect(api.overview).toHaveBeenCalled());

    expect(screen.queryByRole('button', { name: /Ingest Project/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^Admin$/i })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /explorer · viewer/i })).toBeInTheDocument();
  });

  it('exposes Ingest Project to operator while hiding Admin console', async () => {
    vi.spyOn(api, 'me').mockResolvedValue({
      user: {
        username: 'ingestor',
        displayName: 'Pipeline Operator',
        role: 'operator',
        allowedProjects: ['*'],
        permissions: ['graph:read', 'ai:query', 'impact:read', 'ingest:write', 'project:delete'],
      },
    });

    render(<App />);
    await waitFor(() => expect(api.overview).toHaveBeenCalled());

    expect(screen.getByRole('button', { name: /Ingest Project/i })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^Admin$/i })).not.toBeInTheDocument();
  });

  it('adapts abstraction labels & dynamic AI prompts for polyglot datasets and handles unsupported voice input', async () => {
    vi.spyOn(api, 'stats').mockResolvedValue({
      totalNodes: 42,
      totalEdges: 55,
      isEmpty: false,
      nodesByType: { Module: 5, Class: 3, Function: 12, Table: 2, Column: 8 },
      edgesByType: { IMPORTS: 6, DEFINES: 14 },
    });

    render(<App />);
    await waitFor(() => expect(api.overview).toHaveBeenCalled());

    expect(screen.getByText('Modules & Tables')).toBeInTheDocument();
    expect(screen.getByText('Classes & Symbols')).toBeInTheDocument();
    expect(screen.getByText('Variables & Columns')).toBeInTheDocument();
    expect(screen.queryByText('Enterprise')).not.toBeInTheDocument();
    expect(screen.queryByText('1. Enterprise')).not.toBeInTheDocument();
    expect(screen.queryByText('2. System')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Start voice input/i }));
    await waitFor(() => {
      expect(screen.getByText(/Voice input is not supported in this browser/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: /AI Insights/i }));
    expect(screen.getByRole('button', { name: /Which tables or views exist/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Which modules or endpoints exist/i })).toBeInTheDocument();

    // Verify Minimap & layout options (fCoSE, COSE, Breadth-First BFS) render & toggle cleanly
    expect(screen.getByTestId('graph-minimap')).toBeInTheDocument();
    expect(screen.getByRole('option', { name: /Smart Force \(fCoSE\)/i })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: /Breadth-First \(BFS\)/i })).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Graph layout'), { target: { value: 'breadthfirst' } });
    expect((screen.getByLabelText('Graph layout') as HTMLSelectElement).value).toBe('breadthfirst');
    fireEvent.click(screen.getByRole('button', { name: /Toggle graph minimap/i }));
    expect(screen.queryByTestId('graph-minimap')).not.toBeInTheDocument();
  });

  it('supports Explore Workspace (Operator Demo) sign-in when backend advertises demoViewerEnabled', async () => {
    localStorage.removeItem(AUTH_TOKEN_STORAGE_KEY);
    vi.spyOn(api, 'health').mockResolvedValue({
      status: 'ok',
      service: 'cognivex',
      ai_provider: 'ollama',
      demoViewerEnabled: true,
      neo4j: { connected: true, database: 'neo4j', uri_scheme: 'bolt' },
    });
    const demoSpy = vi.spyOn(api, 'demoLogin').mockResolvedValue({
      accessToken: 'demo-operator-jwt',
      tokenType: 'bearer',
      expiresIn: 3600,
      user: {
        username: 'ingestor',
        displayName: 'Pipeline Operator',
        role: 'operator',
        allowedProjects: ['*'],
        permissions: ['graph:read', 'ai:query', 'impact:read', 'ingest:write', 'project:delete'],
      },
    });

    render(<App />);
    const loginBtns = await screen.findAllByRole('button', { name: /^Login$/i });
    fireEvent.click(loginBtns[0]);
    const demoBtn = await screen.findByRole('button', { name: /Explore Workspace \(Operator Demo\)/i });
    fireEvent.click(demoBtn);

    await waitFor(() => expect(demoSpy).toHaveBeenCalled());
    await waitFor(() => expect(api.overview).toHaveBeenCalled());
    expect(screen.getByRole('button', { name: /Ingest Project/i })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^Admin$/i })).not.toBeInTheDocument();
  });

  it('supports dedicated Login & Create Account page with 3 role options, CAPTCHA, terms, password match errors, and verification', async () => {
    localStorage.removeItem(AUTH_TOKEN_STORAGE_KEY);
    vi.spyOn(api, 'getCaptcha').mockResolvedValue({
      captchaId: 'cap-123456',
      svg: '<svg xmlns="http://www.w3.org/2000/svg" width="210" height="64"></svg>',
      expiresIn: 300,
    });
    vi.spyOn(api, 'registrationConfig').mockResolvedValue({
      smtpConfigured: false,
      smsConfigured: false,
      adminInviteConfigured: false,
      roles: ['viewer', 'operator', 'admin'],
    });
    const sendSpy = vi.spyOn(api, 'sendVerification').mockResolvedValue({
      verificationId: 'ver-123456',
      expiresIn: 600,
      email: 'nanditha@gmail.com',
      phone: '+919876543210',
      emailDelivery: { status: 'not_configured', detail: 'SMTP_USER not configured' },
      smsDelivery: { status: 'not_configured', detail: 'TWILIO not configured' },
      localSandboxCode: '482910',
    });
    const regSpy = vi.spyOn(api, 'registerAccount').mockResolvedValue({
      accessToken: 'new-user-jwt',
      tokenType: 'bearer',
      expiresIn: 3600,
      user: {
        username: 'nanditha custom',
        displayName: 'Nanditha Custom',
        role: 'operator',
        allowedProjects: ['*'],
        permissions: ['graph:read', 'ai:query', 'impact:read', 'ingest:write', 'project:delete'],
        email: 'nanditha@gmail.com',
        phone: '+919876543210',
      },
      welcomeEmail: { status: 'sent', detail: 'Email sent to nanditha@gmail.com via smtp.gmail.com.' },
    });

    render(<App />);
    const createBtn = await screen.findByRole('button', { name: /Create account/i });
    fireEvent.click(createBtn);

    await waitFor(() => expect(screen.getByRole('heading', { name: 'Create CogniVex Account' })).toBeInTheDocument());
    expect(screen.getByRole('radio', { name: /Viewer/i })).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: /Operator/i })).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: /Administrator/i })).toBeInTheDocument();

    fireEvent.click(screen.getByRole('radio', { name: /Operator/i }));
    fireEvent.change(screen.getByPlaceholderText(/nanditha\.dev/i), { target: { value: 'Nanditha Custom' } });
    fireEvent.change(screen.getByPlaceholderText('name@gmail.com'), { target: { value: 'nanditha@gmail.com' } });
    fireEvent.change(screen.getByPlaceholderText('+91 98765 43210'), { target: { value: '+919876543210' } });
    fireEvent.change(screen.getByPlaceholderText('At least 8 characters'), { target: { value: 'SecretPass1' } });
    fireEvent.change(screen.getByPlaceholderText('Re-enter password'), { target: { value: 'Mismatch1' } });
    fireEvent.change(screen.getByPlaceholderText('Enter the 6 characters shown above'), { target: { value: 'ABC234' } });

    // Submit with mismatched passwords & unchecked Terms
    fireEvent.click(screen.getByRole('button', { name: /Send Verification Code/i }));
    expect(await screen.findByText('Passwords do not match.')).toBeInTheDocument();
    expect(screen.getByText(/must agree to the Terms & Conditions/i)).toBeInTheDocument();

    // Fix password confirmation + accept Terms
    fireEvent.change(screen.getByPlaceholderText('Re-enter password'), { target: { value: 'SecretPass1' } });
    fireEvent.click(screen.getByRole('checkbox'));
    fireEvent.click(screen.getByRole('button', { name: /Send Verification Code/i }));

    await waitFor(() => expect(sendSpy).toHaveBeenCalled());
    expect(await screen.findByRole('heading', { name: /Verify Gmail & Phone/i })).toBeInTheDocument();
    expect(screen.getByText('482910')).toBeInTheDocument();

    fireEvent.change(screen.getByPlaceholderText('Enter 6-digit code'), { target: { value: '482910' } });
    fireEvent.click(screen.getByRole('button', { name: /Create Account & Send Welcome Email/i }));

    await waitFor(() => expect(regSpy).toHaveBeenCalled());
    await waitFor(() => expect(api.overview).toHaveBeenCalled());
    expect(screen.getByText(/Email sent to nanditha@gmail\.com/i)).toBeInTheDocument();
  });

  it('allows creating an account with only email or only phone number and blocks submitting neither', async () => {
    localStorage.removeItem(AUTH_TOKEN_STORAGE_KEY);
    vi.spyOn(api, 'getCaptcha').mockResolvedValue({
      captchaId: 'cap-phone-only',
      svg: '<svg xmlns="http://www.w3.org/2000/svg" width="210" height="64"></svg>',
      expiresIn: 300,
    });
    const sendSpy = vi.spyOn(api, 'sendVerification').mockResolvedValue({
      verificationId: 'ver-phone-only',
      expiresIn: 600,
      email: '',
      phone: '+919000011223',
      emailDelivery: { status: 'skipped', detail: 'No email address provided.' },
      smsDelivery: { status: 'not_configured', detail: 'TWILIO not configured' },
      localSandboxCode: '654321',
    });

    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: /Create account/i }));
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Create CogniVex Account' })).toBeInTheDocument());

    fireEvent.change(screen.getByPlaceholderText(/nanditha\.dev/i), { target: { value: 'PhoneOnlyDev' } });
    fireEvent.change(screen.getByPlaceholderText('At least 8 characters'), { target: { value: 'PhonePass1' } });
    fireEvent.change(screen.getByPlaceholderText('Re-enter password'), { target: { value: 'PhonePass1' } });
    fireEvent.change(screen.getByPlaceholderText('Enter the 6 characters shown above'), { target: { value: 'XYZ123' } });
    fireEvent.click(screen.getByRole('checkbox'));

    // Neither email nor phone -> explicit error
    fireEvent.click(screen.getByRole('button', { name: /Send Verification Code/i }));
    expect(await screen.findAllByText(/at least one is required/i)).not.toHaveLength(0);

    // Fill ONLY phone number -> proceeds without email
    fireEvent.change(screen.getByPlaceholderText('+91 98765 43210'), { target: { value: '+919000011223' } });
    fireEvent.click(screen.getByRole('button', { name: /Send Verification Code/i }));

    await waitFor(() => expect(sendSpy).toHaveBeenCalled());
    expect(await screen.findByText('654321')).toBeInTheDocument();
  });

  it('displays SQL Column metadata, data type, nullability, owning table, and exact source line in Details', async () => {
    const colNode: GraphNode = {
      id: 'col:BANKING_CORE.LOAN_LEDGER:PRINCIPAL',
      label: 'PRINCIPAL',
      nodeType: 'Column',
      properties: {
        name: 'PRINCIPAL',
        dataType: 'DECIMAL(11,2)',
        nullable: false,
        isPrimaryKey: false,
        tableName: 'LOAN_LEDGER',
        schemaName: 'BANKING_CORE',
        qualifiedTable: 'BANKING_CORE.LOAN_LEDGER',
        sourceFile: 'BANKING_SCHEMA.sql',
        startLine: 23,
        endLine: 23,
        snippet: '    PRINCIPAL DECIMAL(11, 2) NOT NULL,',
      },
    };
    vi.spyOn(api, 'search').mockResolvedValue({
      query: 'PRINCIPAL',
      results: [colNode],
    });
    vi.spyOn(api, 'expand').mockResolvedValue({
      nodes: [colNode],
      edges: [],
      truncated: false,
      hasMore: false,
      offset: 0,
      nextOffset: null,
    });
    vi.spyOn(api, 'nodeDetails').mockResolvedValue({
      node: colNode,
      outgoing: [],
      incoming: [],
      sourceSnippet: {
        file: 'BANKING_SCHEMA.sql',
        lines: [{ line: 23, text: '    PRINCIPAL DECIMAL(11, 2) NOT NULL,' }],
      },
    });

    render(<App />);
    await waitFor(() => expect(api.overview).toHaveBeenCalled());

    const searchInput = screen.getByPlaceholderText(/Search file, function, table/i);
    fireEvent.change(searchInput, { target: { value: 'PRINCIPAL' } });
    fireEvent.click(screen.getByRole('button', { name: 'Find' }));

    const resultBtn = await screen.findByRole('button', { name: /Column\s*PRINCIPAL/i });
    fireEvent.click(resultBtn);

    const metaCard = await screen.findByTestId('column-metadata-card');
    expect(metaCard).toHaveTextContent('DECIMAL(11,2)');
    expect(metaCard).toHaveTextContent('NOT NULL');
    expect(metaCard).toHaveTextContent('BANKING_CORE.LOAN_LEDGER');
    expect(screen.getByText('BANKING_SCHEMA.sql')).toBeInTheDocument();
    expect(screen.getByText('Lines').nextElementSibling).toHaveTextContent('23');
    expect(screen.getByText(/PRINCIPAL DECIMAL\(11, 2\) NOT NULL/)).toBeInTheDocument();
  });

  it('enforces OTP resend cooldown UI countdown and triggers resendVerification when ready', async () => {
    localStorage.removeItem(AUTH_TOKEN_STORAGE_KEY);
    window.location.hash = '#/register';
    vi.spyOn(api, 'getCaptcha').mockResolvedValue({
      captchaId: 'cap-resend-1',
      svg: '<svg xmlns="http://www.w3.org/2000/svg" width="210" height="64"></svg>',
      expiresIn: 300,
    });
    vi.spyOn(api, 'registrationConfig').mockResolvedValue({
      emailConfigured: true,
      brevoConfigured: true,
      smtpConfigured: false,
      smsConfigured: false,
      adminInviteConfigured: false,
      otpTtlSec: 300,
      otpMaxAttempts: 5,
      resendCooldownSec: 60,
      roles: ['viewer', 'operator', 'admin'],
    });
    vi.spyOn(api, 'sendVerification').mockResolvedValue({
      verificationId: 'ver-initial-1',
      expiresIn: 300,
      resendCooldownSec: 1,
      maxAttempts: 5,
      email: 'brevo.user@gmail.com',
      phone: '',
      emailDelivery: { status: 'sent', detail: 'Email sent to brevo.user@gmail.com via Brevo.' },
      smsDelivery: { status: 'skipped', detail: 'No phone number provided.' },
      localSandboxCode: null,
    });
    const resendSpy = vi.spyOn(api, 'resendVerification').mockResolvedValue({
      verificationId: 'ver-resent-2',
      expiresIn: 300,
      resendCooldownSec: 60,
      maxAttempts: 5,
      email: 'brevo.user@gmail.com',
      phone: '',
      emailDelivery: { status: 'sent', detail: 'Email sent to brevo.user@gmail.com via Brevo.' },
      smsDelivery: { status: 'skipped', detail: 'No phone number provided.' },
      localSandboxCode: null,
    });

    render(<App />);
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Create CogniVex Account' })).toBeInTheDocument());

    fireEvent.change(screen.getByPlaceholderText(/nanditha\.dev/i), { target: { value: 'BrevoTester' } });
    fireEvent.change(screen.getByPlaceholderText('name@gmail.com'), { target: { value: 'brevo.user@gmail.com' } });
    fireEvent.change(screen.getByPlaceholderText('At least 8 characters'), { target: { value: 'BrevoPass1' } });
    fireEvent.change(screen.getByPlaceholderText('Re-enter password'), { target: { value: 'BrevoPass1' } });
    fireEvent.change(screen.getByPlaceholderText('Enter the 6 characters shown above'), { target: { value: 'ABC234' } });
    fireEvent.click(screen.getByRole('checkbox'));
    fireEvent.click(screen.getByRole('button', { name: /Send Verification Code/i }));

    const coolingBtn = await screen.findByRole('button', { name: /Resend OTP \(1s\)/i });
    expect(coolingBtn).toBeDisabled();
    expect(screen.getByText(/valid 5 min/i)).toBeInTheDocument();
    expect(screen.getByText(/via Brevo\./i)).toBeInTheDocument();

    const readyBtn = await screen.findByRole('button', { name: /^Resend OTP$/i }, { timeout: 2500 });
    expect(readyBtn).toBeEnabled();
    fireEvent.click(readyBtn);

    await waitFor(() =>
      expect(resendSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          verification_id: 'ver-initial-1',
          username: 'BrevoTester',
          email: 'brevo.user@gmail.com',
        }),
      ),
    );
  });

  it('shows clean empty graph prompt without Bundled Samples controls when Neo4j has zero nodes', async () => {
    vi.spyOn(api, 'stats').mockResolvedValue({
      totalNodes: 0,
      totalEdges: 0,
      isEmpty: true,
      nodesByType: {},
      edgesByType: {},
    });
    vi.spyOn(api, 'overview').mockResolvedValue({
      nodes: [],
      edges: [],
      truncated: false,
      hasMore: false,
      offset: 0,
      limit: 140,
    });

    render(<App />);
    expect(await screen.findByRole('heading', { name: 'Knowledge Graph Is Empty' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Ingest Bundled/i })).not.toBeInTheDocument();
    expect(screen.queryByText('1. Enterprise')).not.toBeInTheDocument();
    expect(screen.queryByText('2. System')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /BusinessRule/i })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /AI Insights/i }));
    expect(screen.queryByRole('button', { name: /AUDITLOG/i })).not.toBeInTheDocument();

    const ingestButtons = screen.getAllByRole('button', { name: 'Ingest Project' });
    fireEvent.click(ingestButtons[ingestButtons.length - 1]);

    expect(await screen.findByRole('tab', { name: /GitHub URL/i })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: /Local Folder/i })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: /Files \/ SQL/i })).toBeInTheDocument();
    expect(screen.queryByRole('tab', { name: /Bundled Samples/i })).not.toBeInTheDocument();

    // Advanced options (Project name override, PAT, etc.) stay collapsed until expanded
    const advDetails = screen.getByText('Advanced options').closest('details') as HTMLDetailsElement;
    expect(advDetails.open).toBe(false);

    // Local Folder filters out node_modules and non-source assets before uploading
    const ingestFilesSpy = vi.spyOn(api, 'ingestFiles').mockResolvedValue({
      origin: 'folder',
      processed: 1,
      succeeded: 1,
      failed: 0,
      results: [{ file: 'my-app/src/index.ts', status: 'ok' }],
    });
    fireEvent.click(screen.getByRole('tab', { name: /Local Folder/i }));
    const srcFile = new File(['export const x = 1;'], 'index.ts', { type: 'text/plain' });
    Object.defineProperty(srcFile, 'webkitRelativePath', { value: 'my-app/src/index.ts' });
    const nmFile = new File(['module.exports = {};'], 'dep.js', { type: 'text/plain' });
    Object.defineProperty(nmFile, 'webkitRelativePath', { value: 'my-app/node_modules/pkg/dep.js' });
    const folderInput = document.querySelector('input[webkitdirectory]') as HTMLInputElement;
    fireEvent.change(folderInput, { target: { files: [srcFile, nmFile] } });

    expect(screen.getByText(/1 source file\(s\) ready • 1 non-source skipped/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Analyze Folder/i }));
    await waitFor(() => expect(ingestFilesSpy).toHaveBeenCalledWith([srcFile], undefined, undefined, 'folder'));
  });

  it('supports drag-and-drop directory upload on Local Folder and paste/drop on ZIP Archive', async () => {
    const ingestFilesSpy = vi.spyOn(api, 'ingestFiles').mockResolvedValue({
      origin: 'folder',
      processed: 1,
      succeeded: 1,
      failed: 0,
      results: [{ file: 'my-local-repo/main.py', status: 'ok' }],
    });
    const submitZipSpy = vi.spyOn(api, 'submitZipJob').mockResolvedValue({
      jobId: 'job-zip-1',
      origin: 'zip',
      projectName: 'ARCHIVE_PROJ',
      createdBy: 'admin',
      status: 'completed',
      stage: 'done',
      discoveredFiles: 1,
      processedFiles: 1,
      succeededFiles: 1,
      failedFiles: 0,
      skippedFiles: 0,
      percent: 100,
      cancelRequested: false,
      result: { origin: 'zip', processed: 1, succeeded: 1, failed: 0, results: [{ file: 'app.py', status: 'ok' }] },
    });

    render(<App />);
    await waitFor(() => expect(api.overview).toHaveBeenCalled());
    fireEvent.click(screen.getByRole('button', { name: /Ingest Project/i }));

    // Drag-and-drop directory entry onto Local Folder dropzone
    fireEvent.click(screen.getByRole('tab', { name: /Local Folder/i }));
    const pyFile = new File(['def hello(): return 1'], 'main.py', { type: 'text/plain' });
    const mockDirEntry = {
      isFile: false,
      isDirectory: true,
      name: 'my-local-repo',
      createReader: () => {
        let called = false;
        return {
          readEntries: (cb: (entries: unknown[]) => void) => {
            if (called) {
              cb([]);
              return;
            }
            called = true;
            cb([
              {
                isFile: true,
                isDirectory: false,
                name: 'main.py',
                file: (ok: (f: File) => void) => ok(pyFile),
              },
              {
                isFile: false,
                isDirectory: true,
                name: 'node_modules',
                createReader: () => ({ readEntries: (cb2: (e: unknown[]) => void) => cb2([]) }),
              },
            ]);
          },
        };
      },
    };

    const folderZone = screen.getByTestId('folder-dropzone');
    fireEvent.drop(folderZone, {
      dataTransfer: {
        items: [{ webkitGetAsEntry: () => mockDirEntry }],
        files: [pyFile],
      },
    });

    await waitFor(() => expect(screen.getByText(/1 source file\(s\) ready/i)).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: /Upload & Analyze Folder/i }));
    await waitFor(() =>
      expect(ingestFilesSpy).toHaveBeenCalledWith(
        [{ file: pyFile, relativePath: 'my-local-repo/main.py' }],
        undefined,
        undefined,
        'folder',
      ),
    );

    // Transitions cleanly into the animated 4-phase Graph Generation view
    expect(await screen.findByTestId('ingest-pipeline-view')).toBeInTheDocument();
    expect(screen.getByText('Build Graph')).toBeInTheDocument();
    expect(await screen.findByRole('button', { name: /Explore Graph/i })).toBeInTheDocument();

    // Return via Import Another -> switch to ZIP Archive and paste a .zip file via Ctrl+V
    fireEvent.click(screen.getByRole('button', { name: /Import Another/i }));
    fireEvent.click(screen.getByRole('tab', { name: /ZIP Archive/i }));
    const zipArchive = new File(['PK\x03\x04test'], 'repo-bundle.zip', { type: 'application/zip' });
    const dialog = screen.getByRole('dialog');
    fireEvent.paste(dialog, {
      clipboardData: {
        items: [],
        files: [zipArchive],
        getData: () => '',
      },
    });

    await waitFor(() => expect(screen.getByText('repo-bundle.zip')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: /Upload & Extract ZIP/i }));
    await waitFor(() => expect(submitZipSpy).toHaveBeenCalledWith(zipArchive, undefined, undefined));
    expect(await screen.findByTestId('ingest-pipeline-view')).toBeInTheDocument();
    expect(await screen.findByRole('button', { name: /Explore Graph/i })).toBeInTheDocument();
  });

  it('groups polyglot modules and functions cleanly into tinted compound containers for Group by Unit / Module', async () => {
    lastAddedElements = [];
    const modA: GraphNode = {
      id: 'mod:APP:app/api/articles.py',
      label: 'articles.py',
      nodeType: 'Module',
      properties: { projectName: 'APP', systemName: 'APP', sourceFile: 'app/api/articles.py' },
    };
    const modB: GraphNode = {
      id: 'mod:APP:app/api/users.py',
      label: 'users.py',
      nodeType: 'Module',
      properties: { projectName: 'APP', systemName: 'APP', sourceFile: 'app/api/users.py' },
    };
    const fnA: GraphNode = {
      id: 'fn:APP:create_article',
      label: 'create_article',
      nodeType: 'Function',
      properties: { projectName: 'APP', systemName: 'APP', moduleName: 'APP.app.api.articles' },
    };
    const fnB: GraphNode = {
      id: 'fn:APP:list_articles',
      label: 'list_articles',
      nodeType: 'Function',
      properties: { projectName: 'APP', systemName: 'APP', moduleName: 'APP.app.api.articles' },
    };

    vi.spyOn(api, 'overview').mockResolvedValue({
      nodes: [modA, modB, fnA, fnB],
      edges: [],
      truncated: false,
      hasMore: false,
      offset: 0,
      limit: 140,
    });
    vi.spyOn(api, 'groups').mockResolvedValue({
      groupBy: 'program',
      offset: 0,
      limit: 80,
      hasMore: false,
      nextOffset: null,
      groups: [
        {
          id: 'cluster:program:APP.APP.API.ARTICLES',
          key: 'APP.APP.API.ARTICLES',
          label: 'APP.APP.API.ARTICLES (2)',
          groupBy: 'program',
          nodeCount: 2,
          programCount: 1,
          unitCount: 2,
          systemName: 'APP',
          sampleTypes: ['Function'],
        },
      ],
      clusterSubgraph: { nodes: [], edges: [], truncated: false },
    });

    render(<App />);
    await waitFor(() => expect(api.overview).toHaveBeenCalled());

    const groupSelect = screen.getByLabelText('Group nodes');
    fireEvent.change(groupSelect, { target: { value: 'program' } });

    await waitFor(() => {
      const parentNodes = lastAddedElements.filter((el) => String(el.data?.id ?? '').startsWith('group:prog:'));
      expect(parentNodes.length).toBeGreaterThanOrEqual(2);
      const fnNode = lastAddedElements.find((el) => el.data?.id === fnA.id);
      const modNode = lastAddedElements.find((el) => el.data?.id === modA.id);
      expect(fnNode?.data?.parent).toBe('group:prog:APP.APP.API.ARTICLES');
      expect(modNode?.data?.parent).toBe('group:prog:DIR:APP/API');
      expect(screen.getByTestId('server-clusters-bar')).toHaveTextContent('APP.API.ARTICLES (2)');
    });
  });

  it('keeps Programs and Tables in their own unit squares without creating catch-all DEFAULT mega-rectangles', async () => {
    lastAddedElements = [];
    const pgmAcct: GraphNode = {
      id: 'prog:DEFAULT:ACCTMGR',
      label: 'ACCTMGR',
      nodeType: 'Program',
      properties: { projectName: 'DEFAULT', programId: 'ACCTMGR', sourceFile: 'ACCTMGR.cbl' },
    };
    const varAcct: GraphNode = {
      id: 'var:DEFAULT:ACCT-ACTIVE',
      label: 'ACCT-ACTIVE',
      nodeType: 'Variable',
      properties: { projectName: 'DEFAULT', programId: 'ACCTMGR', sourceFile: 'CUSTCOPY.cpy' },
    };
    const pgmRate: GraphNode = {
      id: 'prog:DEFAULT:RATECALC',
      label: 'RATECALC',
      nodeType: 'Program',
      properties: { projectName: 'DEFAULT', programId: 'RATECALC', sourceFile: 'RATECALC.cbl' },
    };
    const varRate: GraphNode = {
      id: 'var:DEFAULT:EFF-RATE',
      label: 'EFF-RATE',
      nodeType: 'Variable',
      properties: { projectName: 'DEFAULT', programId: 'RATECALC', sourceFile: 'RATECALC.cbl' },
    };
    const tblLoan: GraphNode = {
      id: 'table:BANKING_CORE.LOAN_LEDGER',
      label: 'LOAN_LEDGER',
      nodeType: 'Table',
      properties: { projectName: 'BANKING_CORE', schemaName: 'BANKING_CORE', sourceFile: 'BANKING_SCHEMA.sql' },
    };
    const colPrincipal: GraphNode = {
      id: 'col:BANKING_CORE.LOAN_LEDGER:PRINCIPAL',
      label: 'PRINCIPAL',
      nodeType: 'Column',
      properties: {
        tableName: 'LOAN_LEDGER',
        qualifiedTable: 'BANKING_CORE.LOAN_LEDGER',
        schemaName: 'BANKING_CORE',
        sourceFile: 'BANKING_SCHEMA.sql',
      },
    };

    vi.spyOn(api, 'overview').mockResolvedValue({
      nodes: [pgmAcct, varAcct, pgmRate, varRate, tblLoan, colPrincipal],
      edges: [],
      truncated: false,
      hasMore: false,
      offset: 0,
      limit: 140,
    });
    vi.spyOn(api, 'groups').mockResolvedValue({
      groupBy: 'program',
      offset: 0,
      limit: 80,
      hasMore: false,
      nextOffset: null,
      groups: [],
      clusterSubgraph: { nodes: [], edges: [], truncated: false },
    });

    render(<App />);
    await waitFor(() => expect(api.overview).toHaveBeenCalled());

    const groupSelect = screen.getByLabelText('Group nodes');
    fireEvent.change(groupSelect, { target: { value: 'program' } });

    await waitFor(() => {
      const parentIds = lastAddedElements
        .filter((el) => String(el.data?.id ?? '').startsWith('group:prog:'))
        .map((el) => el.data?.id);
      expect(parentIds).toContain('group:prog:ACCTMGR');
      expect(parentIds).toContain('group:prog:RATECALC');
      expect(parentIds).toContain('group:prog:BANKING_CORE.LOAN_LEDGER');
      expect(parentIds).not.toContain('group:prog:DEFAULT');
      expect(parentIds).not.toContain('group:prog:BANKING_CORE');
      expect(lastAddedElements.find((el) => el.data?.id === pgmAcct.id)?.data?.parent).toBe('group:prog:ACCTMGR');
      expect(lastAddedElements.find((el) => el.data?.id === varAcct.id)?.data?.parent).toBe('group:prog:ACCTMGR');
      expect(lastAddedElements.find((el) => el.data?.id === tblLoan.id)?.data?.parent).toBe('group:prog:BANKING_CORE.LOAN_LEDGER');
      expect(lastAddedElements.find((el) => el.data?.id === colPrincipal.id)?.data?.parent).toBe('group:prog:BANKING_CORE.LOAN_LEDGER');
    });
  });
});
