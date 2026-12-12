import { useCallback, useEffect, useMemo, useState } from 'react';
import { Database, Sparkles, UploadCloud } from 'lucide-react';
import { api } from './api/client';
import { GraphCanvas, type GroupMode, type LayoutMode } from './components/GraphCanvas';
import { IngestModal } from './components/IngestModal';
import { Neo4jStatusModal } from './components/Neo4jStatusModal';
import { RightInspector, type InspectorTab } from './components/RightInspector';
import { SidebarControls } from './components/SidebarControls';
import type {
  AIQueryResponse,
  AbstractionLevel,
  GraphEdge,
  GraphNode,
  GraphStats,
  HealthResponse,
  ImpactResponse,
  Neo4jConnectionInfo,
  NodeDetails,
} from './types/graph';

const DEFAULT_NODE_TYPES = [
  'Enterprise',
  'System',
  'Program',
  'Section',
  'Paragraph',
  'File',
  'BusinessRule',
  'Variable',
];

const DEFAULT_REL_TYPES = [
  'HAS_SYSTEM',
  'CONTAINS_PROGRAM',
  'DEFINES',
  'CHILD_OF',
  'CALLS',
  'PERFORMS',
  'READS',
  'WRITES',
  'USES',
  'APPLIES',
];

export default function App() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [stats, setStats] = useState<GraphStats | null>(null);
  const [level, setLevel] = useState<AbstractionLevel>('system');
  const [programFilter, setProgramFilter] = useState('');
  const [availablePrograms, setAvailablePrograms] = useState<string[]>([]);
  const [layoutMode, setLayoutMode] = useState<LayoutMode>('dagre');
  const [groupMode, setGroupMode] = useState<GroupMode>('none');
  const [neo4jModalOpen, setNeo4jModalOpen] = useState(false);
  const [neo4jInfo, setNeo4jInfo] = useState<Neo4jConnectionInfo | null>(null);

  const [rawNodes, setRawNodes] = useState<GraphNode[]>([]);
  const [rawEdges, setRawEdges] = useState<GraphEdge[]>([]);
  const [truncated, setTruncated] = useState(false);
  const [graphLoading, setGraphLoading] = useState(false);
  const [graphError, setGraphError] = useState<string | null>(null);

  const [activeNodeTypes, setActiveNodeTypes] = useState<Set<string>>(() => new Set(DEFAULT_NODE_TYPES));
  const [activeRelTypes, setActiveRelTypes] = useState<Set<string>>(() => new Set(DEFAULT_REL_TYPES));

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [details, setDetails] = useState<NodeDetails | null>(null);
  const [detailsLoading, setDetailsLoading] = useState(false);

  const [searchQuery, setSearchQuery] = useState('');
  const [searchResults, setSearchResults] = useState<GraphNode[]>([]);

  const [inspectorTab, setInspectorTab] = useState<InspectorTab>('inspect');
  const [ingestOpen, setIngestOpen] = useState(false);

  const [impactDirection, setImpactDirection] = useState<'upstream' | 'downstream' | 'both'>('both');
  const [impactDepth, setImpactDepth] = useState(4);
  const [impactData, setImpactData] = useState<ImpactResponse | null>(null);
  const [impactLoading, setImpactLoading] = useState(false);

  const [aiQuestion, setAiQuestion] = useState('');
  const [aiResponse, setAiResponse] = useState<AIQueryResponse | null>(null);
  const [aiLoading, setAiLoading] = useState(false);

  const refreshMetadata = useCallback(async () => {
    try {
      const [h, s, progs] = await Promise.all([
        api.health(),
        api.stats(),
        api.overview('program', 100),
      ]);
      setHealth(h);
      setStats(s);
      const progNames = Array.from(
        new Set(
          progs.nodes
            .filter((n) => n.nodeType === 'Program')
            .map((n) => String(n.properties.programId || n.label)),
        ),
      ).sort();
      setAvailablePrograms(progNames);
    } catch (err) {
      setGraphError(err instanceof Error ? err.message : 'Unable to reach CogniVex backend');
    }
  }, []);

  const loadOverview = useCallback(
    async (targetLevel: AbstractionLevel, prog: string) => {
      setGraphLoading(true);
      setGraphError(null);
      setImpactData(null);
      try {
        const res = await api.overview(targetLevel, 140, prog || undefined);
        setRawNodes(res.nodes);
        setRawEdges(res.edges);
        setTruncated(Boolean(res.truncated));
      } catch (err) {
        setGraphError(err instanceof Error ? err.message : 'Failed to load graph');
      } finally {
        setGraphLoading(false);
      }
    },
    [],
  );

  useEffect(() => {
    void refreshMetadata();
  }, [refreshMetadata]);

  useEffect(() => {
    void loadOverview(level, programFilter);
  }, [level, programFilter, loadOverview]);

  const handleSelectNode = useCallback(async (nodeId: string) => {
    setSelectedId(nodeId);
    setDetailsLoading(true);
    try {
      const det = await api.nodeDetails(nodeId);
      setDetails(det);
    } catch (err) {
      setGraphError(err instanceof Error ? err.message : 'Failed to load node details');
    } finally {
      setDetailsLoading(false);
    }
  }, []);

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
    async (nodeId: string) => {
      setGraphError(null);
      try {
        const sub = await api.expand(nodeId, 50);
        mergeSubgraph(sub.nodes, sub.edges);
        await handleSelectNode(nodeId);
      } catch (err) {
        setGraphError(err instanceof Error ? err.message : 'Failed to expand node');
      }
    },
    [handleSelectNode, mergeSubgraph],
  );

  const handleRunSearch = async () => {
    if (!searchQuery.trim()) {
      setSearchResults([]);
      return;
    }
    try {
      const res = await api.search(searchQuery.trim());
      setSearchResults(res.results);
    } catch (err) {
      setGraphError(err instanceof Error ? err.message : 'Search failed');
    }
  };

  const handlePickSearchResult = async (node: GraphNode) => {
    setInspectorTab('inspect');
    await handleExpandNode(node.id);
  };

  const handleRunImpact = async (nodeId: string) => {
    setImpactLoading(true);
    setGraphError(null);
    setAiResponse(null);
    try {
      const res = await api.impact(nodeId, impactDirection, impactDepth);
      setImpactData(res);
      setRawNodes(res.subgraph.nodes);
      setRawEdges(res.subgraph.edges);
      setTruncated(Boolean(res.subgraph.truncated));
      setSelectedId(nodeId);
    } catch (err) {
      setGraphError(err instanceof Error ? err.message : 'Impact analysis failed');
    } finally {
      setImpactLoading(false);
    }
  };

  const handleAskAi = async () => {
    if (!aiQuestion.trim()) return;
    setAiLoading(true);
    setInspectorTab('ai');
    setGraphError(null);
    setImpactData(null);
    setSelectedId(null);
    try {
      const res = await api.askAI(aiQuestion.trim());
      setAiResponse(res);
      if (res.resolvedEntities.length > 0) {
        setSelectedId(res.resolvedEntities[0].id);
      }
      if (res.subgraph.nodes.length > 0) {
        setRawNodes(res.subgraph.nodes);
        setRawEdges(res.subgraph.edges);
        setTruncated(Boolean(res.subgraph.truncated));
      }
    } catch (err) {
      setGraphError(err instanceof Error ? err.message : 'AI query failed');
    } finally {
      setAiLoading(false);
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

  const handleQuickIngestSamples = async () => {
    setGraphLoading(true);
    try {
      await api.ingestSamples();
      await refreshMetadata();
      await loadOverview(level, programFilter);
    } catch (err) {
      setGraphError(err instanceof Error ? err.message : 'Sample ingestion failed');
    } finally {
      setGraphLoading(false);
    }
  };

  const openNeo4jModal = async () => {
    setNeo4jModalOpen(true);
    try {
      const info = await api.connection();
      setNeo4jInfo(info);
    } catch (err) {
      setGraphError(err instanceof Error ? err.message : 'Unable to fetch Neo4j connection info');
    }
  };

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand-block">
          <div className="brand-mark">CX</div>
          <div>
            <div className="brand-title">CogniVex</div>
            <div className="brand-sub">Enterprise Knowledge Graph Explorer</div>
          </div>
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
            placeholder="Ask in plain English: Which programs depend on AUDITLOG?"
            value={aiQuestion}
            onChange={(e) => setAiQuestion(e.target.value)}
          />
          <button type="submit" className="btn-primary-sm" disabled={aiLoading || !aiQuestion.trim()}>
            <Sparkles size={14} /> {aiLoading ? 'Asking...' : 'Ask AI'}
          </button>
        </form>

        <div className="topbar-actions">
          <button
            type="button"
            className={`status-pill ${health?.neo4j.connected ? 'ok' : 'bad'}`}
            style={{ cursor: 'pointer' }}
            onClick={() => void openNeo4jModal()}
            title="Inspect live Neo4j connection & schema"
          >
            <Database size={13} />
            {health?.neo4j.connected ? 'Neo4j Live' : 'Neo4j Offline'}
          </button>
          <button type="button" className="btn-secondary-sm" onClick={() => setIngestOpen(true)}>
            <UploadCloud size={14} /> Ingest COBOL
          </button>
        </div>
      </header>

      {graphError && <div className="error-box" style={{ borderRadius: 0 }}>{graphError}</div>}

      <div className="workspace-grid">
        <SidebarControls
          level={level}
          onLevelChange={(lvl) => {
            setImpactData(null);
            setAiResponse(null);
            setLevel(lvl);
          }}
          programFilter={programFilter}
          onProgramFilterChange={setProgramFilter}
          availablePrograms={availablePrograms}
          searchQuery={searchQuery}
          onSearchQueryChange={setSearchQuery}
          onRunSearch={() => void handleRunSearch()}
          searchResults={searchResults}
          onPickSearchResult={(n) => void handlePickSearchResult(n)}
          activeNodeTypes={activeNodeTypes}
          onToggleNodeType={toggleNodeType}
          activeRelTypes={activeRelTypes}
          onToggleRelType={toggleRelType}
          stats={stats}
        />

        <main className="center-stage">
          <GraphCanvas
            nodes={visibleNodes}
            edges={visibleEdges}
            selectedId={selectedId}
            upstreamIds={upstreamIds}
            downstreamIds={downstreamIds}
            highlightedIds={aiHighlightedIds}
            layoutMode={layoutMode}
            groupMode={groupMode}
            onLayoutChange={setLayoutMode}
            onGroupChange={setGroupMode}
            onSelectNode={(id) => {
              setInspectorTab('inspect');
              void handleSelectNode(id);
            }}
            onExpandNode={(id) => void handleExpandNode(id)}
            onResetView={() => {
              setImpactData(null);
              setAiResponse(null);
              void loadOverview(level, programFilter);
            }}
            truncated={truncated}
          />

          {!graphLoading && stats?.isEmpty && (
            <div className="empty-overlay">
              <div className="empty-card">
                <h3>Knowledge Graph Is Empty</h3>
                <p className="muted-text">
                  Ingest the bundled Enterprise Banking COBOL samples or upload your own .cbl/.cob/.cpy files to build the live Neo4j graph.
                </p>
                <div className="action-row" style={{ justifyContent: 'center', marginTop: 12 }}>
                  <button type="button" className="btn-primary-sm" onClick={() => void handleQuickIngestSamples()}>
                    Ingest Bundled COBOL Samples
                  </button>
                  <button type="button" className="btn-secondary-sm" onClick={() => setIngestOpen(true)}>
                    Upload Custom Files
                  </button>
                </div>
              </div>
            </div>
          )}

          {graphLoading && (
            <div className="empty-overlay">
              <div className="empty-card">Loading knowledge graph from Neo4j...</div>
            </div>
          )}
        </main>

        <RightInspector
          activeTab={inspectorTab}
          onTabChange={setInspectorTab}
          details={details}
          detailsLoading={detailsLoading}
          onNavigateNode={(id) => {
            setInspectorTab('inspect');
            void handleExpandNode(id);
          }}
          onExpandNode={(id) => void handleExpandNode(id)}
          impactDirection={impactDirection}
          impactDepth={impactDepth}
          onImpactDirectionChange={setImpactDirection}
          onImpactDepthChange={setImpactDepth}
          onRunImpact={(id) => void handleRunImpact(id)}
          impactData={impactData}
          impactLoading={impactLoading}
          aiQuestion={aiQuestion}
          onAiQuestionChange={setAiQuestion}
          onAskAi={() => void handleAskAi()}
          aiResponse={aiResponse}
          aiLoading={aiLoading}
        />
      </div>

      <IngestModal
        open={ingestOpen}
        onClose={() => setIngestOpen(false)}
        onIngestComplete={() => {
          void refreshMetadata();
          void loadOverview(level, programFilter);
        }}
      />

      <Neo4jStatusModal
        open={neo4jModalOpen}
        info={neo4jInfo}
        onClose={() => setNeo4jModalOpen(false)}
        onRefresh={() => void openNeo4jModal()}
      />
    </div>
  );
}
