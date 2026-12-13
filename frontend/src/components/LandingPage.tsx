import { useEffect, useState } from 'react';
import { ArrowDownRight, Database, LogIn, Moon, Sun, UserCheck, X } from 'lucide-react';
import { api } from '../api/client';
import type { AuthUser, HealthResponse } from '../types/graph';
import type { ThemeMode } from './GraphCanvas';

interface LandingPageProps {
  health: HealthResponse | null;
  theme: ThemeMode;
  onToggleTheme: () => void;
  demoViewerEnabled: boolean;
  onAuthenticated: (user: AuthUser) => void;
}

type SpecimenMode = 'calls' | 'io' | 'impact';

interface SpecimenNode {
  id: string;
  label: string;
  kind: string;
  x: number;
  y: number;
  color: string;
  file: string;
  upstream: string[];
  downstream: string[];
}

const SPECIMEN_NODES: SpecimenNode[] = [
  {
    id: 'ACCTMGR',
    label: 'ACCTMGR',
    kind: 'Program',
    x: 68,
    y: 78,
    color: '#6366f1',
    file: 'ACCTMGR.cbl:48',
    upstream: [],
    downstream: ['RATECALC', 'AUDITLOG', 'LOAN_RATES'],
  },
  {
    id: 'BATCHSET',
    label: 'BATCHSET',
    kind: 'Program',
    x: 68,
    y: 186,
    color: '#6366f1',
    file: 'BATCHSET.cbl:72',
    upstream: [],
    downstream: ['AUDITLOG', 'DAILYTXN.DAT'],
  },
  {
    id: 'RATECALC',
    label: 'RATECALC',
    kind: 'Program',
    x: 274,
    y: 78,
    color: '#10b981',
    file: 'RATECALC.cbl:112',
    upstream: ['ACCTMGR'],
    downstream: ['LOAN_RATES', 'AUDITLOG'],
  },
  {
    id: 'AUDITLOG',
    label: 'AUDITLOG',
    kind: 'Program',
    x: 274,
    y: 186,
    color: '#10b981',
    file: 'AUDITLOG.cbl:31',
    upstream: ['ACCTMGR', 'BATCHSET', 'RATECALC'],
    downstream: ['AUDITLOG.DAT'],
  },
  {
    id: 'LOAN_RATES',
    label: 'LOAN_RATES',
    kind: 'Table',
    x: 472,
    y: 78,
    color: '#f59e0b',
    file: 'BANKING_SCHEMA.sql:14',
    upstream: ['RATECALC', 'ACCTMGR'],
    downstream: [],
  },
  {
    id: 'AUDITLOG.DAT',
    label: 'AUDITLOG.DAT',
    kind: 'File',
    x: 472,
    y: 186,
    color: '#0d9488',
    file: 'AUDITLOG.cbl:19',
    upstream: ['AUDITLOG'],
    downstream: [],
  },
];

const SPECIMEN_EDGES = [
  { from: 'ACCTMGR', to: 'RATECALC', type: 'CALLS', category: 'calls' },
  { from: 'ACCTMGR', to: 'AUDITLOG', type: 'CALLS', category: 'calls' },
  { from: 'BATCHSET', to: 'AUDITLOG', type: 'CALLS', category: 'calls' },
  { from: 'RATECALC', to: 'AUDITLOG', type: 'CALLS', category: 'calls' },
  { from: 'RATECALC', to: 'LOAN_RATES', type: 'READS', category: 'io' },
  { from: 'AUDITLOG', to: 'AUDITLOG.DAT', type: 'WRITES', category: 'io' },
];

const TEAM_MEMBERS = [
  { name: 'Shivani Shenoy', role: 'Team Leader' },
  { name: 'Akash Suragimath', role: 'Member' },
  { name: 'Nanditha P', role: 'Member' },
  { name: 'Revathi', role: 'Member' },
];

const ROLE_MATRIX = [
  {
    account: 'explorer',
    role: 'Viewer',
    permissions: 'Read graph, 6-level navigation, search, impact trace, natural-language query, PNG / SVG / JSON / CSV downloads.',
  },
  {
    account: 'ingestor',
    role: 'Operator',
    permissions: 'Everything in Viewer, plus GitHub, ZIP, folder, COBOL, SQL DDL & MariaDB ingestion and project cleanup.',
  },
  {
    account: 'admin',
    role: 'Administrator',
    permissions: 'Full workspace control, user & role provisioning, token revocation, and Neo4j schema diagnostics.',
  },
];

