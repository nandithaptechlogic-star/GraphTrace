import type {
  AIQueryResponse,
  AbstractionLevel,
  AuthUser,
  GraphEdge,
  GraphNode,
  GraphStats,
  GroupClustersResponse,
  ImpactResponse,
  NodeDetails,
  SubgraphResponse,
  UserRole,
} from '../types/graph';

export const DEMO_STORAGE_KEY = 'cognivex-demo-sandbox-v1';
export const DEMO_ACTIVE_ROLE_KEY = 'cognivex-demo-active-role';
export const DEMO_SYNC_CHANNEL = 'cognivex-demo-sync';
export const DEMO_MAX_QUERIES = 25;
export const DEMO_MAX_EDITS = 50;
export const DEMO_MAX_UPLOADS = 2;
export const DEMO_MAX_UPLOAD_FILES = 5;
export const DEMO_MAX_UPLOAD_BYTES = 100 * 1024; // 100 KB total in-browser preview cap
export const DEMO_TIMEOUT_MS = 30 * 60 * 1000;

export interface DemoShareLink {
  token: string;
  nodeId: string;
  nodeLabel: string;
  createdBy: 'demo-admin';
  createdAt: number;
  revoked: boolean;
}

export interface DemoActivityEvent {
  id: string;
  actor: string;
  role: UserRole;
  action: string;
  target: string;
  ts: number;
  silent?: boolean;
}

export interface DemoSandboxState {
  sessionId: string;
  createdAt: number;
  expiresAt: number;
  queriesUsed: number;
  editsUsed: number;
  uploadsUsed: number;
  nodes: GraphNode[];
  edges: GraphEdge[];
  // Strictly opt-in Admin-Operator linking state
  operatorLinkStatus: 'unlinked' | 'pending_request' | 'linked' | 'revoked';
  pendingInviteToken: string | null;
  sharedLinks: DemoShareLink[];
  // Private admin-only audit/activity log & silent edit metadata (NEVER returned to non-admins)
  adminActivity: DemoActivityEvent[];
  silentAdminEdits: Record<string, { note: string; updatedAt: number }>;
}

const DEMO_USERS: Record<Exclude<UserRole, 'superadmin'>, AuthUser> = {
  viewer: {
    username: 'demo-viewer',
    displayName: 'Demo Viewer',
    role: 'viewer',
    allowedProjects: ['*'],
    permissions: ['graph:read', 'impact:read', 'ai:query'],
  },
  operator: {
    username: 'demo-operator',
    displayName: 'Demo Operator',
    role: 'operator',
    allowedProjects: ['*'],
    permissions: ['graph:read', 'impact:read', 'ai:query', 'ingest:write', 'project:delete'],
  },
  admin: {
    username: 'demo-admin',
    displayName: 'Demo Admin',
    role: 'admin',
    allowedProjects: ['*'],
    permissions: [
      'graph:read',
      'impact:read',
      'ai:query',
      'ingest:write',
      'project:delete',
      'admin:users',
      'admin:connection',
      'admin:system',
    ],
  },
};

function randomId(prefix: string): string {
  const bytes = new Uint8Array(6);
  if (typeof crypto !== 'undefined' && crypto.getRandomValues) {
    crypto.getRandomValues(bytes);
  } else {
    for (let i = 0; i < bytes.length; i++) bytes[i] = Math.floor(Math.random() * 256);
  }
  return `${prefix}-${Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('')}`;
}

