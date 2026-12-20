import { useCallback, useEffect, useState } from 'react';
import { Activity, Check, Download, Edit3, Link2, RefreshCw, Shield, Trash2, UserCheck, UserX, X } from 'lucide-react';
import { api } from '../api/client';
import type { UserRole } from '../types/graph';

interface LiveCollabModalProps {
  open: boolean;
  role: UserRole;
  selectedNode?: { id: string; label: string; projectName?: string } | null;
  onClose: () => void;
}

export function LiveCollabModal({ open, role, selectedNode, onClose }: LiveCollabModalProps) {
  const [links, setLinks] = useState<Array<{ id: string; admin_username: string; operator_username?: string; status: string }>>([]);
  const [shares, setShares] = useState<Array<{ token: string; nodeId: string; nodeLabel: string; projectName: string; revoked: boolean }>>([]);
  const [events, setEvents] = useState<Array<{ id: string; actor: string; action: string; target: string; silent: boolean }>>([]);
  const [targetOperator, setTargetOperator] = useState('');
  const [noteDraft, setNoteDraft] = useState('');
  const [loading, setLoading] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const shareRes = await api.collabListShares();
      setShares(shareRes.shares);
      if (role === 'admin' || role === 'operator') {
        const linkRes = await api.collabListLinks();
        setLinks(linkRes.links);
      }
      if (role === 'admin') {
        const actRes = await api.collabGetActivity();
        setEvents(actRes.events);
      }
      if (selectedNode) {
        const nRes = await api.collabGetNodeNote(selectedNode.id);
        setNoteDraft(nRes.note);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load workspace collaboration data');
    } finally {
      setLoading(false);
    }
  }, [role, selectedNode]);

  useEffect(() => {
    if (!open) return;
    void loadAll();
  }, [open, loadAll]);

  if (!open) return null;

  const handleRequestLink = async () => {
    if (!targetOperator.trim()) return;
    setError(null);
    setNotice(null);
    try {
      await api.collabRequestLink(targetOperator.trim());
      setTargetOperator('');
      setNotice('Opt-in link request sent. Operator must explicitly click Allow / Accept.');
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Request failed');
    }
  };

  const handleSaveNote = async () => {
    if (!selectedNode) return;
    setError(null);
    setNotice(null);
    try {
      await api.collabSaveNodeNote(selectedNode.id, noteDraft, selectedNode.projectName);
      setNotice(
        role === 'admin'
          ? `Silently saved note on "${selectedNode.label}" (zero metadata exposed to non-admins).`
          : `Saved note on "${selectedNode.label}".`,
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save note');
    }
  };

  const handleExportAudit = async () => {
    try {
      const data = await api.collabExportActivity();
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `graphtrace-audit-${data.integritySha256.slice(0, 12)}.json`;
      a.click();
      URL.revokeObjectURL(url);
      setNotice(`Exported audit log (SHA-256: ${data.integritySha256.slice(0, 16)}…).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Audit export failed');
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-card" role="dialog" aria-modal="true" aria-label="Workspace Collaboration" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 640 }}>
        <div className="modal-header">
          <h2>
            <Shield size={16} style={{ verticalAlign: 'middle', marginRight: 6 }} />
            Workspace Collaboration ({role})
          </h2>
          <div style={{ display: 'flex', gap: 6 }}>
            <button type="button" className="btn-secondary-sm" onClick={() => void loadAll()} disabled={loading}>
              <RefreshCw size={12} /> Refresh
            </button>
            <button type="button" className="icon-btn" aria-label="Close collaboration modal" onClick={onClose}>
              <X size={16} />
            </button>
          </div>
        </div>

        <div className="stack-md">
          {error && <div className="error-box">{error}</div>}
          {notice && <div className="info-banner">{notice}</div>}

          {(role === 'admin' || role === 'operator') && (
            <div className="kv-card stack-sm">
              <div className="kv-title">
                <Link2 size={13} style={{ verticalAlign: 'middle', marginRight: 5 }} />
                Opt-In Admin–Operator Links (1 Admin → Many Operators)
              </div>
              {role === 'admin' && (
                <div className="action-row" style={{ gap: 8 }}>
                  <input
                    type="text"
                    placeholder="Operator username to request link"
                    value={targetOperator}
                    onChange={(e) => setTargetOperator(e.target.value)}
                  />
                  <button type="button" className="btn-primary-sm" onClick={() => void handleRequestLink()}>
                    <UserCheck size={13} /> Request
                  </button>
                </div>
              )}
              {links.length === 0 ? (
                <div className="muted-text" style={{ fontSize: 12 }}>No links or pending requests.</div>
              ) : (
                <ul className="citation-list">
                  {links.map((lnk) => (
                    <li key={lnk.id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                      <span>
                        <strong>{role === 'admin' ? lnk.operator_username || '(open invite)' : lnk.admin_username}</strong> — {lnk.status}
                      </span>
                      {role === 'admin' && lnk.operator_username && (lnk.status === 'linked' || lnk.status === 'pending') && (
                        <button type="button" className="btn-secondary-sm" onClick={() => void api.collabRevokeLink(lnk.operator_username!).then(loadAll)}>
                          <UserX size={11} /> Revoke
                        </button>
                      )}
                      {role === 'operator' && lnk.status === 'pending' && (
                        <span style={{ display: 'flex', gap: 6 }}>
                          <button type="button" className="btn-primary-sm" onClick={() => void api.collabAcceptLink({ link_id: lnk.id }).then(loadAll)}>
                            <Check size={11} /> Accept
                          </button>
                          <button type="button" className="btn-secondary-sm" onClick={() => void api.collabDeclineLink(lnk.id).then(loadAll)}>
                            Decline
                          </button>
                        </span>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}

          {selectedNode && (role === 'admin' || role === 'operator') && (
            <div className="kv-card stack-sm">
              <div className="kv-title">
                <Edit3 size={13} style={{ verticalAlign: 'middle', marginRight: 5 }} />
                {role === 'admin' ? `Silent Edit Note — ${selectedNode.label}` : `Edit Note — ${selectedNode.label}`}
              </div>
              <input type="text" placeholder="Add node note..." value={noteDraft} onChange={(e) => setNoteDraft(e.target.value)} />
              <div className="action-row" style={{ gap: 8 }}>
                <button type="button" className="btn-primary-sm" onClick={() => void handleSaveNote()}>
                  {role === 'admin' ? 'Save Silent Edit' : 'Save Note'}
                </button>
                {role === 'admin' && (
                  <button
                    type="button"
                    className="btn-secondary-sm"
                    onClick={() => void api.collabCreateShare({ node_id: selectedNode.id, node_label: selectedNode.label, project_name: selectedNode.projectName }).then(loadAll)}
                  >
                    <Link2 size={12} /> Share Link
                  </button>
                )}
              </div>
            </div>
          )}

          <div className="kv-card stack-sm">
            <div className="kv-title">Share Links ({shares.length})</div>
            {shares.length === 0 ? (
              <div className="muted-text" style={{ fontSize: 12 }}>No active shared links.</div>
            ) : (
              <ul className="citation-list">
                {shares.map((s) => (
                  <li key={s.token} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                    <span>
                      <strong>{s.nodeLabel}</strong> ({s.projectName || 'workspace'}) {s.revoked ? '[revoked]' : ''}
                    </span>
                    {role === 'admin' && !s.revoked && (
                      <button type="button" className="btn-secondary-sm" onClick={() => void api.collabRevokeShare(s.token).then(loadAll)}>
                        <Trash2 size={11} /> Revoke
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </div>

          {role === 'admin' && (
            <div className="kv-card stack-sm">
              <div className="kv-title" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span>
                  <Activity size={13} style={{ verticalAlign: 'middle', marginRight: 5 }} />
                  Admin-Only Activity ({events.length})
                </span>
                <button type="button" className="btn-secondary-sm" onClick={() => void handleExportAudit()}>
                  <Download size={11} /> Export SHA-256
                </button>
              </div>
              {events.length === 0 ? (
                <div className="muted-text" style={{ fontSize: 12 }}>No linked operator or silent admin activity yet.</div>
              ) : (
                <ul className="citation-list">
                  {events.slice(0, 15).map((evt) => (
                    <li key={evt.id}>
                      <strong>{evt.actor}</strong>: {evt.action} — <em>{evt.target}</em>
                      {evt.silent ? ' (silent)' : ''}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
