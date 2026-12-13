import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Archive,
  CheckCircle2,
  Database,
  FileCode2,
  FolderOpen,
  GitBranch,
  Info,
  UploadCloud,
  X,
} from 'lucide-react';
import { api } from '../api/client';
import type { IngestJobRecord, IngestResponse } from '../types/graph';

interface IngestModalProps {
  open: boolean;
  onClose: () => void;
  onIngestComplete: () => void;
}

type IngestTab = 'samples' | 'files' | 'folder' | 'zip' | 'github' | 'mariadb';

export function IngestModal({ open, onClose, onIngestComplete }: IngestModalProps) {
  const [tab, setTab] = useState<IngestTab>('samples');
  const [includeSchemas, setIncludeSchemas] = useState(true);
  const [files, setFiles] = useState<FileList | null>(null);
  const [folderFiles, setFolderFiles] = useState<FileList | null>(null);
  const [zipFile, setZipFile] = useState<File | null>(null);
  const [repoUrl, setRepoUrl] = useState('');
  const [branch, setBranch] = useState('');
  const [githubToken, setGithubToken] = useState('');
  const [dbHost, setDbHost] = useState('127.0.0.1');
  const [dbPort, setDbPort] = useState('3306');
  const [dbUser, setDbUser] = useState('');
  const [dbPassword, setDbPassword] = useState('');
  const [dbName, setDbName] = useState('');
  const [systemName, setSystemName] = useState('');
  const [ingestKey, setIngestKey] = useState('');
  const [loading, setLoading] = useState(false);
  const [useBackgroundJob, setUseBackgroundJob] = useState(true);
  const [activeJob, setActiveJob] = useState<IngestJobRecord | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [report, setReport] = useState<IngestResponse | null>(null);

  useEffect(() => {
    if (!activeJob || (activeJob.status !== 'queued' && activeJob.status !== 'running')) return;
    let cancelled = false;
    const timer = window.setInterval(() => {
      void api
        .getIngestJob(activeJob.jobId)
        .then((job) => {
          if (cancelled) return;
          setActiveJob(job);
          if (job.status === 'completed') {
            setLoading(false);
            if (job.result) setReport(job.result);
            onIngestComplete();
          } else if (job.status === 'failed' || job.status === 'cancelled') {
            setLoading(false);
            if (job.error) setError(job.error);
          }
        })
        .catch(() => {
          // Keep polling on transient read hiccup
        });
    }, 1000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [activeJob, onIngestComplete]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  if (!open) return null;

  const handleSamples = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.ingestSamples(ingestKey || undefined, includeSchemas);
      setReport(res);
      onIngestComplete();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Sample ingestion failed');
    } finally {
      setLoading(false);
    }
  };

  const handleFilesUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!files || files.length === 0) {
      setError('Select one or more .cbl, .cob, .cpy, or .sql files first.');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await api.ingestFiles(
        files,
        systemName || undefined,
        ingestKey || undefined,
        'upload',
      );
      setReport(res);
      onIngestComplete();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'File upload ingestion failed');
    } finally {
      setLoading(false);
    }
  };

  const handleFolderUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!folderFiles || folderFiles.length === 0) {
      setError('Choose a local project folder first (or use ZIP Upload for large trees).');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await api.ingestFiles(
        folderFiles,
        systemName || undefined,
        ingestKey || undefined,
        'folder',
      );
      setReport(res);
      onIngestComplete();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Local folder ingestion failed');
    } finally {
      setLoading(false);
    }
  };

  const handleZipUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!zipFile) {
      setError('Select a .zip archive containing your COBOL or SQL DDL project.');
      return;
    }
    setLoading(true);
    setError(null);
    setReport(null);
    setActiveJob(null);
    try {
      if (useBackgroundJob && typeof api.submitZipJob === 'function') {
        const job = await api.submitZipJob(zipFile, systemName || undefined, ingestKey || undefined);
        setActiveJob(job);
        return;
      }
      const res = await api.ingestZip(zipFile, systemName || undefined, ingestKey || undefined);
      setReport(res);
      onIngestComplete();
      setLoading(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'ZIP archive ingestion failed');
      setLoading(false);
    }
  };

  const handleGithubSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!repoUrl.trim()) {
      setError('Enter an HTTPS GitHub repository URL (e.g. https://github.com/org/repo).');
      return;
    }
    setLoading(true);
    setError(null);
    setReport(null);
    setActiveJob(null);
    try {
      const payload = {
        repo_url: repoUrl.trim(),
        branch: branch.trim() || undefined,
        system_name: systemName.trim() || undefined,
        access_token: githubToken.trim() || undefined,
      };
      if (useBackgroundJob && typeof api.submitGithubJob === 'function') {
        const job = await api.submitGithubJob(payload, ingestKey || undefined);
        setActiveJob(job);
        setGithubToken('');
        return;
      }
      const res = await api.ingestGithub(payload, ingestKey || undefined);
      setReport(res);
      setGithubToken('');
      onIngestComplete();
      setLoading(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'GitHub repository ingestion failed');
      setLoading(false);
    }
  };

  const handleCancelActiveJob = async () => {
    if (!activeJob) return;
    try {
      const updated = await api.cancelIngestJob(activeJob.jobId, ingestKey || undefined);
      setActiveJob(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to cancel ingestion job');
    }
  };

  const handleMariadbSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!dbUser.trim() || !dbName.trim()) {
      setError('Enter database user and schema name.');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await api.ingestMariadb(
        {
          host: dbHost.trim() || '127.0.0.1',
          port: Number(dbPort) || 3306,
          user: dbUser.trim(),
          password: dbPassword,
          database: dbName.trim(),
          system_name: systemName.trim() || undefined,
        },
        ingestKey || undefined,
      );
      setReport(res);
      setDbPassword('');
      onIngestComplete();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'MariaDB schema introspection failed');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="modal-backdrop">
      <div className="modal-card" role="dialog" aria-modal="true" aria-labelledby="ingest-modal-title">
        <div className="modal-header">
          <h2 id="ingest-modal-title">Project Ingestion Pipeline</h2>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close modal">
            <X size={16} />
          </button>
        </div>

        <p className="muted-text">
          COBOL sources are parsed with ProLeap ANTLR4 COBOL-85 AST analysis and SQL DDL schemas with structured DDL parsing. Entities merge idempotently into Neo4j with full file/line provenance.
        </p>

        <div className="ingest-tabs" role="tablist" aria-label="Ingestion method">
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'samples'}
            className={`ingest-tab ${tab === 'samples' ? 'active' : ''}`}
            onClick={() => {
              setTab('samples');
              setError(null);
            }}
          >
            <Database size={13} /> Bundled Samples
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'files'}
            className={`ingest-tab ${tab === 'files' ? 'active' : ''}`}
            onClick={() => {
              setTab('files');
              setError(null);
            }}
          >
            <FileCode2 size={13} /> Files / SQL
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'folder'}
            className={`ingest-tab ${tab === 'folder' ? 'active' : ''}`}
            onClick={() => {
              setTab('folder');
              setError(null);
            }}
          >
            <FolderOpen size={13} /> Local Folder
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'zip'}
            className={`ingest-tab ${tab === 'zip' ? 'active' : ''}`}
            onClick={() => {
              setTab('zip');
              setError(null);
            }}
          >
            <Archive size={13} /> ZIP Archive
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'github'}
            className={`ingest-tab ${tab === 'github' ? 'active' : ''}`}
            onClick={() => {
              setTab('github');
              setError(null);
            }}
          >
            <GitBranch size={13} /> GitHub URL
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'mariadb'}
            className={`ingest-tab ${tab === 'mariadb' ? 'active' : ''}`}
            onClick={() => {
              setTab('mariadb');
              setError(null);
            }}
          >
            <Database size={13} /> MariaDB Schema
          </button>
        </div>

        {tab === 'samples' && (
          <div className="ingest-section">
            <h3>Bundled Enterprise Banking Samples</h3>
            <p className="muted-text">
              Includes 5 COBOL programs, 2 copybooks, and optional enterprise SQL DDL schema (`BANKING_SCHEMA.sql`) linked to embedded `EXEC SQL` statements.
            </p>
            <label className="checkbox-row">
              <input
                type="checkbox"
                checked={includeSchemas}
                onChange={(e) => setIncludeSchemas(e.target.checked)}
              />
              <span>Include SQL DDL schema (`BANKING_SCHEMA.sql`) &amp; table links</span>
            </label>
            <button type="button" className="btn-primary-sm" disabled={loading} onClick={handleSamples}>
              {loading ? 'Parsing & Ingesting...' : 'Ingest Bundled Enterprise Samples'}
            </button>
          </div>
        )}

        {tab === 'files' && (
          <form onSubmit={handleFilesUpload} className="ingest-section">
            <h3>Upload Source &amp; Schema Files</h3>
            <p className="muted-text">
              Accepts COBOL (<code>.cbl</code>, <code>.cob</code>, <code>.cpy</code>), SQL (<code>.sql</code>, <code>.ddl</code>), Python (<code>.py</code>), JS/TS/HTML (<code>.js</code>, <code>.jsx</code>, <code>.ts</code>, <code>.tsx</code>, <code>.html</code>), Rust (<code>.rs</code>), and manifests (<code>Cargo.toml</code>, <code>package.json</code>). Other extensions are flagged as unsupported.
            </p>
            <input
              type="file"
              multiple
              accept=".cbl,.cob,.cpy,.sql,.ddl,.py,.js,.jsx,.ts,.tsx,.html,.htm,.rs,.toml,.json"
              onChange={(e) => setFiles(e.target.files)}
            />
            {files && files.length > 0 && (
              <div className="muted-text">{files.length} file(s) selected</div>
            )}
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
            <button type="submit" className="btn-primary-sm" disabled={loading}>
              <UploadCloud size={14} /> {loading ? 'Ingesting...' : 'Upload & Parse Selected Files'}
            </button>
          </form>
        )}

        {tab === 'folder' && (
          <form onSubmit={handleFolderUpload} className="ingest-section">
            <h3>Select Local Project Folder</h3>
            <p className="muted-text">
              Uses browser directory selection (`webkitdirectory`) with relative-path preservation. Generated folders such as `node_modules`, `.git`, `target`, and `dist` are skipped automatically; if your browser restricts directory picking, use ZIP Archive.
            </p>
            <input
              type="file"
              multiple
              // Non-standard browser attribute supported by Chromium/Edge/Firefox for directory upload
              {...({ webkitdirectory: '', directory: '' } as Record<string, string>)}
              onChange={(e) => setFolderFiles(e.target.files)}
            />
            {folderFiles && folderFiles.length > 0 && (
              <div className="muted-text">{folderFiles.length} total item(s) selected in folder</div>
            )}
            <div className="two-col">
              <input
                type="text"
                placeholder="Optional System Name (defaults to folder)"
                value={systemName}
                onChange={(e) => setSystemName(e.target.value)}
              />
              <input
                type="password"
                placeholder="Optional X-Ingest-Key"
                value={ingestKey}
                onChange={(e) => setIngestKey(e.target.value)}
              />
            </div>
            <button type="submit" className="btn-primary-sm" disabled={loading}>
              <FolderOpen size={14} /> {loading ? 'Scanning & Ingesting...' : 'Analyze Selected Folder'}
            </button>
          </form>
        )}

        {tab === 'zip' && (
          <form onSubmit={handleZipUpload} className="ingest-section">
            <h3>Upload Project ZIP Archive</h3>
            <p className="muted-text">
              Safely extracts nested directories with ZIP-slip, symlink, archive size (max 25 MB), and entry-count limits; skips unsupported/binary files cleanly.
            </p>
            <input
              type="file"
              accept=".zip"
              onChange={(e) => setZipFile(e.target.files?.[0] ?? null)}
            />
            <div className="two-col">
              <input
                type="text"
                placeholder="Optional System Name"
                value={systemName}
                onChange={(e) => setSystemName(e.target.value)}
              />
              <input
                type="password"
                placeholder="Optional X-Ingest-Key"
                value={ingestKey}
                onChange={(e) => setIngestKey(e.target.value)}
              />
            </div>
            <label className="check-row">
              <input
                type="checkbox"
                checked={useBackgroundJob}
                onChange={(e) => setUseBackgroundJob(e.target.checked)}
              />
              <span>Run as bounded background job (supports up to 5,000 files with progress &amp; cancel)</span>
            </label>
            <button type="submit" className="btn-primary-sm" disabled={loading}>
              <Archive size={14} /> {loading ? 'Extracting & Parsing...' : 'Extract & Ingest ZIP'}
            </button>
          </form>
        )}

        {tab === 'github' && (
          <form onSubmit={handleGithubSubmit} className="ingest-section">
            <h3>Analyze GitHub Repository</h3>
            <p className="muted-text">
              Performs a shallow read-only clone (`git clone --depth 1`) over HTTPS, excludes generated directories, resolves branch &amp; commit SHA, and keeps tokens server-side in memory only.
            </p>
            <input
              type="url"
              placeholder="https://github.com/owner/repository"
              value={repoUrl}
              onChange={(e) => setRepoUrl(e.target.value)}
            />
            <div className="two-col">
              <input
                type="text"
                placeholder="Optional Branch / Tag (default: repo HEAD)"
                value={branch}
                onChange={(e) => setBranch(e.target.value)}
              />
              <input
                type="password"
                placeholder="Optional X-Ingest-Key (if enabled)"
                value={ingestKey}
                onChange={(e) => setIngestKey(e.target.value)}
              />
            </div>
            <div className="two-col">
              <input
                type="text"
                placeholder="Optional System Name (defaults to repo)"
                value={systemName}
                onChange={(e) => setSystemName(e.target.value)}
              />
              <input
                type="password"
                placeholder="Optional GitHub PAT (private repos only)"
                value={githubToken}
                onChange={(e) => setGithubToken(e.target.value)}
                autoComplete="off"
              />
            </div>
            <label className="check-row">
              <input
                type="checkbox"
                checked={useBackgroundJob}
                onChange={(e) => setUseBackgroundJob(e.target.checked)}
              />
              <span>Run as bounded background job (supports up to 5,000 files with progress &amp; cancel)</span>
            </label>
            <button type="submit" className="btn-primary-sm" disabled={loading}>
              <GitBranch size={14} /> {loading ? 'Cloning & Analyzing...' : 'Clone & Ingest Repository'}
            </button>
          </form>
        )}

        {activeJob && (
          <div className="kv-card stack-sm" data-testid="async-job-progress">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
              <strong>
                Job {activeJob.jobId} ({activeJob.projectName}) — {activeJob.status.toUpperCase()}
              </strong>
              {(activeJob.status === 'queued' || activeJob.status === 'running') && (
                <button type="button" className="btn-secondary-sm" onClick={() => void handleCancelActiveJob()}>
                  Cancel Job
                </button>
              )}
            </div>
            <div className="muted-text">
              Stage: {activeJob.stage} &bull; {activeJob.processedFiles}/{activeJob.discoveredFiles || '?'} files ({activeJob.percent}%)
              {activeJob.currentFile ? ` • ${activeJob.currentFile}` : ''}
            </div>
          </div>
        )}

        {tab === 'mariadb' && (
          <form onSubmit={handleMariadbSubmit} className="ingest-section">
            <h3>Introspect MariaDB / MySQL Schema (Read-Only)</h3>
            <p className="muted-text">
              Queries only <code>information_schema</code> in a read-only transaction (no customer rows read, credentials stay in memory only).
            </p>
            <div className="two-col">
              <input type="text" placeholder="Host (127.0.0.1)" value={dbHost} onChange={(e) => setDbHost(e.target.value)} />
              <input type="text" placeholder="Port (3306)" value={dbPort} onChange={(e) => setDbPort(e.target.value)} />
            </div>
            <div className="two-col">
              <input type="text" placeholder="Database User" value={dbUser} onChange={(e) => setDbUser(e.target.value)} />
              <input
                type="password"
                placeholder="Password"
                value={dbPassword}
                onChange={(e) => setDbPassword(e.target.value)}
                autoComplete="off"
              />
            </div>
            <div className="two-col">
              <input type="text" placeholder="Database Name (e.g. ceramicstudio)" value={dbName} onChange={(e) => setDbName(e.target.value)} />
              <input
                type="text"
                placeholder="Project / System Namespace"
                value={systemName}
                onChange={(e) => setSystemName(e.target.value)}
              />
            </div>
            <button type="submit" className="btn-primary-sm" disabled={loading}>
              <Database size={14} /> {loading ? 'Introspecting Schema...' : 'Introspect MariaDB Schema'}
            </button>
          </form>
        )}

        {error && <div className="error-box">{error}</div>}

        {report && (
          <div className="ingest-report">
            <div className="report-summary">
              Processed {report.processed}: <strong>{report.succeeded} succeeded</strong>,{' '}
              <strong>{report.failed} failed</strong>
              {typeof report.skippedUnsupportedCount === 'number' && report.skippedUnsupportedCount > 0 && (
                <span> • {report.skippedUnsupportedCount} unsupported skipped</span>
              )}
              {typeof report.copybooksFound === 'number' && report.copybooksFound > 0 && (
                <span> • {report.copybooksFound} copybook(s)</span>
              )}
              {report.branch && report.commit && (
                <div className="muted-text" style={{ marginTop: 4 }}>
                  Origin: {report.origin} • Branch: <code>{report.branch}</code> • Commit:{' '}
                  <code>{report.commit}</code>
                </div>
              )}
            </div>
            <ul>
              {report.results.map((r, i) => (
                <li key={`${r.file}-${i}`} className={r.status === 'ok' ? 'ok' : r.status === 'skipped' ? 'warn' : 'err'}>
                  {r.status === 'ok' ? (
                    <CheckCircle2 size={14} />
                  ) : r.status === 'skipped' ? (
                    <Info size={14} />
                  ) : (
                    <AlertTriangle size={14} />
                  )}
                  <div>
                    <strong>{r.relativePath || r.file}</strong>{' '}
                    {r.programId ? `(${r.programId})` : r.language ? `[${r.language}]` : ''}
                    {r.status === 'ok' && r.counts && (
                      <div className="muted-text">
                        {'tables' in r.counts
                          ? `Tables: ${r.counts.tables ?? 0}, Columns: ${r.counts.columns ?? 0}, FKs: ${r.counts.foreignKeys ?? 0}, Views: ${r.counts.views ?? 0}, Procedures: ${r.counts.procedures ?? 0}${typeof r.counts.triggers === 'number' ? `, Triggers: ${r.counts.triggers}` : ''}`
                          : 'functions' in r.counts
                            ? `Classes: ${r.counts.classes ?? 0}, Functions: ${r.counts.functions ?? 0}, Endpoints: ${r.counts.endpoints ?? 0}, Imports: ${r.counts.imports ?? 0}`
                            : `Sections: ${r.counts.sections ?? 0}, Paragraphs: ${r.counts.paragraphs ?? 0}, Variables: ${r.counts.variables ?? 0}, Calls: ${r.counts.calls ?? 0}, Rules: ${r.counts.businessRules ?? 0}`}
                        {r.counts.unsupportedConstructs ? ` • Flagged EXEC blocks: ${r.counts.unsupportedConstructs}` : ''}
                      </div>
                    )}
                    {r.status !== 'ok' && r.error && <div className="err-text">{r.error}</div>}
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
