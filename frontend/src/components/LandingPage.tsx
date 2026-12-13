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
type CapabilityKey = 'cobol' | 'sql' | 'polyglot' | 'query';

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
    x: 78,
    y: 78,
    color: '#818cf8',
    file: 'ACCTMGR.cbl:48',
    upstream: [],
    downstream: ['RATECALC', 'AUDITLOG', 'LOAN_RATES'],
  },
  {
    id: 'BATCHSET',
    label: 'BATCHSET',
    kind: 'Program',
    x: 78,
    y: 186,
    color: '#818cf8',
    file: 'BATCHSET.cbl:72',
    upstream: [],
    downstream: ['AUDITLOG', 'AUDITLOG.DAT'],
  },
  {
    id: 'RATECALC',
    label: 'RATECALC',
    kind: 'Program',
    x: 280,
    y: 78,
    color: '#34d399',
    file: 'RATECALC.cbl:112',
    upstream: ['ACCTMGR'],
    downstream: ['LOAN_RATES', 'AUDITLOG'],
  },
  {
    id: 'AUDITLOG',
    label: 'AUDITLOG',
    kind: 'Program',
    x: 280,
    y: 186,
    color: '#34d399',
    file: 'AUDITLOG.cbl:31',
    upstream: ['ACCTMGR', 'BATCHSET', 'RATECALC'],
    downstream: ['AUDITLOG.DAT'],
  },
  {
    id: 'LOAN_RATES',
    label: 'LOAN_RATES',
    kind: 'Table',
    x: 478,
    y: 78,
    color: '#fbbf24',
    file: 'BANKING_SCHEMA.sql:14',
    upstream: ['RATECALC', 'ACCTMGR'],
    downstream: [],
  },
  {
    id: 'AUDITLOG.DAT',
    label: 'AUDITLOG.DAT',
    kind: 'File',
    x: 478,
    y: 186,
    color: '#2dd4bf',
    file: 'AUDITLOG.cbl:19',
    upstream: ['AUDITLOG'],
    downstream: [],
  },
];

const SPECIMEN_EDGES = [
  { from: 'ACCTMGR', to: 'RATECALC', type: 'CALLS', category: 'calls', offsetX: 0, offsetY: -16 },
  { from: 'ACCTMGR', to: 'AUDITLOG', type: 'CALLS', category: 'calls', offsetX: -12, offsetY: 10 },
  { from: 'BATCHSET', to: 'AUDITLOG', type: 'CALLS', category: 'calls', offsetX: 0, offsetY: 16 },
  { from: 'RATECALC', to: 'AUDITLOG', type: 'CALLS', category: 'calls', offsetX: 34, offsetY: 0 },
  { from: 'RATECALC', to: 'LOAN_RATES', type: 'READS', category: 'io', offsetX: 0, offsetY: -16 },
  { from: 'AUDITLOG', to: 'AUDITLOG.DAT', type: 'WRITES', category: 'io', offsetX: 0, offsetY: 16 },
];

