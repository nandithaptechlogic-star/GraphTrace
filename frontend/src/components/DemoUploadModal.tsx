import { useRef, useState } from 'react';
import { LogIn, Trash2, UploadCloud, X } from 'lucide-react';
import {
  DEMO_MAX_UPLOADS,
  DEMO_MAX_UPLOAD_BYTES,
  DEMO_MAX_UPLOAD_FILES,
  demoDeleteUploadedProject,
  demoUploadFiles,
  type DemoSandboxState,
} from '../demo/demoSandbox';
import type { UserRole } from '../types/graph';

interface DemoUploadModalProps {
  open: boolean;
  role: UserRole;
  state: DemoSandboxState;
  onStateChange: (next: DemoSandboxState) => void;
  onSignInContinue: () => void;
  onClose: () => void;
}

export function DemoUploadModal({
  open,
  role,
  state,
  onStateChange,
  onSignInContinue,
  onClose,
}: DemoUploadModalProps) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [projectName, setProjectName] = useState('MY_DEMO_APP');
  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const [uploadProgress, setUploadProgress] = useState<number>(0);
  const [uploadDone, setUploadDone] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  if (!open) return null;

  const uploadsUsed = state.uploadsUsed ?? 0;
  const limitReached = uploadsUsed >= DEMO_MAX_UPLOADS;
  const canUpload = role === 'admin' || role === 'operator';
  const totalBytes = selectedFiles.reduce((sum, f) => sum + f.size, 0);
  const uploadedProjects = state.nodes
    .filter((n) => n.nodeType === 'System' && Boolean(n.properties.uploadedBy))
    .map((n) => ({
      name: String(n.properties.projectName ?? n.label),
      uploadedBy: String(n.properties.uploadedBy ?? ''),
    }));

  const handleFileChange = (files: FileList | null) => {
    setError(null);
    setSuccess(null);
    if (!files) {
      setSelectedFiles([]);
      return;
    }
    setSelectedFiles(Array.from(files));
  };

  const handleUpload = async () => {
    setError(null);
    setSuccess(null);
    if (!canUpload) {
      setError('Demo Viewer is read-only. Exit Demo to try Operator or Admin, or sign in to continue.');
      return;
    }
    if (limitReached) {
      setError(
        `Enjoyed the demo? You've reached the ${DEMO_MAX_UPLOADS}-upload demo limit. Sign in or create an account to continue.`,
      );
      return;
    }
    if (selectedFiles.length === 0) {
      setError('Select at least one code or schema file first.');
      return;
    }
    setBusy(true);
    setUploadDone(false);
    setUploadProgress(22);
    try {
      const payload = await Promise.all(
        selectedFiles.map(async (f) => ({
          name: f.name,
          size: f.size,
          content: await f.text(),
        })),
      );
      setUploadProgress(68);
      await new Promise((resolve) => window.setTimeout(resolve, 260));
      const result = demoUploadFiles(role, projectName, payload);
      setUploadProgress(100);
      setUploadDone(true);
      onStateChange(result.nextState);
      setSelectedFiles([]);
      if (inputRef.current) inputRef.current.value = '';
      setSuccess(
        `Added "${result.projectName}" to your preview graph (+${result.nodesAdded} nodes, +${result.edgesAdded} edges).`,
      );
      window.setTimeout(() => {
        setUploadDone(false);
        setUploadProgress(0);
      }, 1400);
    } catch (err) {
      setUploadProgress(0);
      setUploadDone(false);
      setError(err instanceof Error ? err.message : 'Unable to process demo upload.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div
        className="modal-card"
        role="dialog"
        aria-modal="true"
        aria-label="Demo File Upload"
        onClick={(e) => e.stopPropagation()}
        style={{ maxWidth: 520 }}
      >
        <div className="modal-header">
          <h2>
            <UploadCloud size={16} style={{ verticalAlign: 'middle', marginRight: 6 }} />
            Try File Upload — Demo ({role.toUpperCase()})
          </h2>
          <button type="button" className="icon-btn" aria-label="Close demo upload" onClick={onClose}>
            <X size={16} />
          </button>
        </div>

        <div className="stack-md">
          <div className="info-banner" style={{ fontSize: 12 }}>
            Preview how GraphTrace builds a knowledge graph from your files. Uploads stay strictly in your demo session.
            Limit: <strong>{uploadsUsed}/{DEMO_MAX_UPLOADS}</strong> uploads &bull; up to{' '}
            <strong>{DEMO_MAX_UPLOAD_FILES} files</strong> ({Math.round(DEMO_MAX_UPLOAD_BYTES / 1024)} KB total).
          </div>

          {!canUpload && (
            <div className="error-box">
              Demo Viewer is read-only. Exit Demo to try <strong>Operator</strong> or <strong>Admin</strong>, or sign in to continue.
            </div>
          )}

          {error && <div className="error-box">{error}</div>}
          {success && <div className="info-banner">{success}</div>}

          {limitReached && (
            <div className="kv-card stack-sm" style={{ borderColor: 'rgba(13, 148, 136, 0.35)' }}>
              <div style={{ fontSize: 13 }}>
                <strong>Enjoyed the demo?</strong> Sign in or create an account to continue uploading full GitHub repositories, ZIP archives, and SQL schemas to your live workspace.
              </div>
              <div className="action-row" style={{ gap: 8 }}>
                <button type="button" className="btn-primary-sm" onClick={onSignInContinue}>
                  <LogIn size={13} /> Sign In &amp; Continue
                </button>
              </div>
            </div>
          )}

          {canUpload && !limitReached && (
            <div className="stack-sm">
              <label style={{ fontSize: 12, fontWeight: 600 }}>
                Project Name
                <input
                  type="text"
                  value={projectName}
                  onChange={(e) => setProjectName(e.target.value)}
                  placeholder="MY_DEMO_APP"
                  style={{ width: '100%', marginTop: 4 }}
                />
              </label>

              <label style={{ fontSize: 12, fontWeight: 600 }}>
                Choose Files (.ts, .tsx, .js, .jsx, .py, .sql, .cbl, .cob, .java, .json, .md, .txt)
                <input
                  ref={inputRef}
                  type="file"
                  multiple
                  accept=".ts,.tsx,.js,.jsx,.py,.sql,.cbl,.cob,.java,.json,.md,.txt"
                  onChange={(e) => handleFileChange(e.target.files)}
                  style={{ width: '100%', marginTop: 4 }}
                />
              </label>

              {selectedFiles.length > 0 && (
                <div className="muted-text" style={{ fontSize: 12 }}>
                  Selected {selectedFiles.length} file{selectedFiles.length === 1 ? '' : 's'} (
                  {Math.max(1, Math.round(totalBytes / 1024))} KB):{' '}
                  {selectedFiles.map((f) => f.name).join(', ')}
                </div>
              )}

              <div className="action-row" style={{ gap: 8, marginTop: 4 }}>
                <button
                  type="button"
                  className={`btn-primary-sm upload-progress-btn ${busy ? 'is-uploading' : ''} ${uploadDone ? 'is-done' : ''}`}
                  disabled={busy || selectedFiles.length === 0}
                  onClick={() => void handleUpload()}
                >
                  <span
                    className="upload-progress-fill"
                    aria-hidden="true"
                    style={{ width: `${uploadProgress}%` }}
                  />
                  <span className="upload-progress-label">
                    <UploadCloud size={13} />{' '}
                    {uploadDone
                      ? 'Uploaded!'
                      : busy
                        ? `Parsing… ${uploadProgress}%`
                        : 'Build Preview Graph'}
                  </span>
                </button>
                <button type="button" className="btn-secondary-sm" onClick={onClose}>
                  Cancel
                </button>
              </div>
            </div>
          )}

          {canUpload && uploadedProjects.length > 0 && (
            <div className="kv-card stack-sm">
              <div className="kv-title">Your Session Uploads ({uploadedProjects.length})</div>
              <div className="muted-text" style={{ fontSize: 11 }}>
                Removals only affect your private demo session — never other users or the live database.
              </div>
              <ul className="citation-list">
                {uploadedProjects.map((proj) => {
                  const canDelete =
                    role === 'admin' || (role === 'operator' && proj.uploadedBy === 'demo-operator');
                  return (
                    <li
                      key={proj.name}
                      style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}
                    >
                      <span>
                        <strong>{proj.name}</strong>{' '}
                        <span className="muted-text" style={{ fontSize: 11 }}>
                          ({proj.uploadedBy === 'demo-admin' ? 'Admin' : 'Operator'})
                        </span>
                      </span>
                      <button
                        type="button"
                        className="btn-secondary-sm"
                        disabled={!canDelete}
                        title={
                          canDelete
                            ? `Remove ${proj.name} from your demo session`
                            : 'Operators cannot remove Admin-owned projects'
                        }
                        onClick={() => {
                          setError(null);
                          setSuccess(null);
                          try {
                            const next = demoDeleteUploadedProject(role, proj.name);
                            onStateChange(next);
                            setSuccess(`Removed "${proj.name}" from your demo session.`);
                          } catch (err) {
                            setError(err instanceof Error ? err.message : 'Unable to remove project.');
                          }
                        }}
                      >
                        <Trash2 size={11} /> Remove
                      </button>
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
