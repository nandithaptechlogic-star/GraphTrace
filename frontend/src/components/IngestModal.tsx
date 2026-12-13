import { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  Archive,
  ArrowRight,
  Check,
  CheckCircle2,
  ChevronDown,
  ClipboardPaste,
  Database,
  FileCode2,
  FolderOpen,
  GitBranch,
  Info,
  Loader2,
  RotateCcw,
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

type IngestTab = 'github' | 'folder' | 'zip' | 'files' | 'mariadb';
type ModalView = 'form' | 'pipeline';
type PhaseStatus = 'pending' | 'active' | 'done' | 'error';

interface CollectedFile {
  file: File;
  relativePath: string;
}

interface FsEntry {
  isFile: boolean;
  isDirectory: boolean;
  name: string;
  file: (success: (file: File) => void, err?: (e: unknown) => void) => void;
  createReader: () => {
    readEntries: (success: (entries: FsEntry[]) => void, err?: (e: unknown) => void) => void;
  };
}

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
const WINDOWS_OR_POSIX_PATH_RE = /^(?:[A-Za-z]:\\|\\\\|\/(?:Users|home|var|tmp|opt|mnt)\b)/;

function isSupportedEntry(file: File, relPath: string): boolean {
  const segments = relPath.replace(/\\/g, '/').split('/');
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

async function readAllDirEntries(entry: FsEntry): Promise<FsEntry[]> {
  const reader = entry.createReader();
  const out: FsEntry[] = [];
  while (true) {
    const batch = await new Promise<FsEntry[]>((resolve, reject) => reader.readEntries(resolve, reject));
    if (!batch || batch.length === 0) break;
    out.push(...batch);
  }
  return out;
}

async function walkFsEntry(entry: FsEntry, prefix = ''): Promise<CollectedFile[]> {
  const rel = prefix ? `${prefix}/${entry.name}` : entry.name;
  if (entry.isDirectory) {
    if (IGNORED_FOLDER_SEGMENTS.has(entry.name)) return [];
    const children = await readAllDirEntries(entry);
    const nested = await Promise.all(children.map((child) => walkFsEntry(child, rel)));
    return nested.flat();
  }
  if (entry.isFile) {
    const file = await new Promise<File>((resolve, reject) => entry.file(resolve, reject));
    return [{ file, relativePath: rel }];
  }
  return [];
}

async function collectFromDataTransfer(dt: DataTransfer): Promise<CollectedFile[]> {
  const items = Array.from(dt.items ?? []);
  const entries: FsEntry[] = [];
  for (const item of items) {
    const maybeEntry = (item as DataTransferItem & { webkitGetAsEntry?: () => unknown }).webkitGetAsEntry?.();
    if (maybeEntry && typeof maybeEntry === 'object') {
      entries.push(maybeEntry as unknown as FsEntry);
    }
  }
  if (entries.length > 0) {
    const walked = await Promise.all(entries.map((entry) => walkFsEntry(entry)));
    return walked.flat();
  }
  return Array.from(dt.files ?? []).map((file) => {
    const webkitRel = (file as File & { webkitRelativePath?: string }).webkitRelativePath;
    return {
      file,
      relativePath: webkitRel && webkitRel.length > 0 ? webkitRel : file.name,
    };
  });
}

function inferSnippetFilename(text: string): string {
  const trimmed = text.trim();
  if (/IDENTIFICATION\s+DIVISION|PROGRAM-ID\./i.test(trimmed)) return 'pasted_program.cbl';
  if (/\b(CREATE\s+TABLE|ALTER\s+TABLE|CREATE\s+VIEW|SELECT\s+.+\s+FROM)\b/i.test(trimmed)) return 'pasted_schema.sql';
  if (/(^|\n)\s*(def |class |from .+ import |import )/.test(trimmed)) return 'pasted_module.py';
  return 'pasted_module.ts';
}

function resolvePipelinePhaseIndex(
  activeJob: IngestJobRecord | null,
  report: IngestResponse | null,
  loading: boolean,
  error: string | null,
): number {
  if (report && !error) return 4;
  if (activeJob) {
    if (activeJob.status === 'completed') return 4;
    const st = (activeJob.stage || '').toLowerCase();
    if (st === 'writing_graph') return 3;
    if (st === 'parsing') return 2;
    if (st === 'discovering') return 1;
    return 0; // queued | cloning | extracting
  }
  if (loading) return 2; // synchronous request actively parsing & committing
  return 0;
}

function getPhaseLabel(tab: IngestTab): [string, string, string, string] {
  const acquireLabel =
    tab === 'github'
      ? 'Clone Repository'
      : tab === 'zip'
        ? 'Extract Archive'
        : tab === 'mariadb'
          ? 'Connect Schema'
          : 'Stage Source';
  return [
    acquireLabel,
    tab === 'mariadb' ? 'Inspect Tables & Keys' : 'Scan Directory Tree',
    tab === 'mariadb' ? 'Resolve Relationships' : 'Parse AST & Symbols',
    'Build Graph',
  ];
}

function PipelineGraphPreview({
  statuses,
  sourceLabel,
}: {
  statuses: PhaseStatus[];
  sourceLabel: string;
}) {
  // Visual constellation that mirrors real backend progression cleanly.
  const nodes = [
    { id: 'src', x: 54, y: 66, label: sourceLabel, status: statuses[0] },
    { id: 'scan', x: 158, y: 34, label: 'Scan', status: statuses[1] },
    { id: 'ast', x: 266, y: 34, label: 'Parse', status: statuses[2] },
    { id: 'rel', x: 266, y: 98, label: 'Link', status: statuses[2] },
    { id: 'neo', x: 374, y: 66, label: 'Graph', status: statuses[3] },
  ];
  const edges = [
    { x1: 54, y1: 66, x2: 158, y2: 34, st: statuses[1] },
    { x1: 158, y1: 34, x2: 266, y2: 34, st: statuses[2] },
    { x1: 54, y1: 66, x2: 266, y2: 98, st: statuses[2] },
    { x1: 266, y1: 34, x2: 374, y2: 66, st: statuses[3] },
    { x1: 266, y1: 98, x2: 374, y2: 66, st: statuses[3] },
  ];

  return (
    <div className="pipeline-graph-canvas" aria-hidden="true">
      <svg viewBox="0 0 428 132" className="pipeline-svg">
        {edges.map((e, i) => (
          <line
            key={i}
            x1={e.x1}
            y1={e.y1}
            x2={e.x2}
            y2={e.y2}
            className={`pipeline-edge is-${e.st}`}
          />
        ))}
        {nodes.map((n) => (
          <g key={n.id} transform={`translate(${n.x}, ${n.y})`} className={`pipeline-node is-${n.status}`}>
            {n.status === 'active' && <circle r={18} className="pipeline-node-ring" />}
            <circle r={11} className="pipeline-node-core" />
            <text y={25} textAnchor="middle" className="pipeline-node-label">
              {n.label}
            </text>
          </g>
        ))}
      </svg>
    </div>
  );
}

export function IngestModal({ open, onClose, onIngestComplete }: IngestModalProps) {
  const [tab, setTab] = useState<IngestTab>('github');
  const [view, setView] = useState<ModalView>('form');

  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [folderItems, setFolderItems] = useState<CollectedFile[]>([]);
  const [zipFile, setZipFile] = useState<File | null>(null);
  const [zipSourceHint, setZipSourceHint] = useState<string>('');
  const [folderSourceHint, setFolderSourceHint] = useState<string>('');
  const [isDragging, setIsDragging] = useState(false);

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
    if (folderItems.length === 0) return null;
    const valid = folderItems.filter((item) => isSupportedEntry(item.file, item.relativePath));
    const firstPath = folderItems[0].relativePath || folderItems[0].file.name;
    const rootName = firstPath.includes('/') ? firstPath.split('/')[0] : 'Local folder';
    return {
      rootName,
      total: folderItems.length,
      valid,
      skipped: folderItems.length - valid.length,
    };
  }, [folderItems]);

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
    }, 650);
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
    setView('form');
    setError(null);
    setIsDragging(false);
  };

  const resetToForm = () => {
    setView('form');
    setLoading(false);
    setError(null);
    setActiveJob(null);
    setReport(null);
  };

  const applyZipCandidate = (file: File | undefined | null, sourceLabel: string) => {
    if (!file) return;
    const isZip =
      file.name.toLowerCase().endsWith('.zip') ||
      file.type === 'application/zip' ||
      file.type === 'application/x-zip-compressed';
    if (!isZip) {
      setError(`Expected a .zip archive, got "${file.name}".`);
      return;
    }
    setError(null);
    setZipFile(file);
    setZipSourceHint(sourceLabel);
  };

  const applyFolderCandidates = (items: CollectedFile[], sourceLabel: string) => {
    if (items.length === 0) {
      setError('No files found in selection.');
      return;
    }
    setError(null);
    setFolderItems(items);
    setFolderSourceHint(sourceLabel);
  };

  const handleFolderInput = (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    const collected = Array.from(fileList).map((file) => {
      const webkitRel = (file as File & { webkitRelativePath?: string }).webkitRelativePath;
      return {
        file,
        relativePath: webkitRel && webkitRel.length > 0 ? webkitRel : file.name,
      };
    });
    applyFolderCandidates(collected, 'folder picker');
  };

  const handleDropZone = async (e: React.DragEvent, targetTab: 'zip' | 'folder' | 'files') => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(false);

    if (targetTab === 'zip') {
      const files = Array.from(e.dataTransfer.files ?? []);
      if (files.length === 0) {
        setError('Drop a .zip archive file here.');
        return;
      }
      applyZipCandidate(files[0], 'dropped');
      return;
    }

    const collected = await collectFromDataTransfer(e.dataTransfer);
    if (targetTab === 'folder') {
      applyFolderCandidates(collected, 'dropped');
    } else {
      if (collected.length === 0) {
        setError('Drop source or SQL files here.');
        return;
      }
      setError(null);
      setSelectedFiles(collected.map((c) => c.file));
    }
  };

  const handleModalPaste = async (e: React.ClipboardEvent) => {
    if (view !== 'form') return;
    const activeTag = (e.target as HTMLElement | null)?.tagName;
    if (activeTag === 'INPUT' && (e.target as HTMLInputElement).type !== 'file') return;
    if (activeTag === 'TEXTAREA') return;
    if (tab !== 'zip' && tab !== 'folder' && tab !== 'files') return;

    const dt = e.clipboardData;
    if (!dt) return;

    const collected = await collectFromDataTransfer(dt);
    if (collected.length > 0) {
      e.preventDefault();
      if (tab === 'zip') {
        applyZipCandidate(collected[0].file, 'pasted');
      } else if (tab === 'folder') {
        applyFolderCandidates(collected, 'pasted');
      } else {
        setError(null);
        setSelectedFiles(collected.map((c) => c.file));
      }
      return;
    }

    const pastedText = dt.getData('text/plain')?.trim() ?? '';
    if (!pastedText) return;

    e.preventDefault();
    if (WINDOWS_OR_POSIX_PATH_RE.test(pastedText)) {
      setError(
        'Browser security blocks plain-text path access. Drag & drop the file/folder, use Ctrl+C on the item in Explorer, or click Browse.',
      );
      return;
    }

    if (tab === 'files') {
      const inferredName = inferSnippetFilename(pastedText);
      const snippetFile = new File([pastedText], inferredName, { type: 'text/plain' });
      setError(null);
      setSelectedFiles([snippetFile]);
    } else {
      setError('Clipboard has text instead of a file/folder. Copy the file itself (Ctrl+C), drag & drop, or click Browse.');
    }
  };

  const startPipeline = () => {
    setError(null);
    setReport(null);
    setActiveJob(null);
    setLoading(true);
    setView('pipeline');
  };

  const handleFilesUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (selectedFiles.length === 0) {
      setError('Select, drop, or paste one or more source or SQL files.');
      return;
    }
    startPipeline();
    try {
      const res = await api.ingestFiles(
        selectedFiles,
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
      setError('Drop, paste, or browse a local project folder.');
      return;
    }
    if (folderSummary.valid.length === 0) {
      setError(`No supported source or SQL files found in "${folderSummary.rootName}".`);
      return;
    }
    startPipeline();
    try {
      const payload = folderSummary.valid.map((item) => {
        const nativeRel = (item.file as File & { webkitRelativePath?: string }).webkitRelativePath;
        if (nativeRel && nativeRel === item.relativePath) {
          return item.file;
        }
        return { file: item.file, relativePath: item.relativePath };
      });
      const res = await api.ingestFiles(
        payload,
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
      setError('Drop, paste, or browse a .zip archive.');
      return;
    }
    startPipeline();
    try {
      if (useBackgroundJob && typeof api.submitZipJob === 'function') {
        const job = await api.submitZipJob(zipFile, systemName.trim() || undefined, ingestKey.trim() || undefined);
        setActiveJob(job);
        if (job.status === 'completed' && job.result) {
          setReport(job.result);
          setLoading(false);
          onIngestComplete();
        }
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
    startPipeline();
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
        if (job.status === 'completed' && job.result) {
          setReport(job.result);
          setLoading(false);
          onIngestComplete();
        }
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
      if (updated.status === 'cancelled') {
        setLoading(false);
        setError(updated.error || 'Cancelled by user.');
      }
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
    startPipeline();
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
            placeholder="Ingest API key (optional)"
            value={ingestKey}
            onChange={(e) => setIngestKey(e.target.value)}
          />
        </div>

        {tab === 'github' && (
          <div className="two-col">
            <input
              type="text"
              placeholder="Branch / tag (default: HEAD)"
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
              placeholder="Host (127.0.0.1)"
              value={dbHost}
              onChange={(e) => setDbHost(e.target.value)}
            />
            <input
              type="text"
              placeholder="Port (3306)"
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
            <span>Run in background queue</span>
          </label>
        )}
      </div>
    </details>
  );

  // Pipeline phase computation grounded in real state
  const currentPhaseIdx = resolvePipelinePhaseIndex(activeJob, report, loading, error);
  const phaseTitles = getPhaseLabel(tab);
  const hasFailed = Boolean(error || activeJob?.status === 'failed' || activeJob?.status === 'cancelled');
  const isComplete = Boolean(!hasFailed && (report || activeJob?.status === 'completed'));

  const phaseStatuses: PhaseStatus[] = [0, 1, 2, 3].map((idx) => {
    if (isComplete) return 'done';
    if (hasFailed) {
      if (idx < currentPhaseIdx) return 'done';
      if (idx === currentPhaseIdx) return 'error';
      return 'pending';
    }
    if (idx < currentPhaseIdx) return 'done';
    if (idx === currentPhaseIdx) return 'active';
    return 'pending';
  });

  const activeSourceTitle =
    tab === 'github'
      ? repoUrl.replace(/^https?:\/\/github\.com\//i, '') || 'GitHub'
      : tab === 'zip'
        ? zipFile?.name || 'Archive'
        : tab === 'folder'
          ? folderSummary?.rootName || 'Folder'
          : tab === 'mariadb'
            ? dbName || 'MariaDB'
            : `${selectedFiles.length} file(s)`;

  return (
    <div className="modal-backdrop">
      <div
        className="modal-card ingest-modal-card"
        role="dialog"
        aria-modal="true"
        aria-labelledby="ingest-modal-title"
        onPaste={(e) => void handleModalPaste(e)}
        tabIndex={-1}
      >
        <div className="modal-header">
          <h2 id="ingest-modal-title">{view === 'pipeline' ? 'Building Knowledge Graph' : 'Ingest Project'}</h2>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close modal">
            <X size={16} />
          </button>
        </div>

        {view === 'form' ? (
          <div className="ingest-stage-enter">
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
                <div className="github-inline-row">
                  <input
                    type="url"
                    aria-label="GitHub repository URL"
                    placeholder="https://github.com/owner/repository"
                    value={repoUrl}
                    onChange={(e) => setRepoUrl(e.target.value)}
                    required
                  />
                  <button type="submit" className="btn-primary-sm" disabled={loading}>
                    <GitBranch size={14} /> Clone &amp; Analyze
                  </button>
                </div>
                {renderAdvanced()}
              </form>
            )}

            {tab === 'folder' && (
              <form onSubmit={handleFolderUpload} className="ingest-section">
                <label
                  className={`file-dropzone ${isDragging ? 'is-dragging' : ''}`}
                  data-testid="folder-dropzone"
                  onDragOver={(e) => {
                    e.preventDefault();
                    setIsDragging(true);
                  }}
                  onDragLeave={() => setIsDragging(false)}
                  onDrop={(e) => void handleDropZone(e, 'folder')}
                >
                  <FolderOpen size={18} />
                  <div>
                    <strong>{folderSummary ? folderSummary.rootName : 'Drop folder, browse, or Ctrl+V'}</strong>
                    <span>
                      {folderSummary
                        ? `${folderSummary.valid.length} source file(s) ready${folderSummary.skipped > 0 ? ` • ${folderSummary.skipped} non-source skipped` : ''}${folderSourceHint ? ` (${folderSourceHint})` : ''}`
                        : 'Reads local project tree cleanly (skips node_modules, .git, dist)'}
                    </span>
                  </div>
                  <span className="dropzone-action-pill">Browse</span>
                  <input
                    type="file"
                    multiple
                    {...({ webkitdirectory: '', directory: '' } as Record<string, string>)}
                    onChange={(e) => handleFolderInput(e.target.files)}
                  />
                </label>
                {folderSummary && (
                  <div className="dropzone-meta-row">
                    <span className="muted-tag">
                      <ClipboardPaste size={11} /> {folderSummary.valid.length} file(s) queued
                    </span>
                    <button
                      type="button"
                      className="nav-text-link"
                      onClick={() => {
                        setFolderItems([]);
                        setFolderSourceHint('');
                      }}
                    >
                      Clear
                    </button>
                  </div>
                )}
                {renderAdvanced()}
                <button type="submit" className="btn-primary-sm ingest-submit-btn" disabled={loading}>
                  <FolderOpen size={14} /> Upload &amp; Analyze Folder
                </button>
              </form>
            )}

            {tab === 'zip' && (
              <form onSubmit={handleZipUpload} className="ingest-section">
                <label
                  className={`file-dropzone ${isDragging ? 'is-dragging' : ''}`}
                  data-testid="zip-dropzone"
                  onDragOver={(e) => {
                    e.preventDefault();
                    setIsDragging(true);
                  }}
                  onDragLeave={() => setIsDragging(false)}
                  onDrop={(e) => void handleDropZone(e, 'zip')}
                >
                  <Archive size={18} />
                  <div>
                    <strong>{zipFile ? zipFile.name : 'Drop .zip archive, browse, or Ctrl+V'}</strong>
                    <span>
                      {zipFile
                        ? `${formatFileSize(zipFile.size)}${zipSourceHint ? ` • ${zipSourceHint}` : ''}`
                        : 'Max 25 MB compressed archive'}
                    </span>
                  </div>
                  <span className="dropzone-action-pill">Browse</span>
                  <input
                    type="file"
                    accept=".zip"
                    onChange={(e) => applyZipCandidate(e.target.files?.[0] ?? null, 'selected')}
                  />
                </label>
                {zipFile && (
                  <div className="dropzone-meta-row">
                    <span className="muted-tag">{zipFile.name} ({formatFileSize(zipFile.size)})</span>
                    <button
                      type="button"
                      className="nav-text-link"
                      onClick={() => {
                        setZipFile(null);
                        setZipSourceHint('');
                      }}
                    >
                      Clear
                    </button>
                  </div>
                )}
                {renderAdvanced()}
                <button type="submit" className="btn-primary-sm ingest-submit-btn" disabled={loading}>
                  <Archive size={14} /> Upload &amp; Extract ZIP
                </button>
              </form>
            )}

            {tab === 'files' && (
              <form onSubmit={handleFilesUpload} className="ingest-section">
                <label
                  className={`file-dropzone ${isDragging ? 'is-dragging' : ''}`}
                  data-testid="files-dropzone"
                  onDragOver={(e) => {
                    e.preventDefault();
                    setIsDragging(true);
                  }}
                  onDragLeave={() => setIsDragging(false)}
                  onDrop={(e) => void handleDropZone(e, 'files')}
                >
                  <UploadCloud size={18} />
                  <div>
                    <strong>
                      {selectedFiles.length > 0
                        ? `${selectedFiles.length} file(s) ready`
                        : 'Drop source/SQL files, browse, or Ctrl+V code'}
                    </strong>
                    <span>
                      {selectedFiles.length > 0
                        ? selectedFiles.slice(0, 3).map((f) => f.name).join(', ') +
                          (selectedFiles.length > 3 ? ` +${selectedFiles.length - 3}` : '')
                        : '.py, .ts, .js, .rs, .sql, .cbl, or pasted snippet'}
                    </span>
                  </div>
                  <span className="dropzone-action-pill">Browse</span>
                  <input
                    type="file"
                    multiple
                    accept=".cbl,.cob,.cpy,.sql,.ddl,.py,.js,.jsx,.ts,.tsx,.html,.htm,.rs,.toml,.json"
                    onChange={(e) => setSelectedFiles(Array.from(e.target.files ?? []))}
                  />
                </label>
                {renderAdvanced()}
                <button type="submit" className="btn-primary-sm ingest-submit-btn" disabled={loading}>
                  <UploadCloud size={14} /> Upload &amp; Analyze
                </button>
              </form>
            )}

            {tab === 'mariadb' && (
              <form onSubmit={handleMariadbSubmit} className="ingest-section">
                <input
                  type="text"
                  aria-label="Database name"
                  placeholder="Database name"
                  value={dbName}
                  onChange={(e) => setDbName(e.target.value)}
                  required
                />
                <div className="two-col">
                  <input
                    type="text"
                    aria-label="Database username"
                    placeholder="Username"
                    value={dbUser}
                    onChange={(e) => setDbUser(e.target.value)}
                    required
                  />
                  <input
                    type="password"
                    aria-label="Database password"
                    placeholder="Password"
                    value={dbPassword}
                    onChange={(e) => setDbPassword(e.target.value)}
                    autoComplete="off"
                  />
                </div>
                {renderAdvanced()}
                <button type="submit" className="btn-primary-sm ingest-submit-btn" disabled={loading}>
                  <Database size={14} /> Introspect Schema
                </button>
              </form>
            )}

            {error && <div className="error-box" style={{ marginTop: 10 }}>{error}</div>}
          </div>
        ) : (
          <div className="pipeline-view ingest-stage-enter" data-testid="ingest-pipeline-view">
            <div className="pipeline-source-header">
              <span className="muted-tag">{activeSourceTitle}</span>
              {activeJob && (
                <span className={`pipeline-status-pill is-${activeJob.status}`}>
                  {activeJob.status.toUpperCase()}
                  {activeJob.discoveredFiles > 0 ? ` • ${activeJob.percent}%` : ''}
                </span>
              )}
              {!activeJob && isComplete && <span className="pipeline-status-pill is-completed">READY</span>}
              {!activeJob && hasFailed && <span className="pipeline-status-pill is-failed">FAILED</span>}
            </div>

            <PipelineGraphPreview statuses={phaseStatuses} sourceLabel={tab === 'mariadb' ? 'Schema' : 'Source'} />

            <ol className="pipeline-steps">
              {phaseTitles.map((title, idx) => {
                const st = phaseStatuses[idx];
                return (
                  <li key={title} className={`pipeline-step is-${st}`}>
                    <span className="pipeline-step-badge" aria-hidden="true">
                      {st === 'done' ? (
                        <Check size={12} />
                      ) : st === 'active' ? (
                        <Loader2 size={12} className="spin-icon" />
                      ) : st === 'error' ? (
                        <AlertTriangle size={12} />
                      ) : (
                        idx + 1
                      )}
                    </span>
                    <div className="pipeline-step-copy">
                      <strong>{title}</strong>
                      {st === 'active' && activeJob?.currentFile && (
                        <span className="truncate">{activeJob.currentFile}</span>
                      )}
                      {st === 'active' && !activeJob?.currentFile && (
                        <span>
                          {activeJob?.stage
                            ? activeJob.stage.replace(/_/g, ' ')
                            : 'Processing...'}
                        </span>
                      )}
                      {st === 'done' && idx === 1 && (report || (activeJob?.discoveredFiles ?? 0) > 0) && (
                        <span>
                          {activeJob?.discoveredFiles || report?.discoveredFiles || report?.processed || 0} file(s) discovered
                        </span>
                      )}
                      {st === 'done' && idx === 2 && report && (
                        <span>
                          {report.succeeded} parsed
                          {report.failed > 0 ? `, ${report.failed} failed` : ''}
                        </span>
                      )}
                      {st === 'done' && idx === 3 && report && (
                        <span>Graph updated in Neo4j</span>
                      )}
                    </div>
                  </li>
                );
              })}
            </ol>

            {loading && activeJob && (
              <div className="pipeline-progress-track" role="progressbar" aria-valuenow={activeJob.percent} aria-valuemin={0} aria-valuemax={100}>
                <div
                  className={`pipeline-progress-fill ${activeJob.discoveredFiles === 0 ? 'is-indeterminate' : ''}`}
                  style={{ width: `${activeJob.discoveredFiles > 0 ? activeJob.percent : 35}%` }}
                />
              </div>
            )}

            {error && <div className="error-box">{error}</div>}

            {report && !error && (
              <details className="ingest-advanced">
                <summary>
                  <ChevronDown size={13} /> Parsed items ({report.processed})
                </summary>
                <div className="ingest-report" style={{ marginTop: 8 }}>
                  <ul>
                    {report.results.slice(0, 40).map((r, i) => (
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
                          {r.status !== 'ok' && r.error && <div className="err-text">{r.error}</div>}
                        </div>
                      </li>
                    ))}
                  </ul>
                </div>
              </details>
            )}

            <div className="pipeline-actions">
              {loading && activeJob && (activeJob.status === 'queued' || activeJob.status === 'running') && (
                <button type="button" className="btn-secondary-sm" onClick={() => void handleCancelActiveJob()}>
                  Cancel
                </button>
              )}
              {!loading && hasFailed && (
                <button type="button" className="btn-primary-sm" onClick={resetToForm}>
                  <RotateCcw size={14} /> Edit &amp; Retry
                </button>
              )}
              {isComplete && (
                <>
                  <button type="button" className="btn-secondary-sm" onClick={resetToForm}>
                    Import Another
                  </button>
                  <button type="button" className="btn-primary-sm" onClick={onClose}>
                    Explore Graph <ArrowRight size={14} />
                  </button>
                </>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