const CAPABILITY_TABS: Array<{
  key: CapabilityKey;
  tab: string;
  heading: string;
  body: string;
  sourceLabel: string;
  engineBadge: string;
  code: string;
  relations: string[];
}> = [
  {
    key: 'cobol',
    tab: 'COBOL & Copybooks',
    heading: 'Exact COBOL semantics preserved.',
    body: 'ProLeap parses programs, sections, paragraphs, PERFORM THRU ranges, dynamic CALL targets, and copybook-expanded line numbers without false flattening.',
    sourceLabel: 'RATECALC.cbl · Lines 112–124',
    engineBadge: 'ProLeap AST',
    code: `0112  PERFORM 200-COMPUTE-APR THRU 299-EXIT\n0118  EXEC SQL SELECT RATE INTO :WS-RATE FROM LOAN_RATES\n0124  CALL 'AUDITLOG' USING WS-AUDIT-REC`,
    relations: ['RATECALC PERFORMS 200-COMPUTE-APR', 'RATECALC READS LOAN_RATES', 'RATECALC CALLS AUDITLOG'],
  },
  {
    key: 'sql',
    tab: 'SQL & MariaDB',
    heading: 'Schema-qualified tables, keys, and triggers.',
    body: 'sqlglot parses CREATE TABLE, ALTER TABLE foreign keys, views, stored procedures, and triggers, while live MariaDB introspection reads metadata safely.',
    sourceLabel: 'BANKING_SCHEMA.sql · Schema PUBLIC',
    engineBadge: 'sqlglot DDL',
    code: `CREATE TABLE LOAN_RATES (\n  RATE_CODE CHAR(4) PRIMARY KEY,\n  BASE_APR DECIMAL(5,3) NOT NULL\n);`,
    relations: ['LOAN_RATES HAS_COLUMN RATE_CODE', 'LOAN_RATES HAS_COLUMN BASE_APR', 'EXEC SQL REFERENCES LOAN_RATES'],
  },
  {
    key: 'polyglot',
    tab: 'TS / Python / Rust',
    heading: 'Multi-language AST extraction in one graph.',
    body: 'TypeScript Compiler API, tree-sitter-rust, and Python import alias resolution trace modules, classes, Express routes, and function calls cleanly.',
    sourceLabel: 'invoiceController.js · Express Route',
    engineBadge: 'TS Compiler API',
    code: `router.route('/invoice/create')\n  .post(catchErrors(create));\nconst Invoice = mongoose.model('Invoice');`,
    relations: ['router EXPOSES /invoice/create', 'create USES Invoice', 'module IMPORTS mongoose'],
  },
  {
    key: 'query',
    tab: 'Plain-English Query',
    heading: 'Ask without writing Cypher.',
    body: 'Questions route through validated read-only graph templates with grounded Neo4j citations—and fall back deterministically if an LLM is offline.',
    sourceLabel: 'Question: Which programs depend on AUDITLOG?',
    engineBadge: 'Neo4j Grounded',
    code: `Verified Answer:\nACCTMGR, BATCHSET, and RATECALC call AUDITLOG;\ndownstream I/O writes AUDITLOG.DAT.`,
    relations: ['ACCTMGR.cbl:48 CALLS AUDITLOG', 'BATCHSET.cbl:72 CALLS AUDITLOG', 'AUDITLOG.cbl:19 WRITES AUDITLOG.DAT'],
  },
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
    permissions: 'Read graph across 6 abstraction levels, search & filter, impact trace, plain-English query, and PNG / SVG / JSON / CSV export.',
  },
  {
    account: 'ingestor',
    role: 'Operator',
    permissions: 'Everything in Viewer, plus GitHub repository, ZIP archive, local folder, COBOL, SQL DDL & MariaDB ingestion.',
  },
  {
    account: 'admin',
    role: 'Administrator',
    permissions: 'Full workspace control including user & role lifecycle, token revocation, and Neo4j connection diagnostics.',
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

      <svg className="hf-svg" viewBox="0 0 560 258" role="img" aria-label="Interactive dependency graph sample">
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
          const ctrlX = (src.x + dst.x) / 2 + (edge.offsetX ?? 0);
          const ctrlY = (src.y + dst.y) / 2 + edge.offsetY;
          const labelX = (src.x + 2 * ctrlX + dst.x) / 4;
          const labelY = (src.y + 2 * ctrlY + dst.y) / 4;
          return (
            <g key={`${edge.from}-${edge.to}`} opacity={highlighted ? 1 : 0.22}>
              <path
                d={`M ${src.x} ${src.y} Q ${ctrlX} ${ctrlY} ${dst.x} ${dst.y}`}
                fill="none"
                stroke={highlighted ? '#818cf8' : '#64748b'}
                strokeWidth={highlighted ? 2 : 1.2}
                strokeDasharray={edge.category === 'io' ? '5 4' : undefined}
              />
              {highlighted && (
                <text x={labelX} y={labelY - 5} textAnchor="middle" className="hf-edge-label">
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
              opacity={dimmed ? 0.36 : 1}
              onClick={() => setSelectedId(n.id)}
            >
              {isSelected && <circle r={22} fill="none" stroke="#818cf8" strokeWidth={2} />}
              {isUpstream && !isSelected && <circle r={19} fill="none" stroke="#fbbf24" strokeWidth={2} />}
              {isDownstream && !isSelected && <circle r={19} fill="none" stroke="#34d399" strokeWidth={2} />}
              <circle r={13} fill={n.color} />
              <text y={27} textAnchor="middle" className="hf-node-label">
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

function InteractiveCapabilityWorkbench() {
  const [activeKey, setActiveKey] = useState<CapabilityKey>('cobol');
  const current = CAPABILITY_TABS.find((t) => t.key === activeKey) ?? CAPABILITY_TABS[0];

  return (
    <div className="cap-showcase">
      <div className="cap-left">
        <div className="cap-tab-list" role="tablist" aria-label="CogniVex extraction capabilities">
          {CAPABILITY_TABS.map((item) => (
            <button
              key={item.key}
              type="button"
              role="tab"
              aria-selected={item.key === activeKey}
              className={`cap-tab-btn ${item.key === activeKey ? 'active' : ''}`}
              onClick={() => setActiveKey(item.key)}
            >
              {item.tab}
            </button>
          ))}
        </div>
        <h2>{current.heading}</h2>
        <p>{current.body}</p>
      </div>

      <div className="arch-fragment" data-ui="true">
        <div className="af-row">
          <span className="af-source">{current.sourceLabel}</span>
          <span className="af-badge">{current.engineBadge}</span>
        </div>
        <pre className="af-code">{current.code}</pre>
        <div className="af-relations">
          {current.relations.map((rel) => (
            <span key={rel} className="af-rel-chip">
              {rel}
            </span>
          ))}
        </div>
      </div>
    </div>
  );
}

export function ProjectTeamOverview() {
  return (
    <div className="about-overview-stack">
      <InteractiveCapabilityWorkbench />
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

  useEffect(() => {
    const items = Array.from(document.querySelectorAll('.reveal-item'));
    if (items.length === 0) return;
    if (typeof IntersectionObserver === 'undefined') {
      items.forEach((el) => el.classList.add('is-visible'));
      return;
    }
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add('is-visible');
          }
        });
      },
      { threshold: 0.12 },
    );
    items.forEach((el) => observer.observe(el));
    return () => observer.disconnect();
  }, []);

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
          <button type="button" className="nav-text-link" onClick={() => scrollToSection('sec-capabilities')}>
            Capabilities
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
                Map your codebase
                <br />
                before you change it
              </h1>
              <p className="site-hero-lead">
                Explore COBOL systems, SQL schemas, and polyglot services as an interactive Neo4j knowledge graph—with
                blast-radius analysis and plain-English queries.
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

        <section id="sec-capabilities" className="site-band wrap reveal-item">
          <InteractiveCapabilityWorkbench />
        </section>

        <section id="sec-access" className="site-band-contrast">
          <div className="wrap access-split">
            <div className="roles-col reveal-item">
              <h2>Access by role</h2>
              <p className="roles-intro">
                Every session runs through signed JWT role permissions and dedicated read-only or write Neo4j credentials.
              </p>
              <div className="role-list">
                {ROLE_MATRIX.map((item) => (
                  <div key={item.account} className="role-row reveal-item">
                    <div className="role-row-meta">
                      <strong>{item.role}</strong>
                      <span className="role-account">{item.account}</span>
                    </div>
                    <p>{item.permissions}</p>
                  </div>
                ))}
              </div>
            </div>

            <section className="signin-surface reveal-item" role="dialog" aria-labelledby="auth-modal-title">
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
          <div className="team-editorial reveal-item">
            <h2>Built by CogniVex</h2>
            <div className="team-row-list">
              {TEAM_MEMBERS.map((m) => (
                <div key={m.name} className="team-row-item reveal-item">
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
        style={{ maxWidth: 880 }}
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