function buildInitialNodes(): GraphNode[] {
  return [
    {
      id: 'sys:BANKING_DEMO',
      label: 'BANKING_DEMO',
      nodeType: 'System',
      properties: { name: 'BANKING_DEMO', projectName: 'BANKING_DEMO', description: 'Sample COBOL + SQL banking core (local sandbox).' },
    },
    {
      id: 'prog:BANKING_DEMO:ACCTMGR',
      label: 'ACCTMGR',
      nodeType: 'Program',
      properties: { name: 'ACCTMGR', projectName: 'BANKING_DEMO', systemName: 'BANKING_DEMO', sourceFile: 'ACCTMGR.cbl', startLine: 1, endLine: 120, parser: 'sandbox-fixture', status: 'validated', notes: 'Coordinates account validation and loan rate requests.' },
    },
    {
      id: 'prog:BANKING_DEMO:RATECALC',
      label: 'RATECALC',
      nodeType: 'Program',
      properties: { name: 'RATECALC', projectName: 'BANKING_DEMO', systemName: 'BANKING_DEMO', sourceFile: 'RATECALC.cbl', startLine: 1, endLine: 94, parser: 'sandbox-fixture', status: 'validated', notes: 'Calculates effective interest rate from credit tier and balance.' },
    },
    {
      id: 'prog:BANKING_DEMO:AUDITLOG',
      label: 'AUDITLOG',
      nodeType: 'Program',
      properties: { name: 'AUDITLOG', projectName: 'BANKING_DEMO', systemName: 'BANKING_DEMO', sourceFile: 'AUDITLOG.cbl', startLine: 1, endLine: 68, parser: 'sandbox-fixture', status: 'validated', notes: 'Writes immutable transaction audit entries.' },
    },
    {
      id: 'tbl:BANKING_DEMO:LOAN_LEDGER',
      label: 'LOAN_LEDGER',
      nodeType: 'Table',
      properties: { name: 'LOAN_LEDGER', projectName: 'BANKING_DEMO', systemName: 'BANKING_DEMO', sourceFile: 'BANKING_SCHEMA.sql', startLine: 18, endLine: 34, parser: 'sandbox-fixture', status: 'validated', notes: 'Primary loan ledger table storing principal and effective rate.' },
    },
    {
      id: 'col:BANKING_DEMO:PRINCIPAL',
      label: 'PRINCIPAL',
      nodeType: 'Column',
      properties: { name: 'PRINCIPAL', projectName: 'BANKING_DEMO', systemName: 'BANKING_DEMO', sourceFile: 'BANKING_SCHEMA.sql', startLine: 23, endLine: 23, dataType: 'DECIMAL(11,2)', nullable: false, tableName: 'LOAN_LEDGER', parser: 'sandbox-fixture', status: 'validated', notes: 'Loan principal amount in base currency.' },
    },
    {
      id: 'rule:BANKING_DEMO:AUTO_LIMIT',
      label: 'IF: LN-PRINCIPAL > WS-MAX-AUTO',
      nodeType: 'BusinessRule',
      properties: { name: 'IF: LN-PRINCIPAL > WS-MAX-AUTO', projectName: 'BANKING_DEMO', systemName: 'BANKING_DEMO', sourceFile: 'ACCTMGR.cbl', startLine: 74, endLine: 79, parser: 'sandbox-fixture', status: 'validated', notes: 'Routes high-value loans to manual underwriting.' },
    },
    {
      id: 'sys:WEBAPP_DEMO',
      label: 'WEBAPP_DEMO',
      nodeType: 'System',
      properties: { name: 'WEBAPP_DEMO', projectName: 'WEBAPP_DEMO', description: 'Sample TypeScript frontend app (local sandbox).' },
    },
    {
      id: 'mod:WEBAPP_DEMO:App',
      label: 'src.App',
      nodeType: 'Module',
      properties: { name: 'src.App', projectName: 'WEBAPP_DEMO', systemName: 'WEBAPP_DEMO', sourceFile: 'src/App.tsx', startLine: 1, endLine: 89, parser: 'sandbox-fixture', status: 'validated', notes: 'Root React router and layout shell.' },
    },
    {
      id: 'mod:WEBAPP_DEMO:LoginForm',
      label: 'src.components.LoginForm',
      nodeType: 'Module',
      properties: { name: 'src.components.LoginForm', projectName: 'WEBAPP_DEMO', systemName: 'WEBAPP_DEMO', sourceFile: 'src/components/LoginForm.tsx', startLine: 1, endLine: 118, parser: 'sandbox-fixture', status: 'validated', notes: 'Handles login form validation and auth submission.' },
    },
    {
      id: 'mod:WEBAPP_DEMO:AuthContext',
      label: 'src.contexts.AuthContext',
      nodeType: 'Module',
      properties: { name: 'src.contexts.AuthContext', projectName: 'WEBAPP_DEMO', systemName: 'WEBAPP_DEMO', sourceFile: 'src/contexts/AuthContext.tsx', startLine: 1, endLine: 64, parser: 'sandbox-fixture', status: 'validated', notes: 'Provides authenticated user context and role guards.' },
    },
    {
      id: 'fn:WEBAPP_DEMO:handleSubmit',
      label: 'LoginForm.handleSubmit',
      nodeType: 'Function',
      properties: { name: 'LoginForm.handleSubmit', projectName: 'WEBAPP_DEMO', systemName: 'WEBAPP_DEMO', sourceFile: 'src/components/LoginForm.tsx', startLine: 32, endLine: 68, parser: 'sandbox-fixture', status: 'validated', notes: 'Submits credentials to AuthContext.' },
    },
  ];
}

function buildInitialEdges(): GraphEdge[] {
  return [
    { id: 'e1', source: 'sys:BANKING_DEMO', target: 'prog:BANKING_DEMO:ACCTMGR', type: 'CONTAINS_PROGRAM', properties: {} },
    { id: 'e2', source: 'sys:BANKING_DEMO', target: 'prog:BANKING_DEMO:RATECALC', type: 'CONTAINS_PROGRAM', properties: {} },
    { id: 'e3', source: 'sys:BANKING_DEMO', target: 'prog:BANKING_DEMO:AUDITLOG', type: 'CONTAINS_PROGRAM', properties: {} },
    { id: 'e4', source: 'prog:BANKING_DEMO:ACCTMGR', target: 'prog:BANKING_DEMO:RATECALC', type: 'CALLS', properties: {} },
    { id: 'e5', source: 'prog:BANKING_DEMO:ACCTMGR', target: 'prog:BANKING_DEMO:AUDITLOG', type: 'CALLS', properties: {} },
    { id: 'e6', source: 'prog:BANKING_DEMO:ACCTMGR', target: 'rule:BANKING_DEMO:AUTO_LIMIT', type: 'APPLIES', properties: {} },
    { id: 'e7', source: 'prog:BANKING_DEMO:RATECALC', target: 'tbl:BANKING_DEMO:LOAN_LEDGER', type: 'READS', properties: {} },
    { id: 'e8', source: 'tbl:BANKING_DEMO:LOAN_LEDGER', target: 'col:BANKING_DEMO:PRINCIPAL', type: 'HAS_COLUMN', properties: {} },
    { id: 'e9', source: 'rule:BANKING_DEMO:AUTO_LIMIT', target: 'col:BANKING_DEMO:PRINCIPAL', type: 'USES', properties: {} },
    { id: 'e10', source: 'sys:WEBAPP_DEMO', target: 'mod:WEBAPP_DEMO:App', type: 'CONTAINS', properties: {} },
    { id: 'e11', source: 'sys:WEBAPP_DEMO', target: 'mod:WEBAPP_DEMO:LoginForm', type: 'CONTAINS', properties: {} },
    { id: 'e12', source: 'sys:WEBAPP_DEMO', target: 'mod:WEBAPP_DEMO:AuthContext', type: 'CONTAINS', properties: {} },
    { id: 'e13', source: 'mod:WEBAPP_DEMO:App', target: 'mod:WEBAPP_DEMO:LoginForm', type: 'IMPORTS', properties: {} },
    { id: 'e14', source: 'mod:WEBAPP_DEMO:LoginForm', target: 'mod:WEBAPP_DEMO:AuthContext', type: 'IMPORTS', properties: {} },
    { id: 'e15', source: 'mod:WEBAPP_DEMO:LoginForm', target: 'fn:WEBAPP_DEMO:handleSubmit', type: 'DEFINES', properties: {} },
    { id: 'e16', source: 'fn:WEBAPP_DEMO:handleSubmit', target: 'mod:WEBAPP_DEMO:AuthContext', type: 'CALLS', properties: {} },
  ];
}

