import { useCallback, useEffect, useState } from 'react';
import { RefreshCw, ShieldAlert, Trash2, UserPlus, Users, X } from 'lucide-react';
import { api } from '../api/client';
import type { AdminUserRecord, RoleDefinition, UserRole } from '../types/graph';

interface AdminModalProps {
  open: boolean;
  currentUsername: string;
  onClose: () => void;
  onUsersChanged?: () => void;
}

export function AdminModal({ open, currentUsername, onClose, onUsersChanged }: AdminModalProps) {
  const [users, setUsers] = useState<AdminUserRecord[]>([]);
  const [roles, setRoles] = useState<RoleDefinition[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [newUsername, setNewUsername] = useState('');
  const [newDisplayName, setNewDisplayName] = useState('');
  const [newRole, setNewRole] = useState<UserRole>('viewer');
  const [newPassword, setNewPassword] = useState('');
  const [newProjects, setNewProjects] = useState('*');

  const loadAdminData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [uRes, rRes] = await Promise.all([api.adminListUsers(), api.adminRoles()]);
      setUsers(uRes.users);
      setRoles(rRes.roles);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load admin directory');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!open) return;
    void loadAdminData();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, loadAdminData, onClose]);

  if (!open) return null;

  const handleCreateUser = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    const projects = newProjects
      .split(',')
      .map((p) => p.trim())
      .filter(Boolean);
    try {
      await api.adminCreateUser({
        username: newUsername.trim(),
        display_name: newDisplayName.trim() || newUsername.trim(),
        role: newRole,
        password: newPassword,
        allowed_projects: projects.length > 0 ? projects : ['*'],
      });
      setNewUsername('');
      setNewDisplayName('');
      setNewPassword('');
      setNewProjects('*');
      setNotice('User account created.');
      await loadAdminData();
      onUsersChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create user');
    }
  };

  const handleRoleChange = async (username: string, role: UserRole) => {
    setError(null);
    setNotice(null);
    try {
      await api.adminUpdateUser(username, { role });
      setNotice(`Updated role for ${username} to ${role}.`);
      await loadAdminData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update role');
    }
  };

  const handleToggleDisabled = async (record: AdminUserRecord) => {
    setError(null);
    setNotice(null);
    try {
      await api.adminUpdateUser(record.username, { disabled: !record.disabled });
      setNotice(`${record.disabled ? 'Enabled' : 'Disabled'} ${record.username}.`);
      await loadAdminData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update status');
    }
  };

  const handleDeleteUser = async (username: string) => {
    setError(null);
    setNotice(null);
    try {
      await api.adminDeleteUser(username);
      setNotice(`Deleted user ${username}.`);
      await loadAdminData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete user');
    }
  };

  return (
    <div className="modal-backdrop">
      <div className="modal-card" role="dialog" aria-modal="true" aria-labelledby="admin-modal-title">
        <div className="modal-header">
          <h2 id="admin-modal-title">
            <Users size={16} style={{ verticalAlign: 'middle', marginRight: 6 }} />
            RBAC User &amp; Role Administration
          </h2>
          <button type="button" className="icon-btn" aria-label="Close admin modal" onClick={onClose}>
            <X size={16} />
          </button>
        </div>

        <div className="stack-md">
          {error && (
            <div className="error-box">
              <ShieldAlert size={14} style={{ verticalAlign: 'middle', marginRight: 5 }} />
              {error}
            </div>
          )}
          {notice && <div className="info-banner">{notice}</div>}

          <div className="kv-card">
            <div className="kv-title" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <span>Registered Accounts ({users.length})</span>
              <button type="button" className="btn-secondary-sm" onClick={() => void loadAdminData()} disabled={loading}>
                <RefreshCw size={12} /> Refresh
              </button>
            </div>
            <div className="admin-user-list">
              {users.map((u) => (
                <div key={u.username} className="admin-user-row">
                  <div className="admin-user-meta">
                    <strong>{u.username}</strong>
                    <span className="muted-text">{u.displayName}</span>
                    <span className="muted-text">Projects: {u.allowedProjects.join(', ')}</span>
                  </div>
                  <div className="admin-user-actions">
                    <select
                      aria-label={`Role for ${u.username}`}
                      value={u.role}
                      disabled={u.username === currentUsername}
                      onChange={(e) => void handleRoleChange(u.username, e.target.value as UserRole)}
                    >
                      <option value="viewer">viewer</option>
                      <option value="operator">operator</option>
                      <option value="admin">admin</option>
                    </select>
                    <button
                      type="button"
                      className="btn-secondary-sm"
                      disabled={u.username === currentUsername}
                      onClick={() => void handleToggleDisabled(u)}
                    >
                      {u.disabled ? 'Enable' : 'Disable'}
                    </button>
                    <button
                      type="button"
                      className="btn-secondary-sm"
                      disabled={u.username === currentUsername}
                      aria-label={`Delete ${u.username}`}
                      onClick={() => void handleDeleteUser(u.username)}
                    >
                      <Trash2 size={12} />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>

          <form className="kv-card stack-sm" onSubmit={handleCreateUser}>
            <div className="kv-title">
              <UserPlus size={13} style={{ verticalAlign: 'middle', marginRight: 5 }} />
              Create RBAC Account
            </div>
            <div className="two-col">
              <input
                type="text"
                placeholder="Username (min 3 chars)"
                value={newUsername}
                onChange={(e) => setNewUsername(e.target.value)}
                required
              />
              <input
                type="text"
                placeholder="Display name"
                value={newDisplayName}
                onChange={(e) => setNewDisplayName(e.target.value)}
              />
              <select value={newRole} onChange={(e) => setNewRole(e.target.value as UserRole)}>
                <option value="viewer">viewer (read/AI/impact)</option>
                <option value="operator">operator (+ ingest/delete)</option>
                <option value="admin">admin (+ users/connection)</option>
              </select>
              <input
                type="password"
                placeholder="Initial password (min 8 chars)"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                required
              />
            </div>
            <input
              type="text"
              placeholder="Allowed projects (* or comma-separated e.g. BANKING, DEFAULT)"
              value={newProjects}
              onChange={(e) => setNewProjects(e.target.value)}
            />
            <div className="action-row" style={{ justifyContent: 'flex-end' }}>
              <button type="submit" className="btn-primary-sm" disabled={loading}>
                Create User
              </button>
            </div>
          </form>

          {roles.length > 0 && (
            <div className="kv-card">
              <div className="kv-title">Enforced Permission Matrix</div>
              <ul className="citation-list">
                {roles.map((r) => (
                  <li key={r.role}>
                    <strong>{r.role}</strong>: {r.permissions.join(', ')}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
