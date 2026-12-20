import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  Bot,
  Database,
  Info,
  Mic,
  MicOff,
  Moon,
  Shield,
  Sparkles,
  Sun,
  UploadCloud,
  Users,
} from 'lucide-react';
import { api, getAuthToken, registerUnauthorizedHandler, setAuthToken } from './api/client';
import { AdminModal } from './components/AdminModal';
import { AuthModal } from './components/AuthModal';
import { AuthPage } from './components/AuthPage';
import { DemoCollabModal } from './components/DemoCollabModal';
import { DemoUploadModal } from './components/DemoUploadModal';
import { GraphCanvas, type GroupMode, type LayoutMode, type ThemeMode } from './components/GraphCanvas';
import { IngestModal } from './components/IngestModal';
import { AboutTeamModal, LandingPage } from './components/LandingPage';
import { LiveCollabModal } from './components/LiveCollabModal';
import { Neo4jStatusModal } from './components/Neo4jStatusModal';
import { OwnerOverviewModal } from './components/OwnerOverviewModal';
import { RightInspector, type InspectorTab } from './components/RightInspector';
import { SidebarControls } from './components/SidebarControls';
import {
  demoAiQuery,
  demoExpand,
  demoGroups,
  demoImpact,
  demoNodeDetails,
  demoOverview,
  demoSearch,
  demoStats,
  getActiveDemoRole,
  getDemoUser,
  loadDemoState,
  resetDemoState,
  setActiveDemoRole,
  subscribeDemoSync,
  type DemoSandboxState,
} from './demo/demoSandbox';
import { useVoiceInput } from './hooks/useVoiceInput';
import type {
  AIQueryResponse,
  AbstractionLevel,
  AuthUser,
  GraphEdge,
  GraphNode,
  GraphStats,
  GroupClusterItem,
  HealthResponse,
  ImpactResponse,
  Neo4jConnectionInfo,
  NodeDetails,
} from './types/graph';

const DEFAULT_NODE_TYPES = [
  'Enterprise',
  'System',
  'Application',
  'Program',
  'Section',
  'Paragraph',
  'Function',
  'Class',
  'Module',
  'Copybook',
  'DynamicCallTarget',
  'File',
  'Table',
  'Column',
  'View',
  'StoredProcedure',
  'Trigger',
  'Endpoint',
  'BusinessRule',
  'Rule',
  'Variable',
];

const DEFAULT_REL_TYPES = [
  'HAS_SYSTEM',
  'CONTAINS_PROGRAM',
  'CONTAINS',
  'DEFINES',
  'CHILD_OF',
  'CALLS',
  'DYNAMIC_CALLS',
  'PERFORMS',
  'READS',
  'WRITES',
  'USES',
  'APPLIES',
  'INCLUDES',
  'REFERENCES',
  'HAS_COLUMN',
  'IMPORTS',
  'EXPOSES',
  'HAS_TRIGGER',
  'TESTS',
];

