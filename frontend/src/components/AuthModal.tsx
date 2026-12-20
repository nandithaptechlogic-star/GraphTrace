import { useEffect, useState } from 'react';
import { KeyRound, LogIn, LogOut, Shield, UserCheck, X } from 'lucide-react';
import { api } from '../api/client';
import { getDemoUser, loadDemoState, setActiveDemoRole } from '../demo/demoSandbox';
import type { AuthUser, UserRole } from '../types/graph';

interface AuthModalProps {
  open: boolean;
  user: AuthUser | null;
  demoViewerEnabled?: boolean;
  onClose: () => void;
  onAuthenticated: (user: AuthUser) => void;
  onSignedOut: () => void;
}

export function AuthModal({
  open,
  user,
  demoViewerEnabled = false,
  onClose,
  onAuthenticated,
  onSignedOut,
}: AuthModalProps) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setError(null);
    setNotice(null);
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && user) onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, user, onClose]);

  if (!open) return null;

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!username.trim() || !password) {
      setError('Enter your username and password.');
      return;
    }
    setLoading(true);
    setError(null);
    setNotice(null);
    try {
      const res = await api.login(username.trim(), password);
      setPassword('');
      onAuthenticated(res.user);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Sign-in failed');
    } finally {
      setLoading(false);
    }
  };

  const handleStartDemo = (role: UserRole) => {
    setError(null);
    setNotice(null);
    loadDemoState();
    setActiveDemoRole(role);
    onAuthenticated(getDemoUser(role));
    onClose();
  };

  const handleChangePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!currentPassword || newPassword.length < 8) {
      setError('Enter current password and a new password of at least 8 characters.');
      return;
    }
    setLoading(true);
    setError(null);
    setNotice(null);
    try {
      const res = await api.changePassword(currentPassword, newPassword);
      setCurrentPassword('');
      setNewPassword('');
      onAuthenticated(res.user);
      setNotice('Password updated and fresh session token issued.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to change password');
    } finally {
      setLoading(false);
    }
  };

  const handleLogout = async () => {
    setLoading(true);
    setError(null);
    try {
      await api.logout();
    } catch {
      // Clear local session regardless of server revocation response
    } finally {
      setLoading(false);
      onSignedOut();
    }
  };

  return (
    <div className="modal-backdrop">
      <div className="modal-card modal-compact" role="dialog" aria-modal="true" aria-labelledby="auth-modal-title">
        <div className="modal-header">
          <h2 id="auth-modal-title">
            <Shield size={16} style={{ verticalAlign: 'middle', marginRight: 6 }} />
            {user ? 'Workspace Session & Security' : 'Sign In to CogniVex'}
          </h2>
          {user && (
            <button type="button" className="icon-btn" aria-label="Close session modal" onClick={onClose}>
              <X size={16} />
            </button>
          )}
        </div>

        {!user ? (
          <form className="stack-md" onSubmit={handleLogin}>
            <div className="info-banner">
              Authenticate with your assigned CogniVex role account (<code>viewer</code>, <code>operator</code>, or{' '}
              <code>admin</code>). Unauthenticated graph and ingestion requests are enforced server-side.
            </div>

            {error && <div className="error-box">{error}</div>}

            <label className="field-label">
              <span>Username, Gmail, or Phone</span>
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

            <button type="submit" className="btn-primary-sm" disabled={loading}>
              <LogIn size={14} /> {loading ? 'Authenticating...' : 'Sign In'}
            </button>
            {demoViewerEnabled && (
              <div className="stack-sm" style={{ marginTop: 4 }}>
                <div className="muted-text" style={{ fontSize: 11, textAlign: 'center' }}>
                  Try isolated browser demo (per device — never touches live DB):
                </div>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 6 }}>
                  <button
                    type="button"
                    className="btn-secondary-sm"
                    disabled={loading}
                    onClick={() => handleStartDemo('viewer')}
                  >
                    Demo Viewer
                  </button>
                  <button
                    type="button"
                    className="btn-secondary-sm"
                    disabled={loading}
                    onClick={() => handleStartDemo('operator')}
                  >
                    Demo Operator
                  </button>
                  <button
                    type="button"
                    className="btn-secondary-sm"
                    disabled={loading}
                    onClick={() => handleStartDemo('admin')}
                  >
                    Demo Admin
                  </button>
                </div>
              </div>
            )}
          </form>
        ) : (
          <div className="stack-md">
            <div className="kv-card">
              <div className="kv-title">
                <UserCheck size={14} style={{ verticalAlign: 'middle', marginRight: 5 }} />
                Active Principal
              </div>
              <div className="kv-grid">
                <span>User</span>
                <strong>
                  {user.displayName} ({user.username})
                </strong>
                <span>Role</span>
                <strong className={`role-tag role-${user.role}`}>{user.role.toUpperCase()}</strong>
                <span>Project Scope</span>
                <strong>{user.allowedProjects.join(', ')}</strong>
                <span>Permissions</span>
                <strong>{user.permissions.join(', ')}</strong>
              </div>
            </div>

            {error && <div className="error-box">{error}</div>}
            {notice && <div className="info-banner">{notice}</div>}

            <form className="kv-card stack-sm" onSubmit={handleChangePassword}>
              <div className="kv-title">
                <KeyRound size={13} style={{ verticalAlign: 'middle', marginRight: 5 }} />
                Rotate Password
              </div>
              <input
                type="password"
                autoComplete="current-password"
                placeholder="Current password"
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
              />
              <input
                type="password"
                autoComplete="new-password"
                placeholder="New password (min 8 chars)"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
              />
              <button type="submit" className="btn-secondary-sm" disabled={loading}>
                Update Password
              </button>
            </form>

            <div className="action-row" style={{ justifyContent: 'space-between' }}>
              <button type="button" className="btn-secondary-sm" onClick={() => void handleLogout()} disabled={loading}>
                <LogOut size={14} /> Sign Out
              </button>
              <button type="button" className="btn-primary-sm" onClick={onClose}>
                Done
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
