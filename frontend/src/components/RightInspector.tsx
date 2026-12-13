import { useMemo } from 'react';
import { Activity, Bot, FileCode2, GitFork, Info, Mic, MicOff, Sparkles, X } from 'lucide-react';
import type { AIQueryResponse, GraphStats, ImpactResponse, NodeDetails } from '../types/graph';

export type InspectorTab = 'inspect' | 'impact' | 'ai';

interface RightInspectorProps {
  activeTab: InspectorTab;
  onTabChange: (tab: InspectorTab) => void;
  details: NodeDetails | null;
  detailsLoading: boolean;
  onNavigateNode: (nodeId: string) => void;
  onExpandNode: (nodeId: string) => void;
  impactDirection: 'upstream' | 'downstream' | 'both';
  impactDepth: number;
  onImpactDirectionChange: (dir: 'upstream' | 'downstream' | 'both') => void;
  onImpactDepthChange: (depth: number) => void;
  onRunImpact: (nodeId: string) => void;
  impactData: ImpactResponse | null;
  impactLoading: boolean;
  aiQuestion: string;
  onAiQuestionChange: (q: string) => void;
  onAskAi: () => void;
  aiResponse: AIQueryResponse | null;
  aiLoading: boolean;
  stats?: GraphStats | null;
  availablePrograms?: string[];
  systemFilter?: string;
  voiceListening?: boolean;
  onToggleVoice?: () => void;
  onClose?: () => void;
}

