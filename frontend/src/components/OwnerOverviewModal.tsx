import { useCallback, useEffect, useState } from 'react';
import { RefreshCw, Shield, X } from 'lucide-react';
import { api } from '../api/client';

interface OwnerOverviewModalProps {
  open: boolean;
  onClose: () => void;
}

export function OwnerOverviewModal({ open, onClose }: OwnerOverviewModalProps) {
  const [data, setData] = useState<{
    totalUsers: number;
    countsByRole: Record<string, number>;
    companies: Array<{ company: string; admins: number; operators: number; viewers: number; total: number }>;
  } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      setData(await api.platformOverview());
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load platform overview');
    }
  }, []);

  useEffect(() => {
    if (!open) return;
    void load();
  }, [open, load]);

  if (!open) return null;

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-card" role="dialog" aria-modal="true" aria-label="Platform Overview" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 620 }}>
        <div className="modal-header">
          <h2>
            <Shield size={16} style={{ verticalAlign: 'middle', marginRight: 6 }} />
            Platform Owner Overview (Metadata Only)
          </h2>
          <div style={{ display: 'flex', gap: 6 }}>
            <button type="button" className="btn-secondary-sm" onClick={() => void load()}>
              <RefreshCw size={12} /> Refresh
            </button>
            <button type="button" className="icon-btn" aria-label="Close platform overview" onClick={onClose}>
              <X size={16} />
            </button>
          </div>
        </div>

        <div className="stack-md">
          <div className="info-banner" style={{ fontSize: 12 }}>
            Strictly privacy-isolated: shows registered user counts and companies only. Tenant files, graphs, and notes are inaccessible (<code>403</code>).
          </div>
          {error && <div className="error-box">{error}</div>}
          {data && (
            <>
              <div className="kv-card">
                <div className="kv-title">Registered Accounts ({data.totalUsers})</div>
                <div className="kv-grid">
                  <span>Admins</span><strong>{data.countsByRole.admin ?? 0}</strong>
                  <span>Operators</span><strong>{data.countsByRole.operator ?? 0}</strong>
                  <span>Viewers</span><strong>{data.countsByRole.viewer ?? 0}</strong>
                </div>
              </div>
              <div className="kv-card">
                <div className="kv-title">Companies ({data.companies.length})</div>
                <ul className="citation-list">
                  {data.companies.map((c) => (
                    <li key={c.company}>
                      <strong>{c.company}</strong> — {c.admins} admin(s), {c.operators} operator(s), {c.viewers} viewer(s) ({c.total} total)
                    </li>
                  ))}
                </ul>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
