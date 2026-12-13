import { useEffect, useState } from 'react';
import {
  Activity,
  Database,
  GitBranch,
  Layers,
  LogIn,
  Moon,
  Shield,
  Sparkles,
  Sun,
  UserCheck,
  Users,
  X,
} from 'lucide-react';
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

const TEAM_MEMBERS = [
  { name: 'Shivani Shenoy', role: 'Team Leader', initials: 'SS' },
  { name: 'Akash Suragimath', role: 'Member', initials: 'AS' },
  { name: 'Nanditha P', role: 'Member', initials: 'NP' },
  { name: 'Revathi', role: 'Member', initials: 'RV' },
];

const ROLE_CAPABILITIES = [
  {
    account: 'explorer',
    role: 'Viewer',
    summary: 'Explore live Neo4j graph, 6-level navigation, search, impact analysis, AI queries, and PNG/SVG/JSON/CSV downloads.',
  },
  {
    account: 'ingestor',
    role: 'Operator',
    summary: 'Everything in Viewer plus project ingestion (GitHub repo, ZIP, local folder, SQL DDL, MariaDB) and project cleanup.',
  },
  {
    account: 'admin',
    role: 'Administrator',
    summary: 'Full workspace control including user/role lifecycle management, Neo4j schema diagnostics, and ingestion.',
  },
];

export function ProjectInfoSection() {
  return (
    <div className="landing-info-col">
      <div className="landing-eyebrow">
        <span>CODERED&rsquo;26</span>
        <span aria-hidden="true">&middot;</span>
        <span>Unisys PS 01</span>
      </div>

      <h1 className="landing-headline">Understand legacy &amp; modern codebases as a live knowledge graph.</h1>

      <p className="landing-lead">
        CogniVex transforms COBOL systems (ProLeap AST), SQL schemas, MariaDB databases, and TypeScript, JavaScript,
        Python, and Rust repositories into an interactive Neo4j graph—making dependency chains and change blast radius
        accessible without writing Cypher.
      </p>

      <div className="landing-pillars">
        <div className="landing-pillar">
          <div className="landing-pillar-head">
            <Layers size={15} />
            <strong>Interactive 6-Level Graph</strong>
          </div>
          <p>Drill smoothly from Enterprise systems down to programs, modules, functions, paragraphs, and variables.</p>
        </div>

        <div className="landing-pillar">
          <div className="landing-pillar-head">
            <GitBranch size={15} />
            <strong>Multi-Source Parsing</strong>
          </div>
          <p>Ingest GitHub repos, ZIP archives, local folders, SQL DDL, and read-only MariaDB schemas into isolated namespaces.</p>
        </div>

        <div className="landing-pillar">
          <div className="landing-pillar-head">
            <Activity size={15} />
            <strong>Impact &amp; Grounded Queries</strong>
          </div>
          <p>Trace upstream/downstream blast radius with cycle guards and query the graph in plain English backed by Neo4j citations.</p>
        </div>
      </div>

      <div className="landing-block">
        <div className="landing-block-title">
          <Shield size={14} /> Role Capabilities
        </div>
        <div className="landing-roles-grid">
          {ROLE_CAPABILITIES.map((r) => (
            <div key={r.account} className="landing-role-card">
              <div className="landing-role-top">
                <span className="badge-type">{r.role}</span>
                <code>{r.account}</code>
              </div>
              <p>{r.summary}</p>
            </div>
          ))}
        </div>
      </div>

      <div className="landing-block">
        <div className="landing-block-title">
          <Users size={14} /> Team CogniVex
        </div>
        <div className="landing-team-grid">
          {TEAM_MEMBERS.map((m) => (
            <div key={m.name} className="landing-member-card">
              <div className="landing-avatar" aria-hidden="true">
                {m.initials}
              </div>
              <div>
                <div className="landing-member-name">{m.name}</div>
                <div className="landing-member-role">{m.role}</div>
              </div>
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

  return (
    <div className="landing-shell">
      <header className="topbar">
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
          <div className="brand-title">CogniVex</div>
        </div>

        <div className="topbar-actions">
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
            <span>{theme === 'dark' ? 'Light' : 'Dark'}</span>
          </button>
        </div>
      </header>

      <main className="landing-main">
        <div className="landing-container">
          <ProjectInfoSection />

          <section className="landing-auth-card" role="dialog" aria-labelledby="auth-modal-title">
            <div className="landing-auth-head">
              <Shield size={16} />
              <h2 id="auth-modal-title">Sign In to CogniVex</h2>
            </div>
            <p className="muted-text" style={{ margin: 0 }}>
              Authenticate with your assigned role account (<code>viewer</code>, <code>operator</code>, or{' '}
              <code>admin</code>) to launch the explorer.
            </p>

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
                  autoFocus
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

            <div className="landing-auth-footnote">
              <Sparkles size={13} />
              <span>Protected by JWT RBAC and read-only Neo4j query guardrails.</span>
            </div>
          </section>
        </div>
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
          <h2 id="about-modal-title">About CogniVex &amp; Team</h2>
          <button type="button" className="icon-btn" aria-label="Close about dialog" onClick={onClose}>
            <X size={16} />
          </button>
        </div>
        <ProjectInfoSection />
      </div>
    </div>
  );
}