export default function App() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [stats, setStats] = useState<GraphStats | null>(null);
  const [level, setLevel] = useState<AbstractionLevel>('system');
  const [systemFilter, setSystemFilter] = useState('');
  const [availableSystems, setAvailableSystems] = useState<string[]>([]);
  const [programFilter, setProgramFilter] = useState('');
  const [availablePrograms, setAvailablePrograms] = useState<string[]>([]);
  const [layoutMode, setLayoutMode] = useState<LayoutMode>('cose');
  const [groupMode, setGroupMode] = useState<GroupMode>('none');
  const [serverGroups, setServerGroups] = useState<GroupClusterItem[]>([]);
  const [clusterMapActive, setClusterMapActive] = useState(false);
  const [expandedNodeIds, setExpandedNodeIds] = useState<Set<string>>(() => new Set());
  const expandSnapshotsRef = useRef<
    Array<{ nodeId: string; nodes: GraphNode[]; edges: GraphEdge[]; truncated: boolean }>
  >([]);
  const [neo4jModalOpen, setNeo4jModalOpen] = useState(false);
  const [neo4jInfo, setNeo4jInfo] = useState<Neo4jConnectionInfo | null>(null);
  const [currentUser, setCurrentUser] = useState<AuthUser | null>(null);
  const [authReady, setAuthReady] = useState(false);
  const [authModalOpen, setAuthModalOpen] = useState(false);
  const [adminModalOpen, setAdminModalOpen] = useState(false);
  const [aboutModalOpen, setAboutModalOpen] = useState(false);
  const [demoState, setDemoState] = useState<DemoSandboxState>(() => loadDemoState());
  const [demoCollabOpen, setDemoCollabOpen] = useState(false);
  const [demoUploadOpen, setDemoUploadOpen] = useState(false);
  const [liveCollabOpen, setLiveCollabOpen] = useState(false);
  const [ownerOverviewOpen, setOwnerOverviewOpen] = useState(false);
  const [welcomeBanner, setWelcomeBanner] = useState<string | null>(null);
  const [unauthView, setUnauthView] = useState<'landing' | 'login' | 'register' | 'notfound'>(() => {
    const p = window.location.pathname.replace(/\/+$/, '') || '/';
    const h = window.location.hash.toLowerCase();
    if (h === '#/login' || h === '#login') return 'login';
    if (h === '#/signup' || h === '#signup' || h === '#/register') return 'register';
    if (p !== '/' && p !== '/index.html') return 'notfound';
    if (h && h !== '#' && h !== '#/' && h !== '#/workspace') return 'notfound';
    return 'landing';
  });

  useEffect(() => {
    const syncHash = () => {
      const p = window.location.pathname.replace(/\/+$/, '') || '/';
      const h = window.location.hash.toLowerCase();
      if (h === '#/login' || h === '#login') {
        setUnauthView('login');
      } else if (h === '#/signup' || h === '#signup' || h === '#/register') {
        setUnauthView('register');
      } else if (h === '' || h === '#' || h === '#/') {
        setUnauthView(p !== '/' && p !== '/index.html' ? 'notfound' : 'landing');
        if (getActiveDemoRole()) {
          setActiveDemoRole(null);
          setDemoCollabOpen(false);
          setDemoUploadOpen(false);
          setCurrentUser(null);
          setRawNodes([]);
          setRawEdges([]);
          setStats(null);
          setSelectedId(null);
          setDetails(null);
          setImpactData(null);
          setAiResponse(null);
        }
      } else if (h !== '#/workspace') {
        setUnauthView('notfound');
      }
    };
    window.addEventListener('hashchange', syncHash);
    window.addEventListener('popstate', syncHash);
    return () => {
      window.removeEventListener('hashchange', syncHash);
      window.removeEventListener('popstate', syncHash);
    };
  }, []);
  const [theme, setTheme] = useState<ThemeMode>(() => {
    const attr = document.documentElement.dataset.theme;
    return attr === 'dark' ? 'dark' : 'light';
  });

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.documentElement.style.colorScheme = theme;
    try {
      localStorage.setItem('cognivex-theme', theme);
    } catch {
      // Ignore storage failures in restricted browser environments
    }
  }, [theme]);

  const [rawNodes, setRawNodes] = useState<GraphNode[]>([]);
  const [rawEdges, setRawEdges] = useState<GraphEdge[]>([]);
  const [truncated, setTruncated] = useState(false);
  const [pageOffset, setPageOffset] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [cursorStack, setCursorStack] = useState<Array<string | null>>([]);
  const [currentCursor, setCurrentCursor] = useState<string | null>(null);
  const [graphLoading, setGraphLoading] = useState(false);
  const [graphError, setGraphError] = useState<string | null>(null);

  const [activeNodeTypes, setActiveNodeTypes] = useState<Set<string>>(() => new Set(DEFAULT_NODE_TYPES));
  const [activeRelTypes, setActiveRelTypes] = useState<Set<string>>(() => new Set(DEFAULT_REL_TYPES));

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [details, setDetails] = useState<NodeDetails | null>(null);
  const [detailsLoading, setDetailsLoading] = useState(false);

  const [searchQuery, setSearchQuery] = useState('');
  const [searchResults, setSearchResults] = useState<GraphNode[]>([]);
  const [searchStatus, setSearchStatus] = useState<'idle' | 'empty' | 'no_match' | 'results'>('idle');

  const [inspectorTab, setInspectorTab] = useState<InspectorTab>('inspect');
  const [inspectorOpen, setInspectorOpen] = useState(false);
  const [ingestOpen, setIngestOpen] = useState(false);

  const [impactDirection, setImpactDirection] = useState<'upstream' | 'downstream' | 'both'>('both');
  const [impactDepth, setImpactDepth] = useState(4);
  const [impactData, setImpactData] = useState<ImpactResponse | null>(null);
  const [impactLoading, setImpactLoading] = useState(false);

  const [aiQuestion, setAiQuestion] = useState('');
  const [aiResponse, setAiResponse] = useState<AIQueryResponse | null>(null);
  const [aiLoading, setAiLoading] = useState(false);

  const handleVoiceTranscript = useCallback((text: string) => {
    setAiQuestion(text);
  }, []);
  const {
    listening: voiceListening,
    voiceError,
    toggle: toggleVoiceInput,
  } = useVoiceInput(handleVoiceTranscript);

  const [expandState, setExpandState] = useState<{
    nodeId: string;
    hasMore: boolean;
    nextOffset: number;
    nextCursor?: string | null;
  } | null>(null);

  const overviewReqRef = useRef(0);
  const detailsReqRef = useRef(0);
  const impactReqRef = useRef(0);
  const aiReqRef = useRef(0);

  const isDemoSession = Boolean(currentUser && currentUser.username.startsWith('demo-'));

  useEffect(() => {
    if (!isDemoSession) return;
    return subscribeDemoSync(() => {
      setDemoState(loadDemoState());
    });
  }, [isDemoSession]);

  const refreshMetadata = useCallback(async () => {
    if (isDemoSession) {
      const ds = loadDemoState();
      setDemoState(ds);
      setStats(demoStats(ds));
      const gSys = demoGroups(ds, 'system');
      setAvailableSystems(gSys.groups.map((g) => g.key).sort());
      setAvailablePrograms(
        Array.from(
          new Set(ds.nodes.filter((n) => n.nodeType === 'Program').map((n) => n.label)),
        ).sort(),
      );
      return;
    }
    try {
      const [h, s, progs, progGroupsRes, sysGroupsRes] = await Promise.all([
        api.health(),
        api.stats(),
        api.overview('program', 100),
        typeof api.groups === 'function' ? api.groups('program', 200).catch(() => null) : Promise.resolve(null),
        typeof api.groups === 'function' ? api.groups('system', 100).catch(() => null) : Promise.resolve(null),
      ]);
      setHealth(h);
      setStats(s);
      const progNames =
        progGroupsRes && progGroupsRes.groups.length > 0
          ? progGroupsRes.groups.map((g) => g.key).sort()
          : Array.from(
              new Set(
                progs.nodes
                  .filter((n) => n.nodeType === 'Program')
                  .map((n) => String(n.properties.programId || n.label)),
              ),
            ).sort();
      setAvailablePrograms(progNames);
      if (sysGroupsRes && sysGroupsRes.groups.length > 0) {
        setAvailableSystems(sysGroupsRes.groups.map((g) => g.key).sort());
      }
    } catch (err) {
      setGraphError(err instanceof Error ? err.message : 'Unable to reach GraphTrace backend');
    }
  }, [isDemoSession]);

  const nodeTypesParam = useMemo(
    () => (activeNodeTypes.size < DEFAULT_NODE_TYPES.length ? Array.from(activeNodeTypes) : undefined),
    [activeNodeTypes],
  );
  const relTypesParam = useMemo(
    () => (activeRelTypes.size < DEFAULT_REL_TYPES.length ? Array.from(activeRelTypes) : undefined),
    [activeRelTypes],
  );

  const loadOverview = useCallback(
    async (
      targetLevel: AbstractionLevel,
      prog: string,
      offset = 0,
      sys = '',
      cursor: string | null = null,
    ) => {
      const reqId = ++overviewReqRef.current;
      setGraphLoading(true);
      setGraphError(null);
      setImpactData(null);
      setClusterMapActive(false);
      setExpandState(null);
      expandSnapshotsRef.current = [];
      setExpandedNodeIds(new Set());
      try {
        if (isDemoSession && currentUser) {
          const ds = loadDemoState();
          setDemoState(ds);
          const res = demoOverview(ds, currentUser.role, targetLevel, sys);
          if (reqId !== overviewReqRef.current) return;
          setRawNodes(res.nodes);
          setRawEdges(res.edges);
          setTruncated(false);
          setPageOffset(0);
          setHasMore(false);
          setNextCursor(null);
          setCurrentCursor(null);
          return;
        }
        const limit = targetLevel === 'variable' ? 80 : 140;
        const res =
          nodeTypesParam || relTypesParam || cursor
            ? await api.overview(
                targetLevel,
                limit,
                prog || undefined,
                offset,
                sys || undefined,
                nodeTypesParam,
                relTypesParam,
                cursor,
              )
            : await api.overview(targetLevel, limit, prog || undefined, offset, sys || undefined);
        if (reqId !== overviewReqRef.current) return;
        setRawNodes(res.nodes);
        setRawEdges(res.edges);
        setTruncated(Boolean(res.truncated));
        setPageOffset(res.offset ?? offset);
        setHasMore(Boolean(res.hasMore));
        setNextCursor(res.nextCursor ?? null);
        setCurrentCursor(cursor);
      } catch (err) {
        if (reqId !== overviewReqRef.current) return;
        setGraphError(err instanceof Error ? err.message : 'Failed to load graph');
      } finally {
        if (reqId === overviewReqRef.current) {
          setGraphLoading(false);
        }
      }
    },
    [currentUser, isDemoSession, nodeTypesParam, relTypesParam],
  );

  useEffect(() => {
    registerUnauthorizedHandler(() => {
      setAuthToken(null);
      setCurrentUser(null);
      setIngestOpen(false);
      setAdminModalOpen(false);
      setNeo4jModalOpen(false);
      setAuthModalOpen(true);
    });
    return () => registerUnauthorizedHandler(null);
  }, []);

  useEffect(() => {
    let cancelled = false;
    const bootstrapSession = async () => {
      const savedDemoRole = getActiveDemoRole();
      if (savedDemoRole) {
        setDemoState(loadDemoState());
        setCurrentUser(getDemoUser(savedDemoRole));
        setAuthModalOpen(false);
        setAuthReady(true);
        return;
      }
      const token = getAuthToken();
      if (!token) {
        setCurrentUser(null);
        setAuthReady(true);
        setAuthModalOpen(true);
        try {
          const h = await api.health();
          if (!cancelled) setHealth(h);
        } catch {
          // Background wake check; ignore transient errors on initial load
        }
        return;
      }

      const [healthRes, meRes] = await Promise.allSettled([api.health(), api.me()]);
      if (cancelled) return;
      if (healthRes.status === 'fulfilled') {
        setHealth(healthRes.value);
      }
      if (meRes.status === 'fulfilled') {
        setCurrentUser(meRes.value.user);
        setAuthModalOpen(false);
        setAuthReady(true);
      } else {
        setAuthToken(null);
        setCurrentUser(null);
        setAuthReady(true);
        setAuthModalOpen(true);
      }
    };
    void bootstrapSession();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!authReady || !currentUser) return;
    void refreshMetadata();
  }, [authReady, currentUser, refreshMetadata]);

  useEffect(() => {
    if (!authReady || !currentUser) return;
    setCursorStack([]);
    void loadOverview(level, programFilter, 0, systemFilter, null);
  }, [authReady, currentUser, level, programFilter, systemFilter, loadOverview]);

  useEffect(() => {
    if (groupMode === 'none' || typeof api.groups !== 'function') {
      setServerGroups([]);
      setClusterMapActive(false);
      return;
    }
    let cancelled = false;
    void api
      .groups(groupMode, 80, 0, systemFilter || undefined, nodeTypesParam, relTypesParam, false)
      .then((res) => {
        if (!cancelled) {
          setServerGroups(res.groups);
        }
      })
      .catch(() => {
        if (!cancelled) setServerGroups([]);
      });
    return () => {
      cancelled = true;
    };
  }, [groupMode, stats?.totalNodes, systemFilter, nodeTypesParam, relTypesParam]);

  const handleToggleClusterMap = useCallback(async () => {
    if (groupMode === 'none' || typeof api.groups !== 'function') return;
    if (clusterMapActive) {
      setClusterMapActive(false);
      await loadOverview(level, programFilter, 0, systemFilter, null);
      return;
    }
    setGraphLoading(true);
    setGraphError(null);
    try {
      const res = await api.groups(groupMode, 80, 0, systemFilter || undefined, nodeTypesParam, relTypesParam);
      setServerGroups(res.groups);
      setRawNodes(res.clusterSubgraph.nodes);
      setRawEdges(res.clusterSubgraph.edges);
      setTruncated(Boolean(res.clusterSubgraph.truncated));
      setHasMore(false);
      setClusterMapActive(true);
    } catch (err) {
      setGraphError(err instanceof Error ? err.message : 'Failed to load cluster overview');
    } finally {
      setGraphLoading(false);
    }
  }, [clusterMapActive, groupMode, level, loadOverview, nodeTypesParam, programFilter, relTypesParam, systemFilter]);

  const handleSelectNode = useCallback(async (nodeId: string) => {
    if (nodeId.startsWith('cluster:system:')) {
      const sysKey = nodeId.slice('cluster:system:'.length);
      setClusterMapActive(false);
      setSystemFilter(sysKey);
      return;
    }
    if (nodeId.startsWith('cluster:program:')) {
      const progKey = nodeId.slice('cluster:program:'.length);
      setClusterMapActive(false);
      setProgramFilter(progKey);
      return;
    }
    const reqId = ++detailsReqRef.current;
    setSelectedId(nodeId);
    setInspectorOpen(true);
    setDetailsLoading(true);
    try {
      if (isDemoSession && currentUser) {
        const det = demoNodeDetails(loadDemoState(), currentUser.role, nodeId);
        if (reqId !== detailsReqRef.current) return;
        setDetails(det);
        return;
      }
      const det = await api.nodeDetails(nodeId);
      if (reqId !== detailsReqRef.current) return;
      setDetails(det);
    } catch (err) {
      if (reqId !== detailsReqRef.current) return;
      setGraphError(err instanceof Error ? err.message : 'Failed to load node details');
    } finally {
      if (reqId === detailsReqRef.current) {
        setDetailsLoading(false);
      }
    }
  }, [currentUser, isDemoSession]);

  const mergeSubgraph = useCallback((nodes: GraphNode[], edges: GraphEdge[]) => {
    setRawNodes((prev) => {
      const map = new Map(prev.map((n) => [n.id, n]));
      nodes.forEach((n) => map.set(n.id, n));
      return Array.from(map.values());
    });
    setRawEdges((prev) => {
      const map = new Map(prev.map((e) => [e.id, e]));
      edges.forEach((e) => map.set(e.id, e));
      return Array.from(map.values());
    });
  }, []);

  const handleExpandNode = useCallback(
    async (nodeId: string, offset = 0, cursor: string | null = null) => {
      setGraphError(null);
      setClusterMapActive(false);
      const snapshotNodes = rawNodes;
      const snapshotEdges = rawEdges;
      const snapshotTruncated = truncated;
      try {
        const sub =
          isDemoSession && currentUser
            ? demoExpand(loadDemoState(), currentUser.role, nodeId)
            : nodeTypesParam || relTypesParam || cursor
              ? await api.expand(nodeId, 50, offset, nodeTypesParam, relTypesParam, cursor)
              : await api.expand(nodeId, 50, offset);
        const existingNodeIds = new Set(snapshotNodes.map((n) => n.id));
        const existingEdgeIds = new Set(snapshotEdges.map((e) => e.id));
        const addsElements =
          sub.nodes.some((n) => !existingNodeIds.has(n.id)) ||
          sub.edges.some((e) => !existingEdgeIds.has(e.id));

        if (offset === 0 && !cursor && (addsElements || sub.hasMore) && !expandSnapshotsRef.current.some((entry) => entry.nodeId === nodeId)) {
          expandSnapshotsRef.current.push({
            nodeId,
            nodes: snapshotNodes,
            edges: snapshotEdges,
            truncated: snapshotTruncated,
          });
        }
        mergeSubgraph(sub.nodes, sub.edges);
        if (addsElements || sub.hasMore || expandSnapshotsRef.current.some((entry) => entry.nodeId === nodeId)) {
          setExpandedNodeIds((prev) => {
            const next = new Set(prev);
            next.add(nodeId);
            return next;
          });
        }
        setExpandState(
          sub.hasMore
            ? {
                nodeId,
                hasMore: true,
                nextOffset: sub.nextOffset ?? offset + 50,
                nextCursor: sub.nextCursor ?? null,
              }
            : { nodeId, hasMore: false, nextOffset: 0, nextCursor: null },
        );
        if (offset === 0 && !cursor) {
          await handleSelectNode(nodeId);
        }
      } catch (err) {
        setGraphError(err instanceof Error ? err.message : 'Failed to expand node');
      }
    },
    [currentUser, handleSelectNode, isDemoSession, mergeSubgraph, nodeTypesParam, rawEdges, rawNodes, relTypesParam, truncated],
  );

  const handleCollapseExpanded = useCallback(() => {
    const stack = expandSnapshotsRef.current;
    if (stack.length === 0) return;
    const matchIdx = selectedId ? stack.findIndex((entry) => entry.nodeId === selectedId) : -1;
    const targetIdx = matchIdx >= 0 ? matchIdx : stack.length - 1;
    const entry = stack[targetIdx];
    expandSnapshotsRef.current = stack.slice(0, targetIdx);
    setRawNodes(entry.nodes);
    setRawEdges(entry.edges);
    setTruncated(entry.truncated);
    setExpandedNodeIds(new Set(expandSnapshotsRef.current.map((e) => e.nodeId)));
    setExpandState(null);
    if (selectedId && !entry.nodes.some((n) => n.id === selectedId)) {
      if (entry.nodes.some((n) => n.id === entry.nodeId)) {
        void handleSelectNode(entry.nodeId);
      } else {
        setSelectedId(null);
        setDetails(null);
      }
    }
  }, [handleSelectNode, selectedId]);

  const handleRunSearch = async () => {
    const trimmed = searchQuery.trim();
    if (!trimmed) {
      setSearchResults([]);
      setSearchStatus('empty');
      return;
    }
    setGraphError(null);
    try {
      if (isDemoSession && currentUser) {
        const results = demoSearch(loadDemoState(), currentUser.role, trimmed);
        setSearchResults(results);
        setSearchStatus(results.length > 0 ? 'results' : 'no_match');
        return;
      }
      const res = await api.search(trimmed, undefined, 30, systemFilter || undefined);
      setSearchResults(res.results);
      setSearchStatus(res.results.length > 0 ? 'results' : 'no_match');
    } catch (err) {
      setGraphError(err instanceof Error ? err.message : 'Search failed');
    }
  };

  const handlePickSearchResult = async (node: GraphNode) => {
    setInspectorTab('inspect');
    setInspectorOpen(true);
    await handleExpandNode(node.id);
  };

  const handleRunImpact = async (nodeId: string) => {
    const reqId = ++impactReqRef.current;
    setInspectorOpen(true);
    setImpactLoading(true);
    setGraphError(null);
    setAiResponse(null);
    try {
      const res =
        isDemoSession && currentUser
          ? demoImpact(loadDemoState(), currentUser.role, nodeId, impactDirection)
          : await api.impact(nodeId, impactDirection, impactDepth);
      if (reqId !== impactReqRef.current) return;
      setImpactData(res);
      setRawNodes(res.subgraph.nodes);
      setRawEdges(res.subgraph.edges);
      setTruncated(Boolean(res.truncated || res.subgraph.truncated));
      setHasMore(false);
      expandSnapshotsRef.current = [];
      setExpandedNodeIds(new Set());
      setSelectedId(nodeId);
      if (details?.node.id !== nodeId) {
        void handleSelectNode(nodeId);
      }
    } catch (err) {
      if (reqId !== impactReqRef.current) return;
      setGraphError(err instanceof Error ? err.message : 'Impact analysis failed');
    } finally {
      if (reqId === impactReqRef.current) {
        setImpactLoading(false);
      }
    }
  };

  const handleAskAi = async () => {
    if (!aiQuestion.trim()) return;
    const reqId = ++aiReqRef.current;
    setAiLoading(true);
    setInspectorOpen(true);
    setInspectorTab('ai');
    setGraphError(null);
    setImpactData(null);
    setSelectedId(null);
    setDetails(null);
    try {
      const qText = aiQuestion.trim();
      let res: AIQueryResponse;
      if (isDemoSession && currentUser) {
        const demoRes = demoAiQuery(currentUser.role, qText);
        setDemoState(demoRes.nextState);
        res = demoRes.response;
      } else {
        res = systemFilter ? await api.askAI(qText, systemFilter) : await api.askAI(qText);
      }
      if (reqId !== aiReqRef.current) return;
      setAiResponse(res);
      if (res.resolvedEntities.length > 0) {
        const primaryId = res.resolvedEntities[0].id;
        void handleSelectNode(primaryId);
      } else {
        setSelectedId(null);
        setDetails(null);
      }
      if (res.subgraph.nodes.length > 0) {
        setRawNodes(res.subgraph.nodes);
        setRawEdges(res.subgraph.edges);
        setTruncated(Boolean(res.subgraph.truncated));
        setHasMore(false);
        expandSnapshotsRef.current = [];
        setExpandedNodeIds(new Set());
      }
    } catch (err) {
      if (reqId !== aiReqRef.current) return;
      setGraphError(err instanceof Error ? err.message : 'AI query failed');
    } finally {
      if (reqId === aiReqRef.current) {
        setAiLoading(false);
      }
    }
  };

  const toggleNodeType = (type: string) => {
    setActiveNodeTypes((prev) => {
      const next = new Set(prev);
      if (next.has(type)) next.delete(type);
      else next.add(type);
      return next;
    });
  };

  const toggleRelType = (type: string) => {
    setActiveRelTypes((prev) => {
      const next = new Set(prev);
      if (next.has(type)) next.delete(type);
      else next.add(type);
      return next;
    });
  };

  const visibleNodes = useMemo(
    () => rawNodes.filter((n) => activeNodeTypes.has(n.nodeType)),
    [rawNodes, activeNodeTypes],
  );

  const visibleEdges = useMemo(() => {
    const idSet = new Set(visibleNodes.map((n) => n.id));
    return rawEdges.filter(
      (e) => activeRelTypes.has(e.type) && idSet.has(e.source) && idSet.has(e.target),
    );
  }, [rawEdges, visibleNodes, activeRelTypes]);

  const upstreamIds = useMemo(
    () => new Set(impactData?.upstream.map((u) => u.node.id) ?? []),
    [impactData],
  );
  const downstreamIds = useMemo(
    () => new Set(impactData?.downstream.map((d) => d.node.id) ?? []),
    [impactData],
  );
  const aiHighlightedIds = useMemo(
    () => new Set(aiResponse?.resolvedEntities.map((n) => n.id) ?? []),
    [aiResponse],
  );

  const canIngest = !isDemoSession && (currentUser?.role === 'operator' || currentUser?.role === 'admin');
  const canAdmin = !isDemoSession && currentUser?.role === 'admin';
  const isSuperAdmin = !isDemoSession && currentUser?.role === 'superadmin';

  const openNeo4jModal = async () => {
    if (!canAdmin) {
      setGraphError('Administrator privileges are required to inspect live Neo4j configuration.');
      return;
    }
    setNeo4jModalOpen(true);
    try {
      const info = await api.adminConnection();
      setNeo4jInfo(info);
    } catch (err) {
      setGraphError(err instanceof Error ? err.message : 'Unable to fetch Neo4j connection info');
    }
  };

  if (!authReady && !currentUser) {
    return (
      <div className="site-shell" style={{ display: 'grid', placeItems: 'center' }}>
        <div className="muted-box">Checking session...</div>
      </div>
    );
  }

  const navigateUnauthView = (next: 'landing' | 'login' | 'register') => {
    setUnauthView(next);
    try {
      const targetHash = next === 'landing' ? '#' : next === 'login' ? '#/login' : '#/signup';
      if (window.location.hash !== targetHash) {
        window.history.pushState(null, '', targetHash);
      }
    } catch {
      // Ignore restricted history APIs
    }
  };

  if (!currentUser) {
    const handleSignedIn = (user: AuthUser, welcomeNotice?: string | null) => {
      setCurrentUser(user);
      setGraphError(null);
      setWelcomeBanner(welcomeNotice ?? null);
      setAuthModalOpen(false);
      setUnauthView('landing');
      try {
        if (window.location.hash !== '#/workspace') {
          window.history.pushState(null, '', '#/workspace');
        }
      } catch {
        // Ignore restricted history APIs
      }
    };

    if (unauthView === 'notfound') {
      return (
        <div className="site-shell" style={{ display: 'grid', placeItems: 'center', padding: 24 }}>
          <div className="modal-card" style={{ maxWidth: 440, textAlign: 'center', gap: 12 }}>
            <div style={{ fontSize: 44, fontWeight: 700, letterSpacing: '-0.03em', color: 'var(--accent)' }}>404</div>
            <h1 style={{ margin: 0, fontSize: 22 }}>Page not found</h1>
            <p className="muted-text" style={{ margin: 0, fontSize: 14 }}>
              The page you requested does not exist on GraphTrace.
            </p>
            <div style={{ display: 'flex', justifyContent: 'center', gap: 10, marginTop: 6 }}>
              <button
                type="button"
                className="btn-primary-sm"
                onClick={() => {
                  try {
                    window.history.replaceState(null, '', '/');
                  } catch {
                    // ignore
                  }
                  setUnauthView('landing');
                }}
              >
                Back to Home
              </button>
            </div>
          </div>
        </div>
      );
    }

    if (unauthView !== 'landing') {
      return (
        <AuthPage
          health={health}
          theme={theme}
          initialMode={unauthView}
          demoViewerEnabled={health?.demoViewerEnabled ?? true}
          onToggleTheme={() => setTheme((prev) => (prev === 'dark' ? 'light' : 'dark'))}
          onBackToOverview={() => navigateUnauthView('landing')}
          onAuthenticated={handleSignedIn}
        />
      );
    }

    return (
      <LandingPage
        health={health}
        theme={theme}
        onToggleTheme={() => setTheme((prev) => (prev === 'dark' ? 'light' : 'dark'))}
        demoViewerEnabled={health?.demoViewerEnabled ?? true}
        onAuthenticated={handleSignedIn}
        onOpenAuthPage={(mode) => navigateUnauthView(mode)}
      />
    );
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand-block" title="GraphTrace — Knowledge Graph Explorer">
          <div className="brand-mark" aria-hidden="true">
            <svg width="16" height="16" viewBox="0 0 20 20" fill="none">
              <path d="M5 14L10 5L15 14" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" />
              <path d="M5 14H15" stroke="currentColor" strokeWidth="1.5" strokeOpacity="0.65" strokeLinecap="round" />
              <circle cx="10" cy="5" r="2.2" fill="currentColor" />
              <circle cx="5" cy="14" r="2.2" fill="currentColor" />
              <circle cx="15" cy="14" r="2.2" fill="currentColor" />
            </svg>
          </div>
          <div className="brand-title">GraphTrace</div>
        </div>

        <form
          className="topbar-ask"
          onSubmit={(e) => {
            e.preventDefault();
            void handleAskAi();
          }}
        >
          <input
            type="text"
            placeholder="Ask in plain English..."
            value={aiQuestion}
            onChange={(e) => setAiQuestion(e.target.value)}
            disabled={!currentUser}
          />
          <button
            type="button"
            className={`btn-voice-sm ${voiceListening ? 'listening' : ''}`}
            aria-label={voiceListening ? 'Stop voice input' : 'Start voice input'}
            title={voiceListening ? 'Stop listening' : 'Voice query'}
            disabled={!currentUser}
            onClick={toggleVoiceInput}
          >
            {voiceListening ? <MicOff size={14} /> : <Mic size={14} />}
          </button>
          <button
            type="submit"
            className="btn-primary-sm"
            aria-label="Ask AI"
            title="Ask AI"
            disabled={!currentUser || aiLoading || !aiQuestion.trim()}
          >
            <Sparkles size={14} /> <span>{aiLoading ? 'Asking...' : 'Ask'}</span>
          </button>
        </form>

        <div className="topbar-actions">
          <button
            type="button"
            className="icon-btn"
            aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
            title={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
            onClick={() => setTheme((prev) => (prev === 'dark' ? 'light' : 'dark'))}
          >
            {theme === 'dark' ? <Sun size={15} /> : <Moon size={15} />}
            <span>{theme === 'dark' ? 'Light' : 'Dark'}</span>
          </button>
          {isDemoSession && currentUser ? (
            <>
              <button
                type="button"
                className="status-pill ok"
                onClick={() => setDemoCollabOpen(true)}
                title="Open Demo Sandbox controls"
              >
                <Shield size={13} /> Demo Sandbox
              </button>
              {(currentUser.role === 'operator' || currentUser.role === 'admin') && (
                <button
                  type="button"
                  className="btn-secondary-sm"
                  onClick={() => setDemoUploadOpen(true)}
                  title="Try uploading up to 5 small files in the demo preview"
                >
                  <UploadCloud size={14} /> Try Upload
                </button>
              )}
              <span
                className="status-pill"
                style={{ cursor: 'default', textTransform: 'capitalize' }}
                title="Demo role is locked for this session. Exit Demo to choose a different role, or sign in to continue."
              >
                Demo: {currentUser.role}
              </span>
              <button
                type="button"
                className="btn-secondary-sm"
                onClick={() => {
                  setActiveDemoRole(null);
                  setDemoCollabOpen(false);
          setDemoUploadOpen(false);
                  setCurrentUser(null);
                  setRawNodes([]);
                  setRawEdges([]);
                  setStats(null);
                  setSelectedId(null);
                  setDetails(null);
                  setImpactData(null);
                  setAiResponse(null);
                  try {
                    window.history.replaceState(null, '', '/');
                  } catch {
                    // ignore
                  }
                  setAuthModalOpen(true);
                }}
              >
                Exit Demo
              </button>
            </>
          ) : (
            <button
              type="button"
              className={`status-pill ${health === null ? '' : health.neo4j.connected ? 'ok' : 'bad'}`}
              style={{ cursor: canAdmin ? 'pointer' : 'default' }}
              onClick={() => {
                if (canAdmin) void openNeo4jModal();
              }}
              title={
                health === null
                  ? 'Waking backend service...'
                  : canAdmin
                    ? 'Inspect live Neo4j connection & schema'
                    : 'Neo4j health status (Administrator role required for schema diagnostics)'
              }
            >
              <Database size={13} />
              {health === null ? 'Waking backend...' : health.neo4j.connected ? 'Neo4j Live' : 'Neo4j Offline'}
            </button>
          )}
          {canIngest && (
            <button type="button" className="btn-secondary-sm" onClick={() => setIngestOpen(true)}>
              <UploadCloud size={14} /> Ingest Project
            </button>
          )}
          {canAdmin && (
            <button type="button" className="btn-secondary-sm" onClick={() => setAdminModalOpen(true)}>
              <Users size={14} /> Admin
            </button>
          )}
          {!isDemoSession && currentUser && !isSuperAdmin && (
            <button type="button" className="btn-secondary-sm" onClick={() => setLiveCollabOpen(true)}>
              <Shield size={14} /> Team
            </button>
          )}
          {isSuperAdmin && (
            <button type="button" className="btn-secondary-sm" onClick={() => setOwnerOverviewOpen(true)}>
              <Shield size={14} /> Platform
            </button>
          )}
          <button
            type="button"
            className="btn-secondary-sm"
            onClick={() => setAboutModalOpen(true)}
            title="Project overview, role guide & author info"
          >
            <Info size={14} /> About
          </button>
          <button
            type="button"
            className="btn-secondary-sm"
            onClick={() => setAuthModalOpen(true)}
            title={currentUser ? `Signed in as ${currentUser.displayName} (${currentUser.role})` : 'Sign in to GraphTrace'}
          >
            <Shield size={14} />
            {currentUser ? `${currentUser.username} · ${currentUser.role}` : 'Sign In'}
          </button>
        </div>
      </header>

      {welcomeBanner && (
        <div className="info-banner" style={{ borderRadius: 0, display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
          <span>{welcomeBanner}</span>
          <button type="button" className="btn-secondary-sm" onClick={() => setWelcomeBanner(null)}>
            Dismiss
          </button>
        </div>
      )}
      {graphError && <div className="error-box" style={{ borderRadius: 0 }}>{graphError}</div>}
      {voiceError && <div className="warn-box" style={{ borderRadius: 0 }}>{voiceError}</div>}

      <div className="workspace-grid">
        <SidebarControls
          level={level}
          onLevelChange={(lvl) => {
            setImpactData(null);
            setAiResponse(null);
            setLevel(lvl);
          }}
          systemFilter={systemFilter}
          onSystemFilterChange={(sys) => {
            setClusterMapActive(false);
            setSystemFilter(sys);
          }}
          availableSystems={availableSystems}
          programFilter={programFilter}
          onProgramFilterChange={(prog) => {
            setClusterMapActive(false);
            setProgramFilter(prog);
          }}
          searchQuery={searchQuery}
          onSearchQueryChange={(q) => {
            setSearchQuery(q);
            if (!q.trim()) setSearchStatus('idle');
          }}
          onRunSearch={() => void handleRunSearch()}
          searchResults={searchResults}
          searchStatus={searchStatus}
          onPickSearchResult={(n) => void handlePickSearchResult(n)}
          activeNodeTypes={activeNodeTypes}
          onToggleNodeType={toggleNodeType}
          activeRelTypes={activeRelTypes}
          onToggleRelType={toggleRelType}
          stats={stats}
          theme={theme}
        />

        <main className={`center-stage${groupMode !== 'none' && serverGroups.length > 0 ? ' has-cluster-strip' : ''}`}>
          <GraphCanvas
            nodes={visibleNodes}
            edges={visibleEdges}
            selectedId={selectedId}
            upstreamIds={upstreamIds}
            downstreamIds={downstreamIds}
            highlightedIds={aiHighlightedIds}
            layoutMode={layoutMode}
            groupMode={groupMode}
            theme={theme}
            totalDbNodes={stats?.totalNodes}
            levelLabel={level}
            offset={pageOffset}
            hasMore={hasMore}
            serverGroups={serverGroups}
            activeClusterKey={groupMode === 'system' ? systemFilter : groupMode === 'program' ? programFilter : ''}
            clusterMapActive={clusterMapActive}
            expandHasMore={Boolean(selectedId && expandState?.nodeId === selectedId && expandState.hasMore)}
            canCollapseSelected={expandedNodeIds.size > 0}
            onPrevPage={() => {
              const step = level === 'variable' ? 80 : 140;
              const prevCursor = cursorStack.length > 0 ? cursorStack[cursorStack.length - 1] : null;
              setCursorStack((prev) => prev.slice(0, -1));
              void loadOverview(level, programFilter, Math.max(0, pageOffset - step), systemFilter, prevCursor);
            }}
            onNextPage={() => {
              const step = level === 'variable' ? 80 : 140;
              setCursorStack((prev) => [...prev, currentCursor]);
              void loadOverview(level, programFilter, pageOffset + step, systemFilter, nextCursor);
            }}
            onLayoutChange={setLayoutMode}
            onGroupChange={(mode) => {
              setClusterMapActive(false);
              setGroupMode(mode);
            }}
            onSelectCluster={(key) => {
              setClusterMapActive(false);
              if (groupMode === 'system') {
                setSystemFilter(key);
              } else if (groupMode === 'program') {
                setProgramFilter(key);
              }
            }}
            onToggleClusterMap={() => void handleToggleClusterMap()}
            onSelectNode={(id) => {
              setInspectorOpen(true);
              setInspectorTab('inspect');
              void handleSelectNode(id);
            }}
            onClearSelection={() => {
              detailsReqRef.current += 1;
              setSelectedId(null);
              setDetails(null);
              setImpactData(null);
            }}
            onExpandNode={(id) => void handleExpandNode(id, 0, null)}
            onExpandMore={() => {
              if (selectedId && expandState?.nodeId === selectedId && expandState.hasMore) {
                void handleExpandNode(selectedId, expandState.nextOffset, expandState.nextCursor ?? null);
              }
            }}
            onCollapseExpanded={handleCollapseExpanded}
            onResetView={() => {
              detailsReqRef.current += 1;
              impactReqRef.current += 1;
              aiReqRef.current += 1;
              setImpactLoading(false);
              setAiLoading(false);
              setDetailsLoading(false);
              setImpactData(null);
              setAiResponse(null);
              setSelectedId(null);
              setDetails(null);
              setSearchQuery('');
              setSearchResults([]);
              setSearchStatus('idle');
              setSystemFilter('');
              setProgramFilter('');
              setGroupMode('none');
              setServerGroups([]);
              setClusterMapActive(false);
              setExpandState(null);
              expandSnapshotsRef.current = [];
              setExpandedNodeIds(new Set());
              setInspectorOpen(false);
              setLayoutMode('fcose');
              setActiveNodeTypes(new Set(DEFAULT_NODE_TYPES));
              setActiveRelTypes(new Set(DEFAULT_REL_TYPES));
              setLevel('system');
              void loadOverview('system', '', 0, '');
            }}
            truncated={truncated}
          />

          {!graphLoading && stats?.isEmpty && !inspectorOpen && (
            <div className="empty-overlay">
              <div className="empty-card">
                <h3>Knowledge Graph Is Empty</h3>
                <p className="muted-text">
                  {canIngest
                    ? 'Ingest a GitHub repository, ZIP archive, local project folder, source/SQL files, or MariaDB schema to build the live Neo4j graph.'
                    : 'Your current viewer role is read-only. Ask an Operator or Administrator to ingest source repositories.'}
                </p>
                {canIngest && (
                  <div className="action-row" style={{ justifyContent: 'center', marginTop: 12 }}>
                    <button type="button" className="btn-primary-sm" onClick={() => setIngestOpen(true)}>
                      Ingest Project
                    </button>
                  </div>
                )}
              </div>
            </div>
          )}

          {graphLoading && (
            <div className="empty-overlay">
              <div className="empty-card">Loading knowledge graph from Neo4j...</div>
            </div>
          )}

          {!inspectorOpen && currentUser && (
            <div className="inspector-launcher" role="toolbar" aria-label="Inspector popup tabs">
              <button
                type="button"
                className="tab-btn"
                title="Open node details"
                onClick={() => {
                  setInspectorTab('inspect');
                  setInspectorOpen(true);
                }}
              >
                <Info size={13} /> <span>Details</span>
              </button>
              <button
                type="button"
                className="tab-btn"
                title="Open dependency impact"
                onClick={() => {
                  setInspectorTab('impact');
                  setInspectorOpen(true);
                }}
              >
                <Activity size={13} /> <span>Impact</span>
              </button>
              <button
                type="button"
                className="tab-btn"
                aria-label="AI Insights"
                title="AI Insights & grounded queries"
                onClick={() => {
                  setInspectorTab('ai');
                  setInspectorOpen(true);
                }}
              >
                <Bot size={13} /> <span>Ask</span>
              </button>
            </div>
          )}

          {inspectorOpen && (
            <RightInspector
              activeTab={inspectorTab}
              onTabChange={(tab) => {
                setInspectorOpen(true);
                setInspectorTab(tab);
              }}
              details={details}
              detailsLoading={detailsLoading}
              onNavigateNode={(id) => {
                setInspectorOpen(true);
                setInspectorTab('inspect');
                if (rawNodes.some((n) => n.id === id)) {
                  void handleSelectNode(id);
                } else {
                  void handleExpandNode(id);
                }
              }}
              onExpandNode={(id) => void handleExpandNode(id)}
              impactDirection={impactDirection}
              impactDepth={impactDepth}
              onImpactDirectionChange={setImpactDirection}
              onImpactDepthChange={setImpactDepth}
              onRunImpact={(id) => {
                setInspectorOpen(true);
                void handleRunImpact(id);
              }}
              impactData={impactData}
              impactLoading={impactLoading}
              aiQuestion={aiQuestion}
              onAiQuestionChange={setAiQuestion}
              onAskAi={() => void handleAskAi()}
              aiResponse={aiResponse}
              aiLoading={aiLoading}
              stats={stats}
              availablePrograms={availablePrograms}
              systemFilter={systemFilter}
              voiceListening={voiceListening}
              onToggleVoice={toggleVoiceInput}
              onClose={() => setInspectorOpen(false)}
            />
          )}
        </main>
      </div>

      <IngestModal
        open={ingestOpen && canIngest}
        onClose={() => setIngestOpen(false)}
        onIngestComplete={() => {
          void refreshMetadata();
          void loadOverview(level, programFilter);
        }}
      />

      <Neo4jStatusModal
        open={neo4jModalOpen && canAdmin}
        info={neo4jInfo}
        onClose={() => setNeo4jModalOpen(false)}
        onRefresh={() => void openNeo4jModal()}
      />

      <AuthModal
        open={authModalOpen}
        user={currentUser}
        demoViewerEnabled={Boolean(health?.demoViewerEnabled)}
        onClose={() => setAuthModalOpen(false)}
        onAuthenticated={(user) => {
          setCurrentUser(user);
          setGraphError(null);
          setAuthModalOpen(false);
        }}
        onSignedOut={() => {
          setCurrentUser(null);
          setRawNodes([]);
          setRawEdges([]);
          setStats(null);
          setSelectedId(null);
          setDetails(null);
          setImpactData(null);
          setAiResponse(null);
          setIngestOpen(false);
          setAdminModalOpen(false);
          setNeo4jModalOpen(false);
          setAuthModalOpen(true);
        }}
      />

      {currentUser && (
        <AdminModal
          open={adminModalOpen && canAdmin}
          currentUsername={currentUser.username}
          onClose={() => setAdminModalOpen(false)}
        />
      )}

      <AboutTeamModal open={aboutModalOpen} onClose={() => setAboutModalOpen(false)} />

      {!isDemoSession && currentUser && !isSuperAdmin && (
        <LiveCollabModal
          open={liveCollabOpen}
          role={currentUser.role}
          selectedNode={
            details?.node
              ? {
                  id: details.node.id,
                  label: details.node.label,
                  projectName: String(details.node.properties.projectName ?? ''),
                }
              : null
          }
          onClose={() => setLiveCollabOpen(false)}
        />
      )}

      {isSuperAdmin && (
        <OwnerOverviewModal open={ownerOverviewOpen} onClose={() => setOwnerOverviewOpen(false)} />
      )}

      {isDemoSession && currentUser && (
        <>
          <DemoCollabModal
            open={demoCollabOpen}
            role={currentUser.role}
            state={demoState}
            onStateChange={(next) => {
              setDemoState(next);
              void refreshMetadata();
              void loadOverview(level, programFilter, 0, systemFilter, null);
            }}
            onReset={() => {
              const fresh = resetDemoState();
              setDemoState(fresh);
              setSelectedId(null);
              setDetails(null);
              setImpactData(null);
              setAiResponse(null);
              void refreshMetadata();
              void loadOverview(level, programFilter, 0, systemFilter, null);
            }}
            onSignInContinue={() => {
              setActiveDemoRole(null);
              setDemoCollabOpen(false);
              setDemoUploadOpen(false);
              setCurrentUser(null);
              setRawNodes([]);
              setRawEdges([]);
              setStats(null);
              setSelectedId(null);
              setDetails(null);
              setImpactData(null);
              setAiResponse(null);
              try {
                window.history.replaceState(null, '', '/');
              } catch {
                // ignore
              }
              setAuthModalOpen(true);
            }}
            onClose={() => setDemoCollabOpen(false)}
          />
          <DemoUploadModal
            open={demoUploadOpen}
            role={currentUser.role}
            state={demoState}
            onStateChange={(next) => {
              setDemoState(next);
              void refreshMetadata();
              void loadOverview(level, programFilter, 0, systemFilter, null);
            }}
            onSignInContinue={() => {
              setActiveDemoRole(null);
              setDemoCollabOpen(false);
              setDemoUploadOpen(false);
              setCurrentUser(null);
              setRawNodes([]);
              setRawEdges([]);
              setStats(null);
              setSelectedId(null);
              setDetails(null);
              setImpactData(null);
              setAiResponse(null);
              try {
                window.history.replaceState(null, '', '/');
              } catch {
                // ignore
              }
              setAuthModalOpen(true);
            }}
            onClose={() => setDemoUploadOpen(false)}
          />
        </>
      )}
    </div>
  );
}