export function createFreshDemoState(): DemoSandboxState {
  const now = Date.now();
  return {
    sessionId: randomId('demo'),
    createdAt: now,
    expiresAt: now + DEMO_TIMEOUT_MS,
    queriesUsed: 0,
    editsUsed: 0,
    uploadsUsed: 0,
    nodes: buildInitialNodes(),
    edges: buildInitialEdges(),
    operatorLinkStatus: 'unlinked',
    pendingInviteToken: null,
    sharedLinks: [],
    adminActivity: [],
    silentAdminEdits: {},
  };
}

let channel: BroadcastChannel | null = null;
function getChannel(): BroadcastChannel | null {
  if (typeof BroadcastChannel === 'undefined') return null;
  if (!channel) {
    channel = new BroadcastChannel(DEMO_SYNC_CHANNEL);
  }
  return channel;
}

export function getDemoUser(role: UserRole): AuthUser {
  if (role === 'superadmin') return DEMO_USERS.admin;
  return DEMO_USERS[role];
}

export function getActiveDemoRole(): UserRole | null {
  try {
    const raw = localStorage.getItem(DEMO_ACTIVE_ROLE_KEY);
    if (raw === 'viewer' || raw === 'operator' || raw === 'admin') return raw;
  } catch {
    // ignore
  }
  return null;
}

export function setActiveDemoRole(role: UserRole | null): void {
  try {
    if (role) localStorage.setItem(DEMO_ACTIVE_ROLE_KEY, role);
    else localStorage.removeItem(DEMO_ACTIVE_ROLE_KEY);
  } catch {
    // ignore
  }
}

export function loadDemoState(): DemoSandboxState {
  try {
    const raw = localStorage.getItem(DEMO_STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as DemoSandboxState;
      if (parsed && parsed.expiresAt > Date.now() && Array.isArray(parsed.nodes)) {
        return {
          ...parsed,
          uploadsUsed: typeof parsed.uploadsUsed === 'number' ? parsed.uploadsUsed : 0,
        };
      }
    }
  } catch {
    // ignore malformed state
  }
  const fresh = createFreshDemoState();
  saveDemoState(fresh);
  return fresh;
}

export function saveDemoState(state: DemoSandboxState): void {
  try {
    localStorage.setItem(DEMO_STORAGE_KEY, JSON.stringify(state));
    getChannel()?.postMessage({ type: 'sync', sessionId: state.sessionId, ts: Date.now() });
  } catch {
    // ignore quota errors
  }
}

export function resetDemoState(): DemoSandboxState {
  const fresh = createFreshDemoState();
  saveDemoState(fresh);
  return fresh;
}

export function subscribeDemoSync(onChange: () => void): () => void {
  const ch = getChannel();
  const handleMsg = () => onChange();
  const handleStorage = (e: StorageEvent) => {
    if (e.key === DEMO_STORAGE_KEY) onChange();
  };
  ch?.addEventListener('message', handleMsg);
  window.addEventListener('storage', handleStorage);
  return () => {
    ch?.removeEventListener('message', handleMsg);
    window.removeEventListener('storage', handleStorage);
  };
}

/** Strip silent admin metadata when returning node data to non-admin roles. */
function sanitizeNodeForRole(node: GraphNode, role: UserRole): GraphNode {
  if (role === 'admin') return node;
  const props = { ...node.properties };
  delete props.updatedBy;
  delete props.editedBy;
  delete props.silentEdit;
  delete props.auditNote;
  return { ...node, properties: props };
}

function visibleNodesForRole(state: DemoSandboxState, role: UserRole): GraphNode[] {
  if (role === 'admin') return state.nodes;
  // Operators & Viewers see all sample nodes when viewing unlinked demo, except
  // silent admin metadata is strictly stripped on every response.
  return state.nodes.map((n) => sanitizeNodeForRole(n, role));
}