function InteractiveGraphFragment() {
  const [mode, setMode] = useState<SpecimenMode>('impact');
  const [selectedId, setSelectedId] = useState<string>('AUDITLOG');

  const activeNode = SPECIMEN_NODES.find((n) => n.id === selectedId) ?? SPECIMEN_NODES[3];
  const nodeMap = new Map(SPECIMEN_NODES.map((n) => [n.id, n]));

  return (
    <div className="hero-fragment" data-ui="true">
      <div className="hf-bar">
        <span className="hf-title">Live Dependency Trace</span>
        <div className="hf-modes" role="tablist" aria-label="Preview dependency mode">
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'calls'}
            className={`hf-mode-btn ${mode === 'calls' ? 'active' : ''}`}
            onClick={() => setMode('calls')}
          >
            Calls
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'io'}
            className={`hf-mode-btn ${mode === 'io' ? 'active' : ''}`}
            onClick={() => setMode('io')}
          >
            Data &amp; SQL
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'impact'}
            className={`hf-mode-btn ${mode === 'impact' ? 'active' : ''}`}
            onClick={() => setMode('impact')}
          >
            Blast Radius
          </button>
        </div>
      </div>

      <svg className="hf-svg" viewBox="0 0 560 255" role="img" aria-label="Interactive dependency graph sample">
        {SPECIMEN_EDGES.map((edge) => {
          const src = nodeMap.get(edge.from);
          const dst = nodeMap.get(edge.to);
          if (!src || !dst) return null;
          const highlighted =
            mode === 'impact'
              ? edge.from === activeNode.id ||
                edge.to === activeNode.id ||
                activeNode.upstream.includes(edge.from) ||
                activeNode.downstream.includes(edge.to)
              : edge.category === mode;
          const midX = (src.x + dst.x) / 2;
          const midY = (src.y + dst.y) / 2 - (src.y === dst.y ? 14 : 0);
          return (
            <g key={`${edge.from}-${edge.to}`} opacity={highlighted ? 1 : 0.2}>
              <path
                d={`M ${src.x} ${src.y} Q ${midX} ${midY} ${dst.x} ${dst.y}`}
                fill="none"
                stroke={highlighted ? '#6366f1' : '#64748b'}
                strokeWidth={highlighted ? 2 : 1.2}
                strokeDasharray={edge.category === 'io' ? '5 4' : undefined}
              />
              {highlighted && (
                <text x={midX} y={midY - 5} textAnchor="middle" className="hf-edge-label">
                  {edge.type}
                </text>
              )}
            </g>
          );
        })}

        {SPECIMEN_NODES.map((n) => {
          const isSelected = n.id === activeNode.id;
          const isUpstream = mode === 'impact' && activeNode.upstream.includes(n.id);
          const isDownstream = mode === 'impact' && activeNode.downstream.includes(n.id);
          const dimmed = mode === 'impact' && !isSelected && !isUpstream && !isDownstream;
          return (
            <g
              key={n.id}
              transform={`translate(${n.x}, ${n.y})`}
              className="hf-node-g"
              opacity={dimmed ? 0.34 : 1}
              onClick={() => setSelectedId(n.id)}
            >
              {isSelected && <circle r={22} fill="none" stroke="#6366f1" strokeWidth={2} strokeOpacity={0.65} />}
              {isUpstream && !isSelected && <circle r={19} fill="none" stroke="#f59e0b" strokeWidth={2} />}
              {isDownstream && !isSelected && <circle r={19} fill="none" stroke="#10b981" strokeWidth={2} />}
              <circle r={13} fill={n.color} />
              <text y={26} textAnchor="middle" className="hf-node-label">
                {n.label}
              </text>
            </g>
          );
        })}
      </svg>

      <div className="hf-footer">
        <div className="hf-footer-entity">
          <span className="hf-dot" style={{ background: activeNode.color }} />
          <strong>{activeNode.label}</strong>
          <span className="hf-muted">{activeNode.kind}</span>
          <span className="hf-muted">{activeNode.file}</span>
        </div>
        <div className="hf-footer-counts">
          <span>{activeNode.upstream.length} upstream</span>
          <span>{activeNode.downstream.length} downstream</span>
        </div>
      </div>
    </div>
  );
}