export function RightInspector({
  activeTab,
  onTabChange,
  details,
  detailsLoading,
  onNavigateNode,
  onExpandNode,
  impactDirection,
  impactDepth,
  onImpactDirectionChange,
  onImpactDepthChange,
  onRunImpact,
  impactData,
  impactLoading,
  aiQuestion,
  onAiQuestionChange,
  onAskAi,
  aiResponse,
  aiLoading,
  stats = null,
  availablePrograms = [],
  systemFilter = '',
  voiceListening = false,
  onToggleVoice,
  onClose,
}: RightInspectorProps) {
  const node = details?.node;
  const props = node?.properties ?? {};

  const dynamicPrompts = useMemo(() => {
    const prompts: string[] = [];
    const counts = stats?.nodesByType ?? {};
    const primaryProg = availablePrograms[0];
    const secondaryProg = availablePrograms[1] ?? primaryProg;
    const scopeName = systemFilter || 'the active project';

    if (node && node.label) {
      prompts.push(`What is affected if ${node.label} changes?`);
    }
    if ((counts.Program ?? 0) > 0 && primaryProg) {
      prompts.push(`Which programs depend on ${primaryProg}?`);
      if ((counts.BusinessRule ?? 0) > 0 && secondaryProg) {
        prompts.push(`Which business rules apply in ${secondaryProg}?`);
      }
    }
    if ((counts.Table ?? 0) > 0 || (counts.View ?? 0) > 0) {
      prompts.push(`Which tables or views exist in ${scopeName}?`);
    }
    if ((counts.Module ?? 0) > 0 || (counts.Endpoint ?? 0) > 0) {
      prompts.push(`Which modules or endpoints exist in ${scopeName}?`);
    }
    if ((counts.File ?? 0) > 0 && prompts.length < 4) {
      prompts.push(`What systems and files exist in ${scopeName}?`);
    }
    if (prompts.length === 0) {
      prompts.push(
        'What systems exist in the knowledge graph?',
        'Which programs depend on AUDITLOG?',
        'Which business rules apply in RATECALC?',
        'What tables are in the database schema?',
      );
    }
    return Array.from(new Set(prompts)).slice(0, 4);
  }, [availablePrograms, node, stats, systemFilter]);

  return (
    <aside className="inspector-rail inspector-popover">
      <div className="inspector-popover-head">
        <div className="tab-bar">
          <button
            type="button"
            title="Node details & source provenance"
            className={`tab-btn ${activeTab === 'inspect' ? 'active' : ''}`}
            onClick={() => onTabChange('inspect')}
          >
            <Info size={13} /> <span>Details</span>
          </button>
          <button
            type="button"
            title="Upstream & downstream change impact"
            className={`tab-btn ${activeTab === 'impact' ? 'active' : ''}`}
            onClick={() => onTabChange('impact')}
          >
            <Activity size={13} /> <span>Impact</span>
          </button>
          <button
            type="button"
            aria-label="AI Insights"
            title="AI Insights & grounded graph queries"
            className={`tab-btn ${activeTab === 'ai' ? 'active' : ''}`}
            onClick={() => onTabChange('ai')}
          >
            <Bot size={13} /> <span>Ask</span>
          </button>
        </div>
        {onClose && (
          <button
            type="button"
            className="hud-icon-btn"
            aria-label="Close inspector"
            title="Close panel"
            onClick={onClose}
          >
            <X size={14} />
          </button>
        )}
      </div>

      <div className="inspector-body">
        {activeTab === 'inspect' && (
          <>
            {detailsLoading && <div className="muted-box">Loading entity details from Neo4j...</div>}
            {!detailsLoading && !node && (
              <div className="muted-box">
                Click any node on the canvas to inspect metadata and provenance.
              </div>
            )}
            {!detailsLoading && node && details && (
              <div className="stack-md">
                <div className="entity-header">
                  <span className="badge-type">{node.nodeType}</span>
                  <h3>{node.label}</h3>
                  {typeof props.cobolKind === 'string' && (
                    <div
                      className="semantic-note"
                      title="COBOL execution unit (distinct from a conventional function)"
                    >
                      COBOL Execution Unit · {props.cobolKind}
                    </div>
                  )}
                </div>

                <div className="action-row">
                  <button type="button" className="btn-secondary-sm" onClick={() => onExpandNode(node.id)}>
                    <GitFork size={14} /> Expand Neighbors
                  </button>
                  <button
                    type="button"
                    className="btn-primary-sm"
                    onClick={() => {
                      onTabChange('impact');
                      onRunImpact(node.id);
                    }}
                  >
                    <Activity size={14} /> Analyze Impact
                  </button>
                </div>

                <div className="kv-card">
                  <div className="kv-title">Source Provenance</div>
                  <div className="kv-grid">
                    <span>Source File</span>
                    <strong>{String(props.sourceFile ?? 'N/A')}</strong>
                    <span>Lines</span>
                    <strong>
                      {props.startLine
                        ? `${props.startLine}${props.endLine && props.endLine !== props.startLine ? `–${props.endLine}` : ''}${
                            props.expandedStartLine && props.expandedStartLine !== props.startLine
                              ? ` (expanded ${props.expandedStartLine})`
                              : ''
                          }`
                        : props.expandedStartLine
                          ? `Unavailable in original (expanded ${props.expandedStartLine})`
                          : props.lineCount
                            ? `1–${props.lineCount} (${props.lineCount} lines)`
                            : 'N/A'}
                    </strong>
                    <span>Parser</span>
                    <strong>{String(props.extractionMethod ?? 'Neo4j Graph')}</strong>
                    <span>Status</span>
                    <strong>
                      {String(props.resolutionStatus ?? props.validationStatus ?? 'validated')}
                      {props.provenanceStatus ? ` (${String(props.provenanceStatus)})` : ''}
                    </strong>
                    {Boolean(props.picture) && (
                      <>
                        <span>PIC Clause</span>
                        <strong>{String(props.picture)}</strong>
                      </>
                    )}
                    {Boolean(props.storageSection) && (
                      <>
                        <span>Storage</span>
                        <strong>{String(props.storageSection)}</strong>
                      </>
                    )}
                  </div>
                </div>

                {(node.nodeType === 'Column' || props.dataType !== undefined || props.nullable !== undefined) && (
                  <div className="kv-card" data-testid="column-metadata-card">
                    <div className="kv-title">Column Metadata</div>
                    <div className="kv-grid">
                      <span>Data Type</span>
                      <strong>{props.dataType ? String(props.dataType) : 'N/A'}</strong>
                      <span>Nullability</span>
                      <strong>
                        {props.nullable === false
                          ? 'NOT NULL'
                          : props.nullable === true
                            ? 'NULLABLE'
                            : 'Unknown'}
                      </strong>
                      <span>Primary Key</span>
                      <strong>{props.isPrimaryKey ? 'Yes (PRIMARY KEY)' : 'No'}</strong>
                      <span>Owning Table</span>
                      <strong>
                        {String(
                          props.qualifiedTable ||
                            (props.schemaName && props.tableName
                              ? `${props.schemaName}.${props.tableName}`
                              : props.tableName ?? 'N/A'),
                        )}
                      </strong>
                      {props.isUnique !== undefined && (
                        <>
                          <span>Unique</span>
                          <strong>{props.isUnique ? 'Yes' : 'No'}</strong>
                        </>
                      )}
                      {props.isAutoIncrement !== undefined && Boolean(props.isAutoIncrement) && (
                        <>
                          <span>Auto Increment</span>
                          <strong>Yes</strong>
                        </>
                      )}
                      {props.defaultValue !== undefined && props.defaultValue !== null && (
                        <>
                          <span>Default</span>
                          <strong>{String(props.defaultValue)}</strong>
                        </>
                      )}
                    </div>
                  </div>
                )}

                {details.sourceSnippet && (
                  <div className="kv-card">
                    <div className="kv-title">
                      <FileCode2 size={14} /> Source Evidence ({details.sourceSnippet.file})
                    </div>
                    <pre className="code-snippet">
                      {details.sourceSnippet.lines.map((l) => `${String(l.line).padStart(4, ' ')} | ${l.text}`).join('\n')}
                    </pre>
                  </div>
                )}

                <div className="kv-card">
                  <div className="kv-title">Outgoing ({details.outgoing.length})</div>
                  {details.outgoing.length === 0 ? (
                    <div className="muted-text">No outgoing relationships.</div>
                  ) : (
                    <ul className="rel-list">
                      {details.outgoing.map((r, i) => (
                        <li key={`${r.relType}-${r.node.id}-${i}`}>
                          <button type="button" onClick={() => onNavigateNode(r.node.id)}>
                            <span className="rel-pill">{r.relType}</span>
                            <span className="truncate">{r.node.label}</span>
                            <span className="muted-tag">{r.node.nodeType}</span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                <div className="kv-card">
                  <div className="kv-title">Incoming ({details.incoming.length})</div>
                  {details.incoming.length === 0 ? (
                    <div className="muted-text">No incoming relationships.</div>
                  ) : (
                    <ul className="rel-list">
                      {details.incoming.map((r, i) => (
                        <li key={`${r.relType}-${r.node.id}-${i}`}>
                          <button type="button" onClick={() => onNavigateNode(r.node.id)}>
                            <span className="rel-pill in">{r.relType}</span>
                            <span className="truncate">{r.node.label}</span>
                            <span className="muted-tag">{r.node.nodeType}</span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            )}
          </>
        )}

        {activeTab === 'impact' && (
          <div className="stack-md">
            <div className="kv-card">
              <div className="kv-title">Dependency & Change Impact</div>
              <div className="impact-controls">
                <label className="field-label">Direction</label>
                <select
                  className="select-full"
                  value={impactDirection}
                  onChange={(e) =>
                    onImpactDirectionChange(e.target.value as 'upstream' | 'downstream' | 'both')
                  }
                >
                  <option value="both">Both Upstream & Downstream</option>
                  <option value="upstream">Upstream (What feeds / calls this)</option>
                  <option value="downstream">Downstream (What this impacts)</option>
                </select>
                <label className="field-label" style={{ marginTop: 8 }}>
                  Max Traversal Depth ({impactDepth} hops)
                </label>
                <input
                  type="range"
                  min={1}
                  max={5}
                  value={impactDepth}
                  onChange={(e) => onImpactDepthChange(Number(e.target.value))}
                />
                <button
                  type="button"
                  className="btn-primary-sm"
                  disabled={!node || impactLoading}
                  onClick={() => node && onRunImpact(node.id)}
                  style={{ marginTop: 8 }}
                >
                  {impactLoading ? 'Analyzing...' : node ? `Run Impact on ${node.label}` : 'Select a Node First'}
                </button>
              </div>
            </div>

            {impactData && (
              <>
                <div className="impact-summary-grid">
                  <div className="stat-box">
                    <span className="stat-num">{impactData.directCount}</span>
                    <span className="stat-lbl">Direct (1 hop)</span>
                  </div>
                  <div className="stat-box">
                    <span className="stat-num">{impactData.indirectCount}</span>
                    <span className="stat-lbl">Indirect (2+ hops)</span>
                  </div>
                </div>

                {impactData.cycleDetected && (
                  <div className="warn-box">
                    Cycle detected in static graph paths — traversal terminated safely without infinite recursion.
                  </div>
                )}

                {impactData.truncated && (
                  <div className="warn-box" data-testid="impact-truncated-banner">
                    Results were bounded by traversal depth or node limits (partial impact subgraph shown).
                  </div>
                )}

                <div className="kv-card">
                  <div className="kv-title">Upstream Dependents ({impactData.upstream.length})</div>
                  {impactData.upstream.length === 0 ? (
                    <div className="muted-text">None found within depth limit.</div>
                  ) : (
                    <ul className="rel-list">
                      {impactData.upstream.map((item) => (
                        <li key={`up-${item.node.id}`}>
                          <button type="button" onClick={() => onNavigateNode(item.node.id)}>
                            <span className={`rel-pill ${item.impactKind === 'direct' ? 'direct' : 'indirect'}`}>
                              {item.impactKind} ({item.distance}h)
                            </span>
                            <span className="truncate">{item.node.label}</span>
                            <span className="muted-tag">{item.node.nodeType}</span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                <div className="kv-card">
                  <div className="kv-title">Downstream Impacted ({impactData.downstream.length})</div>
                  {impactData.downstream.length === 0 ? (
                    <div className="muted-text">None found within depth limit.</div>
                  ) : (
                    <ul className="rel-list">
                      {impactData.downstream.map((item) => (
                        <li key={`down-${item.node.id}`}>
                          <button type="button" onClick={() => onNavigateNode(item.node.id)}>
                            <span className={`rel-pill ${item.impactKind === 'direct' ? 'direct' : 'indirect'}`}>
                              {item.impactKind} ({item.distance}h)
                            </span>
                            <span className="truncate">{item.node.label}</span>
                            <span className="muted-tag">{item.node.nodeType}</span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                <div className="disclaimer-box">{impactData.disclaimer}</div>
              </>
            )}
          </div>
        )}

        {activeTab === 'ai' && (
          <div className="stack-md">
            <div className="kv-card">
              <div className="kv-title" title="Grounded natural-language graph query">
                <Sparkles size={13} /> Query
              </div>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  onAskAi();
                }}
                className="stack-sm"
              >
                <textarea
                  rows={3}
                  placeholder={`Ask about the graph (${dynamicPrompts[0]})`}
                  value={aiQuestion}
                  onChange={(e) => onAiQuestionChange(e.target.value)}
                />
                <div className="action-row" style={{ justifyContent: 'space-between' }}>
                  <button
                    type="submit"
                    className="btn-primary-sm"
                    style={{ flex: 1 }}
                    title="Ask CogniVex AI"
                    disabled={aiLoading || !aiQuestion.trim()}
                  >
                    {aiLoading ? 'Querying...' : 'Run Query'}
                  </button>
                  {onToggleVoice && (
                    <button
                      type="button"
                      className={`btn-voice-sm ${voiceListening ? 'listening' : ''}`}
                      aria-label={voiceListening ? 'Stop voice input' : 'Start voice input'}
                      title={voiceListening ? 'Stop listening' : 'Speak natural-language question'}
                      onClick={onToggleVoice}
                    >
                      {voiceListening ? <MicOff size={14} /> : <Mic size={14} />}
                    </button>
                  )}
                </div>
              </form>
              <div className="prompt-chips">
                {dynamicPrompts.map((sample) => (
                  <button
                    key={sample}
                    type="button"
                    className="prompt-chip"
                    onClick={() => onAiQuestionChange(sample)}
                  >
                    {sample}
                  </button>
                ))}
              </div>
            </div>

            {aiResponse && (
              <div className="kv-card stack-sm">
                <div className="ai-meta-row">
                  <span className="badge-type">{aiResponse.intent}</span>
                  <span className="muted-tag">Template: {aiResponse.approvedTemplate}</span>
                  {aiResponse.providerUsed && aiResponse.providerUsed !== 'none' && (
                    <span className="muted-tag" data-testid="ai-provider-badge">
                      Provider: {aiResponse.providerUsed}
                    </span>
                  )}
                </div>
                {aiResponse.warning && <div className="warn-box">{aiResponse.warning}</div>}
                <div className="kv-title" style={{ marginTop: 4 }}>
                  {aiResponse.providerUsed === 'none' || aiResponse.providerUsed === 'deterministic-fallback'
                    ? 'Deterministic Graph Summary (Neo4j Evidence Only)'
                    : `AI Interpretation (grounded in ${aiResponse.evidencePaths.length} Neo4j rows)`}
                </div>
                <div className="ai-answer">
                  {aiResponse.answer.replace(/\*\*([^*]+)\*\*/g, '$1')}
                </div>
                {aiResponse.citations.length > 0 && (
                  <>
                    <div className="kv-title" style={{ marginTop: 6 }}>
                      Source Evidence Citations ({aiResponse.citations.length})
                    </div>
                    <ul className="citation-list">
                      {aiResponse.citations.map((c, idx) => (
                        <li key={`${c.entity}-${idx}`}>
                          <strong>{c.entity}</strong> ({c.nodeType})
                          {c.sourceFile ? ` — ${c.sourceFile}${c.startLine ? `:${c.startLine}` : ''}` : ''}
                        </li>
                      ))}
                    </ul>
                  </>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </aside>
  );
}