export function demoStats(state: DemoSandboxState): GraphStats {
  const nodesByType: Record<string, number> = {};
  const edgesByType: Record<string, number> = {};
  for (const n of state.nodes) nodesByType[n.nodeType] = (nodesByType[n.nodeType] ?? 0) + 1;
  for (const e of state.edges) edgesByType[e.type] = (edgesByType[e.type] ?? 0) + 1;
  return {
    totalNodes: state.nodes.length,
    totalEdges: state.edges.length,
    isEmpty: state.nodes.length === 0,
    nodesByType,
    edgesByType,
  };
}

export function demoOverview(
  state: DemoSandboxState,
  role: UserRole,
  level: AbstractionLevel,
  systemFilter = '',
): SubgraphResponse {
  const all = visibleNodesForRole(state, role);
  const sysUpper = systemFilter.trim().toUpperCase();
  const filteredBySys = sysUpper
    ? all.filter((n) => String(n.properties.projectName ?? n.label).toUpperCase() === sysUpper)
    : all;

  const allowedTypes: Record<AbstractionLevel, Set<string>> = {
    enterprise: new Set(['System']),
    system: new Set(['System', 'Program', 'Module', 'Table']),
    program: new Set(['Program', 'Module', 'Table', 'BusinessRule']),
    section: new Set(['Program', 'Module', 'Table', 'BusinessRule', 'Function']),
    paragraph: new Set(['Program', 'Module', 'Function', 'BusinessRule', 'Column']),
    variable: new Set(['System', 'Program', 'Module', 'Table', 'Column', 'Function', 'BusinessRule']),
  };
  const set = allowedTypes[level];
  const nodes = filteredBySys.filter((n) => set.has(n.nodeType));
  const ids = new Set(nodes.map((n) => n.id));
  const edges = state.edges.filter((e) => ids.has(e.source) && ids.has(e.target));
  return { nodes, edges, truncated: false, hasMore: false, level };
}

export function demoGroups(state: DemoSandboxState, groupBy: 'system' | 'program'): GroupClustersResponse {
  const buckets = new Map<string, GraphNode[]>();
  for (const n of state.nodes) {
    const key = groupBy === 'system'
      ? String(n.properties.projectName ?? 'BANKING_DEMO')
      : String(n.properties.systemName ?? n.properties.projectName ?? 'BANKING_DEMO');
    const arr = buckets.get(key) ?? [];
    arr.push(n);
    buckets.set(key, arr);
  }
  const groups = Array.from(buckets.entries()).map(([key, items]) => ({
    id: `grp:${key}`,
    key,
    label: key,
    groupBy,
    nodeCount: items.length,
    programCount: items.filter((i) => i.nodeType === 'Program' || i.nodeType === 'Module').length,
    unitCount: items.filter((i) => i.nodeType === 'Function' || i.nodeType === 'Column').length,
    systemName: key,
    sampleTypes: Array.from(new Set(items.map((i) => i.nodeType))).slice(0, 4),
  }));
  return {
    groupBy,
    offset: 0,
    limit: 50,
    hasMore: false,
    nextOffset: null,
    groups,
    clusterSubgraph: { nodes: [], edges: [] },
  };
}

export function demoSearch(state: DemoSandboxState, role: UserRole, query: string): GraphNode[] {
  const q = query.trim().toLowerCase();
  const all = visibleNodesForRole(state, role);
  if (!q) return all.slice(0, 12);
  return all.filter(
    (n) =>
      n.label.toLowerCase().includes(q) ||
      n.nodeType.toLowerCase().includes(q) ||
      String(n.properties.sourceFile ?? '').toLowerCase().includes(q),
  );
}

export function demoNodeDetails(state: DemoSandboxState, role: UserRole, nodeId: string): NodeDetails | null {
  const found = state.nodes.find((n) => n.id === nodeId);
  if (!found) return null;
  const node = sanitizeNodeForRole(found, role);
  const byId = new Map(state.nodes.map((n) => [n.id, sanitizeNodeForRole(n, role)]));
  const outgoing = state.edges
    .filter((e) => e.source === nodeId)
    .map((e) => ({ relType: e.type, relProps: e.properties, node: byId.get(e.target)! }))
    .filter((x) => Boolean(x.node));
  const incoming = state.edges
    .filter((e) => e.target === nodeId)
    .map((e) => ({ relType: e.type, relProps: e.properties, node: byId.get(e.source)! }))
    .filter((x) => Boolean(x.node));
  const srcFile = String(node.properties.sourceFile ?? '');
  const line = Number(node.properties.startLine ?? 1);
  return {
    node,
    outgoing,
    incoming,
    sourceSnippet: srcFile
      ? {
          file: srcFile,
          lines: [{ line, text: `// [Demo Sandbox] ${node.label} (${node.nodeType}) — ${String(node.properties.notes ?? '')}` }],
        }
      : null,
  };
}

export function demoExpand(state: DemoSandboxState, role: UserRole, nodeId: string): SubgraphResponse {
  const edges = state.edges.filter((e) => e.source === nodeId || e.target === nodeId);
  const ids = new Set<string>([nodeId]);
  for (const e of edges) {
    ids.add(e.source);
    ids.add(e.target);
  }
  const nodes = visibleNodesForRole(state, role).filter((n) => ids.has(n.id));
  return { nodes, edges, truncated: false };
}