export function ProjectTeamOverview() {
  return (
    <div className="about-overview-stack">
      <div className="arch-split">
        <div className="arch-copy">
          <h2>Parser-backed provenance, never guessed names.</h2>
          <p>
            Every node and relationship comes from real syntax trees: ProLeap COBOL AST with copybook line mapping,
            sqlglot DDL and live MariaDB schemas, TypeScript Compiler API, tree-sitter Rust, and Python imports.
          </p>
        </div>
        <div className="arch-fragment" data-ui="true">
          <div className="af-row">
            <span className="af-file">RATECALC.cbl : 112</span>
            <span className="af-badge">ProLeap AST</span>
          </div>
          <pre className="af-code">
            {`0112  PERFORM 200-COMPUTE-APR THRU 299-EXIT\n0118  EXEC SQL SELECT RATE INTO :WS-RATE FROM LOAN_RATES\n0124  CALL 'AUDITLOG' USING WS-AUDIT-REC`}
          </pre>
        </div>
      </div>

      <div className="team-editorial">
        <h2>Team</h2>
        <div className="team-row-list">
          {TEAM_MEMBERS.map((m) => (
            <div key={m.name} className="team-row-item">
              <span className="team-person">{m.name}</span>
              <span className="team-role">{m.role}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export function LandingPage({
  health,
  theme,
  onToggleTheme,
  demoViewerEnabled,
  onAuthenticated,
}: LandingPageProps) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!username.trim() || !password) {
      setError('Enter your username and password.');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await api.login(username.trim(), password);
      setPassword('');
      onAuthenticated(res.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Sign-in failed');
    } finally {
      setLoading(false);
    }
  };

  const handleDemoViewer = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.demoLogin();
      onAuthenticated(res.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Demo viewer sign-in failed');
    } finally {
      setLoading(false);
    }
  };

  const scrollToSection = (id: string) => {
    document.getElementById(id)?.scrollIntoView?.({ behavior: 'smooth', block: 'start' });
  };

  return (
    <div className="site-shell">
      <header className="site-nav wrap">
        <div className="brand-block" title="CogniVex — Enterprise Knowledge Graph Explorer">
          <div className="brand-mark" aria-hidden="true">
            <svg width="16" height="16" viewBox="0 0 20 20" fill="none">
              <path d="M5 14L10 5L15 14" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" />
              <path d="M5 14H15" stroke="currentColor" strokeWidth="1.5" strokeOpacity="0.65" strokeLinecap="round" />
              <circle cx="10" cy="5" r="2.2" fill="currentColor" />
              <circle cx="5" cy="14" r="2.2" fill="currentColor" />
              <circle cx="15" cy="14" r="2.2" fill="currentColor" />
            </svg>
          </div>
          <span className="brand-title">CogniVex</span>
        </div>

        <nav className="site-nav-links" aria-label="Landing sections">
          <button type="button" className="nav-text-link" onClick={() => scrollToSection('sec-architecture')}>
            Architecture
          </button>
          <button type="button" className="nav-text-link" onClick={() => scrollToSection('sec-access')}>
            Access
          </button>
          <button type="button" className="nav-text-link" onClick={() => scrollToSection('sec-team')}>
            Team
          </button>
          <span className={`status-pill ${health?.neo4j.connected ? 'ok' : 'bad'}`}>
            <Database size={13} />
            {health?.neo4j.connected ? 'Neo4j Live' : 'Neo4j Offline'}
          </span>
          <button
            type="button"
            className="icon-btn"
            aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
            title={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
            onClick={onToggleTheme}
          >
            {theme === 'dark' ? <Sun size={15} /> : <Moon size={15} />}
          </button>
        </nav>
      </header>

      <main>
        <section className="site-hero wrap">
          <div className="hero-grid">
            <div className="hero-text-col">
              <h1 className="site-h1">
                See how enterprise code
                <br />
                actually connects
              </h1>
              <p className="site-hero-lead">
                Transform COBOL, SQL schemas, and polyglot repositories into an interactive Neo4j knowledge graph—with
                upstream impact and plain-English queries built in.
              </p>
              <div className="hero-actions">
                <button type="button" className="site-cta-btn" onClick={() => scrollToSection('sec-access')}>
                  <span>Sign in to workspace</span>
                  <ArrowDownRight size={16} />
                </button>
              </div>
            </div>

            <div className="hero-stage-col">
              <div className="hero-stage shutter-reveal">
                <InteractiveGraphFragment />
              </div>
            </div>
          </div>
        </section>

        <section id="sec-architecture" className="site-band wrap">
          <div className="arch-split">
            <div className="arch-copy">
              <h2>Parser-backed provenance, never guessed names.</h2>
              <p>
                Every entity and dependency edge is extracted from real syntax trees and database metadata—preserving exact
                source files, line numbers, and cross-project isolation inside Neo4j.
              </p>
            </div>
            <div className="arch-fragment" data-ui="true">
              <div className="af-row">
                <span className="af-file">RATECALC.cbl : 112</span>
                <span className="af-badge">ProLeap AST</span>
              </div>
              <pre className="af-code">
                {`0112  PERFORM 200-COMPUTE-APR THRU 299-EXIT\n0118  EXEC SQL SELECT RATE INTO :WS-RATE FROM LOAN_RATES\n0124  CALL 'AUDITLOG' USING WS-AUDIT-REC`}
              </pre>
            </div>
          </div>

          <div className="arch-split arch-split-reverse">
            <div className="arch-fragment" data-ui="true">
              <div className="af-row">
                <span className="af-file">Ask: Which programs depend on AUDITLOG?</span>
                <span className="af-badge">Graph Evidence</span>
              </div>
              <div className="af-query-answer">
                <strong>ACCTMGR</strong>, <strong>BATCHSET</strong>, and <strong>RATECALC</strong> call{' '}
                <strong>AUDITLOG</strong>; downstream writes target <strong>AUDITLOG.DAT</strong>.
              </div>
            </div>
            <div className="arch-copy">
              <h2>Query the graph in plain English.</h2>
              <p>
                Explore all six abstraction levels, run cycle-safe upstream and downstream blast radius checks, or export
                the active view as PNG, SVG, JSON, or CSV without writing Cypher.
              </p>
            </div>
          </div>
        </section>

        <section id="sec-access" className="site-band-contrast">
          <div className="wrap access-split">
            <div className="roles-col">
              <h2>Access by role</h2>
              <p className="roles-intro">
                Every session runs through signed JWT role permissions and dedicated read-only or write Neo4j credentials.
              </p>
              <div className="role-list">
                {ROLE_MATRIX.map((item) => (
                  <div key={item.account} className="role-row">
                    <div className="role-row-meta">
                      <strong>{item.role}</strong>
                      <span className="role-account">{item.account}</span>
                    </div>
                    <p>{item.permissions}</p>
                  </div>
                ))}
              </div>
            </div>

            <section className="signin-surface" role="dialog" aria-labelledby="auth-modal-title">
              <h2 id="auth-modal-title">Sign In to CogniVex</h2>
              <p className="signin-sub">Enter your assigned role credentials to launch the explorer.</p>

              <form className="stack-md" onSubmit={handleLogin}>
                {error && <div className="error-box">{error}</div>}

                <label className="field-label">
                  <span>Username</span>
                  <input
                    type="text"
                    autoComplete="username"
                    placeholder="Enter username"
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                  />
                </label>

                <label className="field-label">
                  <span>Password</span>
                  <input
                    type="password"
                    autoComplete="current-password"
                    placeholder="Enter password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                  />
                </label>

                <button type="submit" className="btn-primary-sm landing-submit-btn" disabled={loading}>
                  <LogIn size={14} /> {loading ? 'Authenticating...' : 'Sign In'}
                </button>

                {demoViewerEnabled && (
                  <button
                    type="button"
                    className="btn-secondary-sm landing-submit-btn"
                    disabled={loading}
                    onClick={() => void handleDemoViewer()}
                  >
                    <UserCheck size={14} /> Explore Read-Only (Viewer Demo)
                  </button>
                )}
              </form>
            </section>
          </div>
        </section>

        <section id="sec-team" className="site-team-band wrap">
          <div className="team-editorial">
            <h2>Built by CogniVex</h2>
            <div className="team-row-list">
              {TEAM_MEMBERS.map((m) => (
                <div key={m.name} className="team-row-item">
                  <span className="team-person">{m.name}</span>
                  <span className="team-role">{m.role}</span>
                </div>
              ))}
            </div>
          </div>
        </section>
      </main>
    </div>
  );
}

interface AboutTeamModalProps {
  open: boolean;
  onClose: () => void;
}

export function AboutTeamModal({ open, onClose }: AboutTeamModalProps) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div
        className="modal-card"
        style={{ maxWidth: 820 }}
        role="dialog"
        aria-modal="true"
        aria-labelledby="about-modal-title"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="modal-header">
          <h2 id="about-modal-title">About CogniVex</h2>
          <button type="button" className="icon-btn" aria-label="Close about dialog" onClick={onClose}>
            <X size={16} />
          </button>
        </div>
        <ProjectTeamOverview />
      </div>
    </div>
  );
}
