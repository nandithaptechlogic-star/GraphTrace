import { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  Archive,
  CheckCircle2,
  ChevronDown,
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

type IngestTab = 'github' | 'zip' | 'folder' | 'files' | 'mariadb';

const IGNORED_FOLDER_SEGMENTS = new Set([
  '.git',
  'node_modules',
  'dist',
  'build',
  'target',
  '__pycache__',
  '.venv',
  'venv',
  'site-packages',
  '.next',
  '.idea',
  '.vscode',
  'coverage',
  '.pytest_cache',
]);

const SUPPORTED_EXT_RE = /\.(cbl|cob|cpy|sql|ddl|py|js|jsx|ts|tsx|html|htm|rs)$/i;
const MANIFEST_RE = /^(package\.json|cargo\.toml)$/i;

function isSupportedFolderFile(file: File): boolean {
  const rel = (file as File & { webkitRelativePath?: string }).webkitRelativePath || file.name;
  const segments = rel.replace(/\\/g, '/').split('/');
  if (segments.slice(0, -1).some((seg) => IGNORED_FOLDER_SEGMENTS.has(seg))) {
    return false;
  }
  const base = segments[segments.length - 1] ?? file.name;
  return file.size > 0 && (SUPPORTED_EXT_RE.test(base) || MANIFEST_RE.test(base));
}

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function IngestModal({ open, onClose, onIngestComplete }: IngestModalProps) {
  const [tab, setTab] = useState<IngestTab>('github');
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

  const folderSummary = useMemo(() => {
    if (!folderFiles || folderFiles.length === 0) return null;
    const all = Array.from(folderFiles);
    const valid = all.filter(isSupportedFolderFile);
    const firstPath = (all[0] as File & { webkitRelativePath?: string }).webkitRelativePath || '';
    const rootName = firstPath.split('/')[0] || 'Selected folder';
    return {
      rootName,
      total: all.length,
      valid,
      skipped: all.length - valid.length,
    };
  }, [folderFiles]);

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

  const switchTab = (next: IngestTab) => {
    setTab(next);
    setError(null);
  };

  const handleFilesUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!files || files.length === 0) {
      setError('Choose one or more source or SQL files.');
      return;
    }
    setLoading(true);
    setError(null);
    setReport(null);
    try {
      const res = await api.ingestFiles(
        files,
        systemName.trim() || undefined,
        ingestKey.trim() || undefined,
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
    if (!folderSummary || folderSummary.total === 0) {
      setError('Select a local project folder.');
      return;
    }
    if (folderSummary.valid.length === 0) {
      setError(`No supported source or SQL files found in "${folderSummary.rootName}".`);
      return;
    }
    setLoading(true);
    setError(null);
    setReport(null);
    try {
      const res = await api.ingestFiles(
        folderSummary.valid,
        systemName.trim() || undefined,
        ingestKey.trim() || undefined,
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
      setError('Select a .zip archive to extract and analyze.');
      return;
    }
    setLoading(true);
    setError(null);
    setReport(null);
    setActiveJob(null);
    try {
      if (useBackgroundJob && typeof api.submitZipJob === 'function') {
        const job = await api.submitZipJob(zipFile, systemName.trim() || undefined, ingestKey.trim() || undefined);
        setActiveJob(job);
        return;
      }
      const res = await api.ingestZip(zipFile, systemName.trim() || undefined, ingestKey.trim() || undefined);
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
      setError('Enter an HTTPS GitHub repository URL.');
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
        const job = await api.submitGithubJob(payload, ingestKey.trim() || undefined);
        setActiveJob(job);
        setGithubToken('');
        return;
      }
      const res = await api.ingestGithub(payload, ingestKey.trim() || undefined);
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
      const updated = await api.cancelIngestJob(activeJob.jobId, ingestKey.trim() || undefined);
      setActiveJob(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to cancel ingestion job');
    }
  };

  const handleMariadbSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!dbName.trim() || !dbUser.trim()) {
      setError('Enter database name and username.');
      return;
    }
    setLoading(true);
    setError(null);
    setReport(null);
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
        ingestKey.trim() || undefined,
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

  const renderAdvanced = () => (
    <details className="ingest-advanced">
      <summary>
        <ChevronDown size={13} /> Advanced options
      </summary>
      <div className="ingest-advanced-body">
        <div className="two-col">
          <input
            type="text"
            placeholder="Project name override"
            value={systemName}
            onChange={(e) => setSystemName(e.target.value)}
          />
          <input
            type="password"
            placeholder="Ingest API key (if configured)"
            value={ingestKey}
            onChange={(e) => setIngestKey(e.target.value)}
          />
        </div>

        {tab === 'github' && (
          <div className="two-col">
            <input
              type="text"
              placeholder="Branch or tag (default: HEAD)"
              value={branch}
              onChange={(e) => setBranch(e.target.value)}
            />
            <input
              type="password"
              placeholder="GitHub PAT (private repos)"
              value={githubToken}
              onChange={(e) => setGithubToken(e.target.value)}
              autoComplete="off"
            />
          </div>
        )}

        {tab === 'mariadb' && (
          <div className="two-col">
            <input
              type="text"
              placeholder="Host (default: 127.0.0.1)"
              value={dbHost}
              onChange={(e) => setDbHost(e.target.value)}
            />
            <input
              type="text"
              placeholder="Port (default: 3306)"
              value={dbPort}
              onChange={(e) => setDbPort(e.target.value)}
            />
          </div>
        )}

        {(tab === 'github' || tab === 'zip') && (
          <label className="check-row">
            <input
              type="checkbox"
              checked={useBackgroundJob}
              onChange={(e) => setUseBackgroundJob(e.target.checked)}
            />
            <span>Run in background queue with live progress</span>
          </label>
        )}
      </div>
    </details>
  );

  return (
    <div className="modal-backdrop">
      <div className="modal-card ingest-modal-card" role="dialog" aria-modal="true" aria-labelledby="ingest-modal-title">
        <div className="modal-header">
          <div>
            <h2 id="ingest-modal-title">Ingest Project</h2>
            <p className="muted-text" style={{ margin: '2px 0 0' }}>
              Connect a repository, local folder, archive, or schema to build its graph.
            </p>
          </div>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close modal">
            <X size={16} />
          </button>
        </div>

        <div className="ingest-tabs" role="tablist" aria-label="Ingestion source">
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'github'}
            className={`ingest-tab ${tab === 'github' ? 'active' : ''}`}
            onClick={() => switchTab('github')}
          >
            <GitBranch size={13} /> GitHub URL
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'folder'}
            className={`ingest-tab ${tab === 'folder' ? 'active' : ''}`}
            onClick={() => switchTab('folder')}
          >
            <FolderOpen size={13} /> Local Folder
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'zip'}
            className={`ingest-tab ${tab === 'zip' ? 'active' : ''}`}
            onClick={() => switchTab('zip')}
          >
            <Archive size={13} /> ZIP Archive
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'files'}
            className={`ingest-tab ${tab === 'files' ? 'active' : ''}`}
            onClick={() => switchTab('files')}
          >
            <FileCode2 size={13} /> Files / SQL
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'mariadb'}
            className={`ingest-tab ${tab === 'mariadb' ? 'active' : ''}`}
            onClick={() => switchTab('mariadb')}
          >
            <Database size={13} /> MariaDB
          </button>
        </div>

        {tab === 'github' && (
          <form onSubmit={handleGithubSubmit} className="ingest-section">
            <label className="field-label">
              <span>Repository URL</span>
              <input
                type="url"
                placeholder="https://github.com/owner/repository"
                value={repoUrl}
                onChange={(e) => setRepoUrl(e.target.value)}
                required
              />
            </label>
            {renderAdvanced()}
            <button type="submit" className="btn-primary-sm ingest-submit-btn" disabled={loading}>
              <GitBranch size={14} /> {loading ? 'Cloning & Analyzing...' : 'Clone & Analyze'}
            </button>
          </form>
        )}

        {tab === 'folder' && (
          <form onSubmit={handleFolderUpload} className="ingest-section">
            <label className="file-dropzone">
              <FolderOpen size={18} />
              <div>
                <strong>{folderSummary ? folderSummary.rootName : 'Choose a local project folder'}</strong>
                <span>
                  {folderSummary
                    ? `${folderSummary.valid.length} source file(s) ready${folderSummary.skipped > 0 ? ` • ${folderSummary.skipped} non-source skipped` : ''}`
                    : 'Reads files locally and ignores node_modules, .git, and build folders'}
                </span>
              </div>
              <input
                type="file"
                multiple
                // Non-standard browser attribute supported by Chromium/Edge/Firefox for directory upload
                {...({ webkitdirectory: '', directory: '' } as Record<string, string>)}
                onChange={(e) => setFolderFiles(e.target.files)}
              />
            </label>
            {renderAdvanced()}
            <button type="submit" className="btn-primary-sm ingest-submit-btn" disabled={loading}>
              <FolderOpen size={14} /> {loading ? 'Scanning & Analyzing...' : 'Analyze Folder'}
            </button>
          </form>
        )}

        {tab === 'zip' && (
          <form onSubmit={handleZipUpload} className="ingest-section">
            <label className="file-dropzone">
              <Archive size={18} />
              <div>
                <strong>{zipFile ? zipFile.name : 'Choose a .zip archive'}</strong>
                <span>
                  {zipFile ? `${formatFileSize(zipFile.size)} selected` : 'Max 25 MB compressed archive'}
                </span>
              </div>
              <input
                type="file"
                accept=".zip"
                onChange={(e) => setZipFile(e.target.files?.[0] ?? null)}
              />
            </label>
            {renderAdvanced()}
            <button type="submit" className="btn-primary-sm ingest-submit-btn" disabled={loading}>
              <Archive size={14} /> {loading ? 'Extracting & Analyzing...' : 'Extract & Analyze'}
            </button>
          </form>
        )}

        {tab === 'files' && (
          <form onSubmit={handleFilesUpload} className="ingest-section">
            <label className="file-dropzone">
              <UploadCloud size={18} />
              <div>
                <strong>
                  {files && files.length > 0 ? `${files.length} file(s) selected` : 'Choose source or SQL files'}
                </strong>
                <span>.py, .js, .jsx, .ts, .tsx, .rs, .sql, .ddl, .cbl, .cob, .cpy</span>
              </div>
              <input
                type="file"
                multiple
                accept=".cbl,.cob,.cpy,.sql,.ddl,.py,.js,.jsx,.ts,.tsx,.html,.htm,.rs,.toml,.json"
                onChange={(e) => setFiles(e.target.files)}
              />
            </label>
            {renderAdvanced()}
            <button type="submit" className="btn-primary-sm ingest-submit-btn" disabled={loading}>
              <UploadCloud size={14} /> {loading ? 'Uploading & Parsing...' : 'Upload & Analyze'}
            </button>
          </form>
        )}

        {tab === 'mariadb' && (
          <form onSubmit={handleMariadbSubmit} className="ingest-section">
            <label className="field-label">
              <span>Database Name</span>
              <input
                type="text"
                placeholder="database_name"
                value={dbName}
                onChange={(e) => setDbName(e.target.value)}
                required
              />
            </label>
            <div className="two-col">
              <label className="field-label">
                <span>Username</span>
                <input
                  type="text"
                  placeholder="db_user"
                  value={dbUser}
                  onChange={(e) => setDbUser(e.target.value)}
                  required
                />
              </label>
              <label className="field-label">
                <span>Password</span>
                <input
                  type="password"
                  placeholder="••••••••"
                  value={dbPassword}
                  onChange={(e) => setDbPassword(e.target.value)}
                  autoComplete="off"
                />
              </label>
            </div>
            {renderAdvanced()}
            <button type="submit" className="btn-primary-sm ingest-submit-btn" disabled={loading}>
              <Database size={14} /> {loading ? 'Introspecting Schema...' : 'Introspect Schema'}
            </button>
          </form>
        )}

        {activeJob && (
          <div className="kv-card stack-sm" data-testid="async-job-progress">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
              <strong>
                {activeJob.projectName} — {activeJob.status.toUpperCase()}
              </strong>
              {(activeJob.status === 'queued' || activeJob.status === 'running') && (
                <button type="button" className="btn-secondary-sm" onClick={() => void handleCancelActiveJob()}>
                  Cancel
                </button>
              )}
            </div>
            <div className="muted-text">
              {activeJob.stage} &bull; {activeJob.processedFiles}/{activeJob.discoveredFiles || '?'} files ({activeJob.percent}%)
              {activeJob.currentFile ? ` • ${activeJob.currentFile}` : ''}
            </div>
          </div>
        )}

        {error && <div className="error-box">{error}</div>}

        {report && (
          <div className="ingest-report">
            <div className="report-summary">
              Processed {report.processed}: <strong>{report.succeeded} succeeded</strong>
              {report.failed > 0 && (
                <>
                  , <strong>{report.failed} failed</strong>
                </>
              )}
              {typeof report.skippedUnsupportedCount === 'number' && report.skippedUnsupportedCount > 0 && (
                <span> • {report.skippedUnsupportedCount} skipped</span>
              )}
              {report.branch && report.commit && (
                <div className="muted-text" style={{ marginTop: 4 }}>
                  Branch <code>{report.branch}</code> • Commit <code>{report.commit}</code>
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
                          ? `Tables: ${r.counts.tables ?? 0}, Columns: ${r.counts.columns ?? 0}, FKs: ${r.counts.foreignKeys ?? 0}, Views: ${r.counts.views ?? 0}`
                          : 'functions' in r.counts
                            ? `Classes: ${r.counts.classes ?? 0}, Functions: ${r.counts.functions ?? 0}, Endpoints: ${r.counts.endpoints ?? 0}, Imports: ${r.counts.imports ?? 0}`
                            : `Sections: ${r.counts.sections ?? 0}, Paragraphs: ${r.counts.paragraphs ?? 0}, Variables: ${r.counts.variables ?? 0}, Calls: ${r.counts.calls ?? 0}`}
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