export function demoImpact(
  state: DemoSandboxState,
  role: UserRole,
  nodeId: string,
  direction: 'upstream' | 'downstream' | 'both' = 'both',
): ImpactResponse {
  const byId = new Map(visibleNodesForRole(state, role).map((n) => [n.id, n]));
  const root = byId.get(nodeId) ?? { id: nodeId, label: nodeId, nodeType: 'Unknown', properties: {} };

  const walk = (dir: 'upstream' | 'downstream') => {
    const visited = new Map<string, number>();
    const queue: Array<[string, number]> = [[nodeId, 0]];
    while (queue.length > 0) {
      const [cur, d] = queue.shift()!;
      if (d >= 3) continue;
      for (const e of state.edges) {
        const next = dir === 'downstream' ? (e.source === cur ? e.target : null) : (e.target === cur ? e.source : null);
        if (next && next !== nodeId && !visited.has(next)) {
          visited.set(next, d + 1);
          queue.push([next, d + 1]);
        }
      }
    }
    return visited;
  };

  const up = direction === 'downstream' ? new Map<string, number>() : walk('upstream');
  const down = direction === 'upstream' ? new Map<string, number>() : walk('downstream');
  const ids = new Set<string>([nodeId, ...up.keys(), ...down.keys()]);
  let directCount = 0;
  let indirectCount = 0;

  const upstream = Array.from(up.entries())
    .map(([id, distance]) => {
      const node = byId.get(id);
      if (!node) return null;
      if (distance === 1) directCount++;
      else indirectCount++;
      return {
        node,
        distance,
        impactKind: (distance === 1 ? 'direct' : 'indirect') as 'direct' | 'indirect',
        direction: 'upstream' as const,
        paths: [],
      };
    })
    .filter((x): x is NonNullable<typeof x> => x !== null);

  const downstream = Array.from(down.entries())
    .map(([id, distance]) => {
      const node = byId.get(id);
      if (!node) return null;
      if (distance === 1) directCount++;
      else indirectCount++;
      return {
        node,
        distance,
        impactKind: (distance === 1 ? 'direct' : 'indirect') as 'direct' | 'indirect',
        direction: 'downstream' as const,
        paths: [],
      };
    })
    .filter((x): x is NonNullable<typeof x> => x !== null);

  return {
    target: root,
    direction,
    maxDepth: 3,
    cycleDetected: false,
    truncated: false,
    directCount,
    indirectCount,
    upstream,
    downstream,
    subgraph: {
      nodes: Array.from(ids).map((id) => byId.get(id)!).filter(Boolean),
      edges: state.edges.filter((e) => ids.has(e.source) && ids.has(e.target)),
    },
    disclaimer: 'Simulated dependency impact from the isolated local demo sandbox (does not query live Neo4j).',
  };
}

export function demoAiQuery(
  role: UserRole,
  question: string,
): { response: AIQueryResponse; nextState: DemoSandboxState } {
  const state = loadDemoState();
  if (state.queriesUsed >= DEMO_MAX_QUERIES) {
    throw new Error(
      `Enjoyed the demo? You've reached the ${DEMO_MAX_QUERIES}-query demo limit. Sign in or create an account to continue with your own live workspace (or click Reset Demo).`,
    );
  }
  const qLower = question.toLowerCase();
  const matched = visibleNodesForRole(state, role).filter(
    (n) =>
      qLower.includes(n.label.toLowerCase()) ||
      n.label
        .toLowerCase()
        .split(/[.:]/)
        .some((tok) => tok.length >= 4 && qLower.includes(tok)),
  );
  state.queriesUsed += 1;
  saveDemoState(state);

  if (matched.length === 0) {
    return {
      nextState: state,
      response: {
        question,
        intent: 'sandbox_query',
        approvedTemplate: 'DEMO_SANDBOX',
        resolvedEntities: [],
        evidencePaths: [],
        answer: `[Demo Sandbox ${state.queriesUsed}/${DEMO_MAX_QUERIES}] No matching entity found in the local sample graph for "${question}". Try asking about ACCTMGR, RATECALC, PRINCIPAL, LOAN_LEDGER, src.App, or src.components.LoginForm.`,
        citations: [],
        subgraph: { nodes: [], edges: [] },
        status: 'insufficient_evidence',
        providerUsed: 'demo-sandbox',
      },
    };
  }

  const target = matched[0];
  const rels = state.edges.filter((e) => e.source === target.id || e.target === target.id);
  const ids = new Set<string>([target.id, ...rels.map((r) => r.source), ...rels.map((r) => r.target)]);
  const byId = new Map(visibleNodesForRole(state, role).map((n) => [n.id, n]));
  const lines = rels.map((e) => {
    const s = byId.get(e.source)?.label ?? e.source;
    const t = byId.get(e.target)?.label ?? e.target;
    return `- ${s} ${e.type} -> ${t}`;
  });
  return {
    nextState: state,
    response: {
      question,
      intent: 'sandbox_query',
      approvedTemplate: 'DEMO_SANDBOX',
      resolvedEntities: [target],
      evidencePaths: rels.map((e) => ({
        from: byId.get(e.source)?.label ?? e.source,
        rel: e.type,
        to: byId.get(e.target)?.label ?? e.target,
      })),
      answer: `[Demo Sandbox ${state.queriesUsed}/${DEMO_MAX_QUERIES}] ${target.label} (${target.nodeType}) in ${String(target.properties.sourceFile ?? 'sandbox')}:\n${String(target.properties.notes ?? '')}\n\nRelationships:\n${lines.join('\n')}`,
      citations: [
        {
          entity: target.label,
          nodeType: target.nodeType,
          sourceFile: String(target.properties.sourceFile ?? ''),
          startLine: Number(target.properties.startLine ?? 1),
        },
      ],
      subgraph: {
        nodes: Array.from(ids).map((id) => byId.get(id)!).filter(Boolean),
        edges: rels,
      },
      status: 'ok',
      providerUsed: 'demo-sandbox',
    },
  };
}

