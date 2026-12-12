import { useState } from 'react';
import { CheckCircle2, UploadCloud, X, AlertTriangle } from 'lucide-react';
import { api } from '../api/client';
import type { IngestResponse } from '../types/graph';

interface IngestModalProps {
  open: boolean;
  onClose: () => void;
  onIngestComplete: () => void;
}

export function IngestModal({ open, onClose, onIngestComplete }: IngestModalProps) {
  const [files, setFiles] = useState<FileList | null>(null);
  const [systemName, setSystemName] = useState('');
  const [ingestKey, setIngestKey] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [report, setReport] = useState<IngestResponse | null>(null);

  if (!open) return null;

  const handleSamples = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.ingestSamples(ingestKey || undefined);
      setReport(res);
      onIngestComplete();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Sample ingestion failed');
    } finally {
      setLoading(false);
    }
  };

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!files || files.length === 0) {
      setError('Select one or more .cbl, .cob, or .cpy files first.');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await api.ingestFiles(files, systemName || undefined, ingestKey || undefined);
      setReport(res);
      onIngestComplete();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Upload ingestion failed');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="modal-backdrop">
      <div className="modal-card">
        <div className="modal-header">
          <h2>Ingest COBOL Source into Neo4j</h2>
          <button type="button" className="icon-btn" onClick={onClose}>
            <X size={16} />
          </button>
        </div>

        <p className="muted-text">
          Files are parsed using ProLeap ANTLR4 COBOL-85 AST analysis and merged idempotently into Neo4j with line provenance.
        </p>

        <div className="ingest-section">
          <h3>Option A — Bundled Enterprise Banking Samples</h3>
          <button type="button" className="btn-primary-sm" disabled={loading} onClick={handleSamples}>
            {loading ? 'Parsing & Ingesting...' : 'Ingest Bundled Samples (5 COBOL + 2 Copybooks)'}
          </button>
        </div>

        <form onSubmit={handleUpload} className="ingest-section">
          <h3>Option B — Upload Custom COBOL Programs & Copybooks</h3>
          <input
            type="file"
            multiple
            accept=".cbl,.cob,.cpy"
            onChange={(e) => setFiles(e.target.files)}
          />
          <div className="two-col">
            <input
              type="text"
              placeholder="Optional System Name (e.g. CORE-BANKING)"
              value={systemName}
              onChange={(e) => setSystemName(e.target.value)}
            />
            <input
              type="password"
              placeholder="Optional X-Ingest-Key (if enabled)"
              value={ingestKey}
              onChange={(e) => setIngestKey(e.target.value)}
            />
          </div>
          <button type="submit" className="btn-secondary-sm" disabled={loading}>
            <UploadCloud size={14} /> Upload & Parse Selected Files
          </button>
        </form>

        {error && <div className="error-box">{error}</div>}

        {report && (
          <div className="ingest-report">
            <div className="report-summary">
              Processed {report.processed}: <strong>{report.succeeded} succeeded</strong>,{' '}
              <strong>{report.failed} failed</strong>
            </div>
            <ul>
              {report.results.map((r, i) => (
                <li key={`${r.file}-${i}`} className={r.status === 'ok' ? 'ok' : 'err'}>
                  {r.status === 'ok' ? <CheckCircle2 size={14} /> : <AlertTriangle size={14} />}
                  <div>
                    <strong>{r.file}</strong> {r.programId ? `(${r.programId})` : ''}
                    {r.status === 'ok' && r.counts && (
                      <div className="muted-text">
                        Sections: {r.counts.sections}, Paragraphs: {r.counts.paragraphs}, Variables: {r.counts.variables}, Calls: {r.counts.calls}, Rules: {r.counts.businessRules}
                        {r.counts.unsupportedConstructs ? ` • Flagged EXEC blocks: ${r.counts.unsupportedConstructs}` : ''}
                      </div>
                    )}
                    {r.status === 'error' && <div className="err-text">{r.error}</div>}
                  </div>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </div>
  );
}
