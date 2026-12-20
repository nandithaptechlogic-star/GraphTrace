import { ArrowLeft, Database, Moon, Shield, Sun } from 'lucide-react';
import type { AuthUser, HealthResponse } from '../types/graph';
import { AUTH_ROLE_OPTIONS, AuthPortal } from './AuthPortal';

interface AuthPageProps {
  health: HealthResponse | null;
  theme: 'light' | 'dark';
  initialMode?: 'login' | 'register';
  demoViewerEnabled: boolean;
  onToggleTheme: () => void;
  onBackToOverview: () => void;
  onAuthenticated: (user: AuthUser, welcomeNotice?: string | null) => void;
}

export function AuthPage({
  health,
  theme,
  initialMode = 'login',
  demoViewerEnabled,
  onToggleTheme,
  onBackToOverview,
  onAuthenticated,
}: AuthPageProps) {
  return (
    <div className="site-shell auth-page-shell">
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
          <span className="brand-title">GraphTrace</span>
        </div>

        <nav className="site-nav-links" aria-label="Authentication navigation">
          <button type="button" className="nav-text-link" onClick={onBackToOverview}>
            <ArrowLeft size={14} style={{ verticalAlign: 'middle', marginRight: 5 }} />
            Back to overview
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

      <main className="wrap auth-page-main">
        <section className="auth-page-aside">
          <h1>Workspace Access</h1>
          <p className="site-hero-lead">
            Sign in with username, email, or phone — or register with either your Gmail or phone number to provision a role-scoped CogniVex account.
          </p>

          <div className="auth-aside-roles">
            {AUTH_ROLE_OPTIONS.map((item) => (
              <div key={item.role} className="auth-aside-role-row">
                <div className="role-row-meta">
                  <strong>{item.title}</strong>
                  <span className="role-account">{item.role}</span>
                </div>
                <p>{item.summary}</p>
              </div>
            ))}
          </div>

          <div className="auth-aside-note">
            <Shield size={16} />
            <span>
              Server-verified CAPTCHA, PBKDF2 password hashing, single-use OTP validation, and Gmail SMTP welcome dispatch when configured.
            </span>
          </div>
        </section>

        <section className="signin-surface auth-page-card" role="dialog" aria-labelledby="auth-modal-title">
          <AuthPortal
            demoViewerEnabled={demoViewerEnabled}
            initialMode={initialMode}
            onAuthenticated={onAuthenticated}
          />
        </section>
      </main>
    </div>
  );
}