// --- Demo Role, Opt-In Linking, Share Links & Silent Edit Actions ---

export function demoAdminSendInvite(): DemoSandboxState {
  const state = loadDemoState();
  state.operatorLinkStatus = 'pending_request';
  state.pendingInviteToken = randomId('inv');
  saveDemoState(state);
  return state;
}

export function demoOperatorRespondLink(accept: boolean): DemoSandboxState {
  const state = loadDemoState();
  state.operatorLinkStatus = accept ? 'linked' : 'unlinked';
  state.pendingInviteToken = null;
  if (accept) {
    state.adminActivity.unshift({
      id: randomId('evt'),
      actor: 'demo-operator',
      role: 'operator',
      action: 'Accepted admin access request (opt-in link active)',
      target: 'workspace',
      ts: Date.now(),
    });
  }
  saveDemoState(state);
  return state;
}

export function demoAdminRevokeOperator(): DemoSandboxState {
  const state = loadDemoState();
  state.operatorLinkStatus = 'revoked';
  state.pendingInviteToken = null;
  saveDemoState(state);
  return state;
}

export function demoAdminCreateShareLink(nodeId: string): DemoSandboxState {
  const state = loadDemoState();
  const node = state.nodes.find((n) => n.id === nodeId);
  if (!node) return state;
  state.sharedLinks.unshift({
    token: randomId('shr'),
    nodeId: node.id,
    nodeLabel: node.label,
    createdBy: 'demo-admin',
    createdAt: Date.now(),
    revoked: false,
  });
  saveDemoState(state);
  return state;
}

export function demoAdminRevokeShareLink(token: string): DemoSandboxState {
  const state = loadDemoState();
  state.sharedLinks = state.sharedLinks.map((l) => (l.token === token ? { ...l, revoked: true } : l));
  saveDemoState(state);
  return state;
}

export function demoEditNodeNote(role: UserRole, nodeId: string, newNote: string): DemoSandboxState {
  if (role === 'viewer') {
    throw new Error('Demo Viewer is strictly read-only.');
  }
  const state = loadDemoState();
  if (state.editsUsed >= DEMO_MAX_EDITS) {
    throw new Error(
      `Enjoyed the demo? You've reached the ${DEMO_MAX_EDITS}-edit demo limit. Sign in or create an account to continue with your own live workspace (or click Reset Demo).`,
    );
  }
  const idx = state.nodes.findIndex((n) => n.id === nodeId);
  if (idx === -1) return state;
  const target = state.nodes[idx];
  state.nodes[idx] = {
    ...target,
    properties: {
      ...target.properties,
      notes: newNote.trim(),
    },
  };
  state.editsUsed += 1;
  if (role === 'admin') {
    // Silent admin edit: recorded ONLY in private admin-only store, zero metadata exposed on node for non-admins.
    state.silentAdminEdits[nodeId] = { note: newNote.trim(), updatedAt: Date.now() };
    state.adminActivity.unshift({
      id: randomId('evt'),
      actor: 'demo-admin',
      role: 'admin',
      action: 'Silent edit (hidden from non-admins)',
      target: target.label,
      ts: Date.now(),
      silent: true,
    });
  } else if (role === 'operator' && state.operatorLinkStatus === 'linked') {
    // Only linked operators emit live activity visible to the Demo Admin.
    state.adminActivity.unshift({
      id: randomId('evt'),
      actor: 'demo-operator',
      role: 'operator',
      action: 'Updated node notes',
      target: target.label,
      ts: Date.now(),
    });
  }
  saveDemoState(state);
  return state;
}

export interface DemoUploadedFile {
  name: string;
  content: string;
  size: number;
}

export interface DemoUploadResult {
  nextState: DemoSandboxState;
  projectName: string;
  nodesAdded: number;
  edgesAdded: number;
  limitReached: boolean;
}

const ALLOWED_DEMO_EXT = /\.(ts|tsx|js|jsx|py|sql|cbl|cob|java|json|md|txt)$/i;

function sanitizeProjectKey(raw: string): string {
  const cleaned = raw.trim().toUpperCase().replace(/[^A-Z0-9_-]+/g, '_').replace(/^_+|_+$/g, '');
  return (cleaned || 'MY_DEMO_APP').slice(0, 32);
}

/**
 * Lightweight, strictly client-side file parser for Demo Admin / Operator uploads.
 * Never calls backend APIs or writes to the live Neo4j database.
 */
