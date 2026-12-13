import { useEffect } from 'react';
import { Database, ShieldCheck, X } from 'lucide-react';
import type { Neo4jConnectionInfo } from '../types/graph';

interface Neo4jStatusModalProps {
  open: boolean;
  info: Neo4jConnectionInfo | null;
  onClose: () => void;
  onRefresh: () => void;
}

export function Neo4jStatusModal({ open, info, onClose, onRefresh }: Neo4jStatusModalProps) {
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
    <div className="modal-backdrop">
      <div className="modal-card" role="dialog" aria-modal="true" aria-labelledby="neo4j-modal-title">
        <div className="modal-header">
          <h2 id="neo4j-modal-title">
            <Database size={16} style={{ verticalAlign: 'middle', marginRight: 6 }} />
            Live Neo4j Connection &amp; Schema
          </h2>
          <button type="button" className="icon-btn" onClick={onClose}>
            <X size={16} />
          </button>
        </div>

        {!info ? (
          <div className="muted-box">Querying Neo4j connection status...</div>
        ) : (
          <div className="stack-md">
            <div className="kv-card">
              <div className="kv-title">Connection &amp; Access Guardrails</div>
              <div className="kv-grid">
                <span>Status</span>
                <strong>{info.connected ? 'Connected' : `Disconnected (${info.error ?? 'error'})`}</strong>
                <span>Protocol</span>
                <strong>{info.uri_scheme ?? 'bolt'}</strong>
                <span>Database</span>
                <strong>{info.database}</strong>
                {info.edition && (
                  <>
                    <span>Edition</span>
                    <strong>{info.edition}</strong>
                  </>
                )}
                <span>Read Mode</span>
                <strong>
                  <ShieldCheck size={13} style={{ verticalAlign: 'middle', marginRight: 4 }} />
                  {info.readAccessMode} ({info.readUser ?? 'configured'})
                </strong>
                {info.privilegeModel && (
                  <>
                    <span>Privilege Guard</span>
                    <strong>{info.privilegeModel}</strong>
                  </>
                )}
                <span>Constraints</span>
                <strong>{info.constraintsCount} active schema constraints</strong>
              </div>
            </div>

            <div className="two-col">
              <div className="kv-card">
                <div className="kv-title">Node Labels ({info.labels.length})</div>
                <ul className="citation-list">
                  {info.labels.map((l) => (
                    <li key={l.label}>
                      <strong>{l.label}</strong>: {l.count}
                    </li>
                  ))}
                </ul>
              </div>
              <div className="kv-card">
                <div className="kv-title">Relationship Types ({info.relationshipTypes.length})</div>
                <ul className="citation-list">
                  {info.relationshipTypes.map((r) => (
                    <li key={r.type}>
                      <strong>{r.type}</strong>: {r.count}
                    </li>
                  ))}
                </ul>
              </div>
            </div>

            <div className="action-row" style={{ justifyContent: 'flex-end' }}>
              <button type="button" className="btn-secondary-sm" onClick={onRefresh}>
                Refresh Live Status
              </button>
              <button type="button" className="btn-primary-sm" onClick={onClose}>
                Close
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
