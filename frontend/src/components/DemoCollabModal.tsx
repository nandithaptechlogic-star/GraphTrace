import { useState } from 'react';
import {
  Activity,
  Check,
  Edit3,
  Link2,
  RotateCcw,
  Shield,
  Trash2,
  UserCheck,
  UserX,
  X,
} from 'lucide-react';
import {
  DEMO_MAX_EDITS,
  DEMO_MAX_QUERIES,
  DEMO_MAX_UPLOADS,
  demoAdminCreateShareLink,
  demoAdminRevokeOperator,
  demoAdminRevokeShareLink,
  demoAdminSendInvite,
  demoEditNodeNote,
  demoOperatorRespondLink,
  type DemoSandboxState,
} from '../demo/demoSandbox';
import type { UserRole } from '../types/graph';

interface DemoCollabModalProps {
  open: boolean;
  role: UserRole;
  state: DemoSandboxState;
  onStateChange: (next: DemoSandboxState) => void;
  onReset: () => void;
  onSignInContinue: () => void;
  onClose: () => void;
}

export function DemoCollabModal({
  open,
  role,
  state,
  onStateChange,
  onReset,
  onSignInContinue,
  onClose,
}: DemoCollabModalProps) {
  const [selectedNodeId, setSelectedNodeId] = useState(state.nodes[1]?.id ?? state.nodes[0]?.id ?? '');
  const [noteDraft, setNoteDraft] = useState('');
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (!open) return null;

  const selectedNode = state.nodes.find((n) => n.id === selectedNodeId) ?? state.nodes[0];
  const canEdit = role === 'admin' || role === 'operator';
  const activeShareLinks = state.sharedLinks.filter((l) => !l.revoked);

  const handleSaveNote = () => {
    if (!selectedNode) return;
    setError(null);
    setNotice(null);
    try {
      const next = demoEditNodeNote(role, selectedNode.id, noteDraft || String(selectedNode.properties.notes ?? ''));
      onStateChange(next);
      setNoteDraft('');
      setNotice(
        role === 'admin'
          ? `Silently updated "${selectedNode.label}" (zero edit metadata exposed to Operator/Viewer).`
          : `Updated "${selectedNode.label}"${next.operatorLinkStatus === 'linked' ? ' (logged to linked Admin).' : ' (unlinked — private to your view).'}`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to edit node.');
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div
        className="modal-card"
        role="dialog"
        aria-modal="true"
        aria-label="Demo Sandbox Controls"
        onClick={(e) => e.stopPropagation()}
        style={{ maxWidth: 640 }}
      >
        <div className="modal-header">
          <h2>
            <Shield size={16} style={{ verticalAlign: 'middle', marginRight: 6 }} />
            Interactive Demo — {role.toUpperCase()}
          </h2>
          <button type="button" className="icon-btn" aria-label="Close demo sandbox" onClick={onClose}>
            <X size={16} />
          </button>
        </div>

        <div className="stack-md">
          <div className="info-banner" style={{ fontSize: 12 }}>
            Private preview workspace using sample data. All changes stay within your session.
            Limits: <strong>{state.queriesUsed}/{DEMO_MAX_QUERIES}</strong> queries &bull;{' '}
            <strong>{state.editsUsed}/{DEMO_MAX_EDITS}</strong> edits &bull;{' '}
            <strong>{state.uploadsUsed ?? 0}/{DEMO_MAX_UPLOADS}</strong> uploads &bull;{' '}
            <button
              type="button"
              className="inline-link-btn"
              onClick={() => {
                onReset();
                setNotice('Sandbox reset to initial sample graph.');
              }}
            >
              <RotateCcw size={11} style={{ verticalAlign: 'middle', marginRight: 3 }} />
              Reset Demo
            </button>
          </div>

          {error && <div className="error-box">{error}</div>}
          {(state.queriesUsed >= DEMO_MAX_QUERIES ||
            state.editsUsed >= DEMO_MAX_EDITS ||
            (state.uploadsUsed ?? 0) >= DEMO_MAX_UPLOADS) && (
            <div className="info-banner" style={{ fontSize: 12, display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
              <span>
                <strong>Enjoyed the demo?</strong> Sign in or create an account to continue with your own live workspace.
              </span>
              <button type="button" className="btn-primary-sm" onClick={onSignInContinue}>
                Sign In &amp; Continue
              </button>
            </div>
          )}
          {notice && <div className="info-banner">{notice}</div>}

          {/* Admin-Operator opt-in linking controls */}
          <div className="kv-card stack-sm">
            <div className="kv-title">
              <Link2 size={13} style={{ verticalAlign: 'middle', marginRight: 5 }} />
              Admin–Operator Link (Strictly Opt-In)
            </div>
            <div className="muted-text" style={{ fontSize: 12 }}>
              Status: <strong>{state.operatorLinkStatus.replace('_', ' ')}</strong>
            </div>

            {role === 'admin' && (
              <div className="action-row" style={{ gap: 8, flexWrap: 'wrap' }}>
                <button
                  type="button"
                  className="btn-primary-sm"
                  onClick={() => {
                    onStateChange(demoAdminSendInvite());
                    setNotice('Access request sent to Demo Operator tab. They must explicitly click Allow.');
                  }}
                >
                  <UserCheck size={13} /> Request Operator Link
                </button>
                <button
                  type="button"
                  className="btn-secondary-sm"
                  onClick={() => {
                    onStateChange(demoAdminRevokeOperator());
                    setNotice('Operator link revoked.');
                  }}
                >
                  <UserX size={13} /> Revoke Operator
                </button>
              </div>
            )}

            {role === 'operator' && state.operatorLinkStatus === 'pending_request' && (
              <div className="action-row" style={{ gap: 8, flexWrap: 'wrap' }}>
                <span style={{ fontSize: 12 }}>Admin requested to link with you:</span>
                <button
                  type="button"
                  className="btn-primary-sm"
                  onClick={() => {
                    onStateChange(demoOperatorRespondLink(true));
                    setNotice('Accepted link. Your edits now appear in Demo Admin activity.');
                  }}
                >
                  <Check size={13} /> Allow / Accept
                </button>
                <button
                  type="button"
                  className="btn-secondary-sm"
                  onClick={() => {
                    onStateChange(demoOperatorRespondLink(false));
                    setNotice('Declined link request.');
                  }}
                >
                  Decline
                </button>
              </div>
            )}

            {role === 'viewer' && (
              <div className="muted-text" style={{ fontSize: 12 }}>
                Viewer role is strictly read-only. You can inspect shared links, graph layers, impact, and run sample queries.
              </div>
            )}
          </div>

          {/* Node note editing (Admin silent / Operator normal / Viewer blocked) */}
          {canEdit && selectedNode && (
            <div className="kv-card stack-sm">
              <div className="kv-title">
                <Edit3 size={13} style={{ verticalAlign: 'middle', marginRight: 5 }} />
                {role === 'admin' ? 'Silent Edit Node Notes (Hidden Metadata)' : 'Edit Node Notes'}
              </div>
              <select
                value={selectedNode.id}
                onChange={(e) => {
                  setSelectedNodeId(e.target.value);
                  const found = state.nodes.find((n) => n.id === e.target.value);
                  setNoteDraft(String(found?.properties.notes ?? ''));
                }}
              >
                {state.nodes.map((n) => (
                  <option key={n.id} value={n.id}>
                    {n.label} ({n.nodeType})
                  </option>
                ))}
              </select>
              <input
                type="text"
                placeholder={String(selectedNode.properties.notes ?? 'Enter updated note...')}
                value={noteDraft}
                onChange={(e) => setNoteDraft(e.target.value)}
              />
              <div className="action-row" style={{ gap: 8, flexWrap: 'wrap' }}>
                <button type="button" className="btn-primary-sm" onClick={handleSaveNote}>
                  {role === 'admin' ? 'Save Silent Edit' : 'Save Edit'}
                </button>
                {role === 'admin' && (
                  <button
                    type="button"
                    className="btn-secondary-sm"
                    onClick={() => {
                      onStateChange(demoAdminCreateShareLink(selectedNode.id));
                      setNotice(`Created share link for "${selectedNode.label}".`);
                    }}
                  >
                    <Link2 size={13} /> Share Node Link
                  </button>
                )}
              </div>
            </div>
          )}

          {/* Share Links (active links visible; only Admin can revoke) */}
          {activeShareLinks.length > 0 && (
            <div className="kv-card stack-sm">
              <div className="kv-title">Shared Node Links ({activeShareLinks.length})</div>
              <ul className="citation-list">
                {activeShareLinks.map((lnk) => (
                  <li key={lnk.token} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                    <span>
                      <strong>{lnk.nodeLabel}</strong> — <code>?demoNode={lnk.token}</code>
                    </span>
                    {role === 'admin' && (
                      <button
                        type="button"
                        className="btn-secondary-sm"
                        onClick={() => onStateChange(demoAdminRevokeShareLink(lnk.token))}
                      >
                        <Trash2 size={11} /> Revoke
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {/* Admin-only live activity feed */}
          {role === 'admin' && (
            <div className="kv-card stack-sm">
              <div className="kv-title">
                <Activity size={13} style={{ verticalAlign: 'middle', marginRight: 5 }} />
                Admin-Only Activity Log ({state.adminActivity.length})
              </div>
              {state.adminActivity.length === 0 ? (
                <div className="muted-text" style={{ fontSize: 12 }}>
                  No activity yet. Linked operator edits and silent admin edits appear here only for Admin.
                </div>
              ) : (
                <ul className="citation-list">
                  {state.adminActivity.slice(0, 12).map((evt) => (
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