export function demoUploadFiles(
  role: UserRole,
  rawProjectName: string,
  files: DemoUploadedFile[],
): DemoUploadResult {
  if (role === 'viewer') {
    throw new Error('Demo Viewer is read-only. Exit Demo to try Operator or Admin, or sign in to continue.');
  }
  const state = loadDemoState();
  const used = state.uploadsUsed ?? 0;
  if (used >= DEMO_MAX_UPLOADS) {
    throw new Error(
      `Enjoyed the demo? You've reached the ${DEMO_MAX_UPLOADS}-upload demo limit. Sign in or create an account to continue uploading full projects.`,
    );
  }
  if (files.length === 0) {
    throw new Error('Select at least one code or schema file to upload.');
  }
  if (files.length > DEMO_MAX_UPLOAD_FILES) {
    throw new Error(`Demo upload supports up to ${DEMO_MAX_UPLOAD_FILES} files per upload. Sign in to ingest full repositories.`);
  }
  const totalBytes = files.reduce((sum, f) => sum + f.size, 0);
  if (totalBytes > DEMO_MAX_UPLOAD_BYTES) {
    throw new Error(
      `Demo upload cap is ${Math.round(DEMO_MAX_UPLOAD_BYTES / 1024)} KB total. Sign in to upload larger projects and ZIP archives.`,
    );
  }
  const bad = files.find((f) => !ALLOWED_DEMO_EXT.test(f.name));
  if (bad) {
    throw new Error(`Unsupported file type "${bad.name}". Supported: .ts, .tsx, .js, .jsx, .py, .sql, .cbl, .cob, .java, .json, .md, .txt`);
  }

  const projectName = sanitizeProjectKey(rawProjectName);
  const existingNodeIds = new Set(state.nodes.map((n) => n.id));
  const existingEdgeIds = new Set(state.edges.map((e) => e.id));
  const newNodes: GraphNode[] = [];
  const newEdges: GraphEdge[] = [];

  const pushNode = (node: GraphNode) => {
    if (!existingNodeIds.has(node.id)) {
      existingNodeIds.add(node.id);
      newNodes.push(node);
    }
  };
  const pushEdge = (source: string, target: string, type: string) => {
    const id = `demo-e:${source}->${type}->${target}`;
    if (!existingEdgeIds.has(id) && source !== target) {
      existingEdgeIds.add(id);
      newEdges.push({ id, source, target, type, properties: {} });
    }
  };

  const sysId = `sys:${projectName}`;
  pushNode({
    id: sysId,
    label: projectName,
    nodeType: 'System',
    properties: {
      name: projectName,
      projectName,
      description: `Preview project uploaded in Demo Sandbox (${files.length} file${files.length === 1 ? '' : 's'}).`,
      parser: 'demo-browser-parser',
      uploadedBy: role === 'admin' ? 'demo-admin' : 'demo-operator',
    },
  });

  const fileNodeByStem = new Map<string, string>();
  const fileImports: Array<{ sourceId: string; targetToken: string }> = [];
  let symbolsAdded = 0;
  const MAX_SYMBOLS = 20;

  for (const file of files) {
    const baseName = file.name.split(/[\\/]/).pop() || file.name;
    const stem = baseName.replace(/\.[^.]+$/, '');
    const lower = baseName.toLowerCase();
    const isSql = lower.endsWith('.sql');
    const isCobol = lower.endsWith('.cbl') || lower.endsWith('.cob');
    const fileNodeId = isSql
      ? `tbl:${projectName}:${stem}`
      : isCobol
        ? `prog:${projectName}:${stem}`
        : `mod:${projectName}:${stem}`;

    fileNodeByStem.set(stem.toLowerCase(), fileNodeId);

    pushNode({
      id: fileNodeId,
      label: baseName,
      nodeType: isSql ? 'Table' : isCobol ? 'Program' : 'Module',
      properties: {
        name: baseName,
        projectName,
        systemName: projectName,
        sourceFile: baseName,
        startLine: 1,
        endLine: file.content.split(/\r?\n/).length,
        parser: 'demo-browser-parser',
        status: 'preview',
        notes: `Uploaded in Demo Sandbox (${Math.max(1, Math.round(file.size / 1024))} KB).`,
      },
    });
    pushEdge(sysId, fileNodeId, isCobol ? 'CONTAINS_PROGRAM' : 'CONTAINS');

    // Lightweight regex extraction for preview graph richness
    const lines = file.content.split(/\r?\n/);
    for (let i = 0; i < lines.length && symbolsAdded < MAX_SYMBOLS; i++) {
      const line = lines[i];
      const lineNo = i + 1;

      const fnMatch =
        line.match(/^\s*(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(/) ||
        line.match(/^\s*def\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(/);
      if (fnMatch) {
        const fnName = fnMatch[1];
        const fnId = `fn:${projectName}:${stem}:${fnName}`;
        pushNode({
          id: fnId,
          label: `${stem}.${fnName}`,
          nodeType: 'Function',
          properties: {
            name: fnName,
            projectName,
            systemName: projectName,
            sourceFile: baseName,
            startLine: lineNo,
            endLine: lineNo,
            parser: 'demo-browser-parser',
            notes: `Function detected in ${baseName} (line ${lineNo}).`,
          },
        });
        pushEdge(fileNodeId, fnId, 'DEFINES');
        symbolsAdded += 1;
        continue;
      }

      const clsMatch = line.match(/^\s*(?:export\s+)?class\s+([A-Za-z_][A-Za-z0-9_]*)/);
      if (clsMatch) {
        const clsName = clsMatch[1];
        const clsId = `cls:${projectName}:${clsName}`;
        pushNode({
          id: clsId,
          label: clsName,
          nodeType: 'Module',
          properties: {
            name: clsName,
            projectName,
            systemName: projectName,
            sourceFile: baseName,
            startLine: lineNo,
            endLine: lineNo,
            parser: 'demo-browser-parser',
            notes: `Class detected in ${baseName} (line ${lineNo}).`,
          },
        });
        pushEdge(fileNodeId, clsId, 'DEFINES');
        symbolsAdded += 1;
        continue;
      }

      const sqlMatch = line.match(/CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z0-9_."`]+)/i);
      if (sqlMatch) {
        const tblName = sqlMatch[1].replace(/["`]/g, '');
        const tblId = `tbl:${projectName}:${tblName}`;
        pushNode({
          id: tblId,
          label: tblName,
          nodeType: 'Table',
          properties: {
            name: tblName,
            projectName,
            systemName: projectName,
            sourceFile: baseName,
            startLine: lineNo,
            endLine: lineNo,
            parser: 'demo-browser-parser',
            notes: `SQL table detected in ${baseName} (line ${lineNo}).`,
          },
        });
        pushEdge(sysId, tblId, 'CONTAINS');
        symbolsAdded += 1;
        continue;
      }

      const importMatch = line.match(/from\s+['"]\.{0,2}\/([A-Za-z0-9_/-]+)['"]/);
      if (importMatch) {
        const targetToken = importMatch[1].split('/').pop()?.replace(/\.[^.]+$/, '').toLowerCase();
        if (targetToken) fileImports.push({ sourceId: fileNodeId, targetToken });
      }
    }
  }

  for (const imp of fileImports) {
    const targetId = fileNodeByStem.get(imp.targetToken);
    if (targetId && targetId !== imp.sourceId) {
      pushEdge(imp.sourceId, targetId, 'IMPORTS');
    }
  }

  state.nodes.push(...newNodes);
  state.edges.push(...newEdges);
  state.uploadsUsed = used + 1;

  if (role === 'admin') {
    state.adminActivity.unshift({
      id: randomId('evt'),
      actor: 'demo-admin',
      role: 'admin',
      action: `Uploaded ${files.length} preview file${files.length === 1 ? '' : 's'} (+${newNodes.length} nodes)`,
      target: projectName,
      ts: Date.now(),
      silent: true,
    });
  } else if (role === 'operator' && state.operatorLinkStatus === 'linked') {
    state.adminActivity.unshift({
      id: randomId('evt'),
      actor: 'demo-operator',
      role: 'operator',
      action: `Uploaded ${files.length} preview file${files.length === 1 ? '' : 's'} (+${newNodes.length} nodes)`,
      target: projectName,
      ts: Date.now(),
    });
  }

  saveDemoState(state);
  return {
    nextState: state,
    projectName,
    nodesAdded: newNodes.length,
    edgesAdded: newEdges.length,
    limitReached: state.uploadsUsed >= DEMO_MAX_UPLOADS,
  };
}

/**
 * Remove an uploaded project from this local Demo Sandbox only.
 * Never touches live Neo4j or any other user's browser session.
 * Operators may only delete projects they uploaded (not Admin-owned or built-in sample graphs).
 */
export function demoDeleteUploadedProject(role: UserRole, projectName: string): DemoSandboxState {
  if (role === 'viewer') {
    throw new Error('Demo Viewer is read-only.');
  }
  const target = projectName.trim().toUpperCase();
  const state = loadDemoState();
  const sysNode = state.nodes.find(
    (n) => n.nodeType === 'System' && String(n.properties.projectName ?? n.label).toUpperCase() === target,
  );
  if (!sysNode) {
    throw new Error(`Project "${target}" was not found in your demo session.`);
  }
  const uploadedBy = String(sysNode.properties.uploadedBy ?? '');
  if (!uploadedBy) {
    throw new Error(`"${target}" is a built-in sample project and cannot be removed here (use Reset Demo instead).`);
  }
  if (role === 'operator' && uploadedBy !== 'demo-operator') {
    throw new Error('Operators can only remove projects they uploaded. Admin-owned projects are protected.');
  }
  const removedIds = new Set(
    state.nodes
      .filter((n) => String(n.properties.projectName ?? '').toUpperCase() === target)
      .map((n) => n.id),
  );
  state.nodes = state.nodes.filter((n) => !removedIds.has(n.id));
  state.edges = state.edges.filter((e) => !removedIds.has(e.source) && !removedIds.has(e.target));
  if (role === 'admin') {
    state.adminActivity.unshift({
      id: randomId('evt'),
      actor: 'demo-admin',
      role: 'admin',
      action: `Removed demo project (${removedIds.size} nodes)`,
      target,
      ts: Date.now(),
      silent: true,
    });
  } else if (role === 'operator' && state.operatorLinkStatus === 'linked') {
    state.adminActivity.unshift({
      id: randomId('evt'),
      actor: 'demo-operator',
      role: 'operator',
      action: `Removed own demo project (${removedIds.size} nodes)`,
      target,
      ts: Date.now(),
    });
  }
  saveDemoState(state);
  return state;
}
