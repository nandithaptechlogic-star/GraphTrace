import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import {
  Activity,
  CheckCircle2,
  Eye,
  GitBranch,
  Link2,
  Lock,
  Pause,
  Play,
  Shield,
  Sparkles,
  UploadCloud,
  Wrench,
} from 'lucide-react';
import type { UserRole } from '../types/graph';

type DemoRoleKey = 'admin' | 'operator' | 'viewer';

interface RoleStep {
  title: string;
  caption: string;
  badge: string;
  file: string;
  nodes: Array<{ label: string; kind: string; state?: 'active' | 'muted' | 'warn' }>;
  toast: string;
  toastTone: 'ok' | 'info' | 'warn';
}

interface RoleConfig {
  label: string;
  pill: string;
  accent: string;
  summary: string;
  icon: typeof Shield;
  steps: RoleStep[];
}

const ROLE_CONFIGS: Record<DemoRoleKey, RoleConfig> = {
  admin: {
    label: 'Admin',
    pill: 'Owner',
    accent: '#6366f1',
    summary:
      'Owns the workspace. Uploads repositories, approves opt-in operator links, shares specific node links, and sees activity from linked operators.',
    icon: Shield,
    steps: [
      {
        title: 'Upload project & build graph',
        caption: 'Connect a GitHub repo, ZIP, or SQL/COBOL files to map every dependency.',
        badge: 'Ingesting',
        file: 'BANKING_DEMO',
        nodes: [
          { label: 'ACCTMGR.cbl', kind: 'Program', state: 'active' },
          { label: 'RATECALC.cbl', kind: 'Program', state: 'active' },
          { label: 'LOAN_LEDGER', kind: 'Table', state: 'active' },
        ],
        toast: 'Mapped 12 nodes and 16 relationships in workspace.',
        toastTone: 'ok',
      },
      {
        title: 'Share link & invite operator',
        caption: 'Send an opt-in access request. Operators link only after clicking Allow.',
        badge: 'Opt-In Link',
        file: 'ACCTMGR.cbl',
        nodes: [
          { label: 'ACCTMGR.cbl', kind: 'Shared Link', state: 'active' },
          { label: 'demo-operator', kind: 'Pending Allow', state: 'warn' },
          { label: 'LOAN_LEDGER', kind: 'Private', state: 'muted' },
        ],
        toast: 'Created share link and sent access request to Operator.',
        toastTone: 'info',
      },
      {
        title: 'Silent edit & activity log',
        caption: 'Save owner notes with zero edit metadata leaked to non-admin roles.',
        badge: 'Admin Only',
        file: 'ACCTMGR.cbl',
        nodes: [
          { label: 'ACCTMGR.cbl', kind: 'Silent Edit', state: 'active' },
          { label: 'Activity Log', kind: 'Private Feed', state: 'active' },
          { label: 'Viewer View', kind: 'No Metadata', state: 'muted' },
        ],
        toast: 'Silent note saved — visible only in Admin activity log.',
        toastTone: 'ok',
      },
    ],
  },
  operator: {
    label: 'Operator',
    pill: 'Builder',
    accent: '#10b981',
    summary:
      'Builds and edits projects they manage. Can remove only their own uploads while Admin-owned projects stay protected.',
    icon: Wrench,
    steps: [
      {
        title: 'Accept opt-in link request',
        caption: 'Direct sign-ins stay unlinked until you explicitly click Allow.',
        badge: 'Consent',
        file: 'Workspace Link',
        nodes: [
          { label: 'Admin Invite', kind: 'Requested', state: 'warn' },
          { label: 'Allow / Accept', kind: 'Clicked', state: 'active' },
          { label: 'Link Status', kind: 'Connected', state: 'active' },
        ],
        toast: 'Linked with Admin — team edits now sync cleanly.',
        toastTone: 'ok',
      },
      {
        title: 'Upload & edit own files',
        caption: 'Add code files, update node notes, and preview graph changes immediately.',
        badge: 'Builder',
        file: 'RATECALC.cbl',
        nodes: [
          { label: 'RATECALC.cbl', kind: 'Uploaded', state: 'active' },
          { label: 'calcRate()', kind: 'Function', state: 'active' },
          { label: 'LOAN_LEDGER', kind: 'Linked Table', state: 'muted' },
        ],
        toast: 'Uploaded 3 files (+8 nodes, +11 edges) to session graph.',
        toastTone: 'ok',
      },
      {
        title: 'Protected delete guard',
        caption: 'Remove your own uploads freely — Admin-owned projects stay locked.',
        badge: 'Protected',
        file: 'BANKING_DEMO',
        nodes: [
          { label: 'MY_DEMO_APP', kind: 'Can Remove', state: 'active' },
          { label: 'BANKING_DEMO', kind: 'Admin Owned', state: 'warn' },
          { label: 'Delete Guard', kind: '403 Blocked', state: 'warn' },
        ],
        toast: 'Blocked: Operators cannot delete Admin-owned projects.',
        toastTone: 'warn',
      },
    ],
  },
  viewer: {
    label: 'Viewer',
    pill: 'Read-Only',
    accent: '#3b82f6',
    summary:
      'Explores safely with zero risk of accidental changes. Inspects layers, traces change impact, and asks graph-grounded questions.',
    icon: Eye,
    steps: [
      {
        title: 'Open shared graph safely',
        caption: 'Browse files, modules, and database tables in read-only mode.',
        badge: 'Read-Only',
        file: 'LOAN_LEDGER.sql',
        nodes: [
          { label: 'LOAN_LEDGER', kind: 'Table', state: 'active' },
          { label: 'PRINCIPAL', kind: 'Column', state: 'active' },
          { label: 'Edit / Upload', kind: 'Locked', state: 'muted' },
        ],
        toast: 'Viewing shared link in safe read-only mode.',
        toastTone: 'info',
      },
      {
        title: 'Trace change impact',
        caption: 'See every upstream caller and downstream table affected before changing code.',
        badge: 'Impact Path',
        file: 'PRINCIPAL',
        nodes: [
          { label: 'ACCTMGR.cbl', kind: 'Upstream', state: 'active' },
          { label: 'RATECALC.cbl', kind: 'Direct Caller', state: 'active' },
          { label: 'LOAN_LEDGER', kind: 'Downstream', state: 'active' },
        ],
        toast: 'Found 2 direct and 1 indirect impacted dependencies.',
        toastTone: 'ok',
      },
      {
        title: 'Ask grounded AI questions',
        caption: 'Get plain-English answers backed by exact file names and graph paths.',
        badge: 'GraphRAG',
        file: 'AI Answer',
        nodes: [
          { label: 'Q: Uses PRINCIPAL?', kind: 'Query', state: 'active' },
          { label: 'AUTO_LIMIT', kind: 'BusinessRule', state: 'active' },
          { label: 'ACCTMGR.cbl:74', kind: 'Citation', state: 'active' },
        ],
        toast: 'Answered with verified graph path and source citation.',
        toastTone: 'ok',
      },
    ],
  },
};

const STEP_DURATION_MS = 3800;

interface RoleDemoShowcaseProps {
  onStartDemo?: (role: UserRole) => void;
}

export function RoleDemoShowcase({ onStartDemo }: RoleDemoShowcaseProps) {
  const [activeRole, setActiveRole] = useState<DemoRoleKey>('admin');
  const [stepIndex, setStepIndex] = useState(0);
  const [playing, setPlaying] = useState(true);
  const roleBarRef = useRef<HTMLDivElement | null>(null);
  const [pillRect, setPillRect] = useState<{ left: number; width: number; ready: boolean }>({
    left: 4,
    width: 84,
    ready: false,
  });

  const config = ROLE_CONFIGS[activeRole];
  const step = config.steps[stepIndex];
  const RoleIcon = config.icon;

  // Front-edge-first liquid pill glide measurement
  useLayoutEffect(() => {
    const bar = roleBarRef.current;
    if (!bar) return;
    const activeBtn = bar.querySelector<HTMLElement>('[aria-selected="true"]');
    if (!activeBtn) return;
    setPillRect({ left: activeBtn.offsetLeft, width: activeBtn.offsetWidth, ready: true });
  }, [activeRole]);

  useEffect(() => {
    if (!playing) return;
    const timer = window.setInterval(() => {
      setStepIndex((prev) => (prev + 1) % config.steps.length);
    }, STEP_DURATION_MS);
    return () => window.clearInterval(timer);
  }, [playing, activeRole, config.steps.length]);

  const handleRoleSwitch = (next: DemoRoleKey) => {
    setActiveRole(next);
    setStepIndex(0);
    setPlaying(true);
  };

  return (
    <section id="sec-roles" className="roles-showcase-band">
      <div className="role-video-header">
        <div className="section-head-plain">
          <h2>See how each role works</h2>
          <p>Switch between Admin, Operator, and Viewer to preview real workflows.</p>
        </div>

        <div
          ref={roleBarRef}
          className="role-switch-bar has-liquid-pill"
          role="tablist"
          aria-label="Select role walkthrough"
          style={{ '--role-accent': config.accent } as React.CSSProperties}
        >
          {pillRect.ready && (
            <span
              className="role-liquid-pill"
              aria-hidden="true"
              style={{
                left: `${pillRect.left}px`,
                width: `${pillRect.width}px`,
                background: config.accent,
              }}
            />
          )}
          {(['admin', 'operator', 'viewer'] as DemoRoleKey[]).map((key) => {
            const item = ROLE_CONFIGS[key];
            const Icon = item.icon;
            const active = key === activeRole;
            return (
              <button
                key={key}
                type="button"
                role="tab"
                aria-selected={active}
                className={`role-switch-btn ${active ? 'active' : ''}`}
                onClick={() => handleRoleSwitch(key)}
              >
                <Icon size={14} />
                <span>{item.label}</span>
              </button>
            );
          })}
        </div>
      </div>

      <div className="role-video-layout">
        {/* Animated Role Walkthrough Screen */}
        <div className="role-video-stage" style={{ '--role-accent': config.accent } as React.CSSProperties}>
          <div className="rv-topbar">
            <div className="gd-window-dots" aria-hidden="true">
              <span />
              <span />
              <span />
            </div>
            <span className="rv-window-title">
              <RoleIcon size={13} />
              {config.label} · {step.file}
            </span>
            <button
              type="button"
              className="rv-play-btn"
              aria-label={playing ? 'Pause walkthrough' : 'Play walkthrough'}
              onClick={() => setPlaying((p) => !p)}
            >
              {playing ? <Pause size={12} /> : <Play size={12} />}
              <span>{playing ? 'Pause' : 'Play'}</span>
            </button>
          </div>

          <div key={`${activeRole}-${stepIndex}`} className="rv-canvas">
            <div className="rv-canvas-head">
              <span className="rv-step-badge">{step.badge}</span>
              <span className="rv-step-counter">
                Step {stepIndex + 1} / {config.steps.length}
              </span>
            </div>

            <div className="rv-nodes-row">
              {step.nodes.map((node, i) => (
                <div key={node.label} className={`rv-node-card is-${node.state ?? 'active'}`}>
                  <span className="rv-node-icon" aria-hidden="true">
                    {activeRole === 'admin' && i === 0 && <UploadCloud size={14} />}
                    {activeRole === 'admin' && i === 1 && <Link2 size={14} />}
                    {activeRole === 'admin' && i === 2 && <Activity size={14} />}
                    {activeRole === 'operator' && i === 0 && <CheckCircle2 size={14} />}
                    {activeRole === 'operator' && i === 1 && <Wrench size={14} />}
                    {activeRole === 'operator' && i === 2 && <Lock size={14} />}
                    {activeRole === 'viewer' && i === 0 && <Eye size={14} />}
                    {activeRole === 'viewer' && i === 1 && <GitBranch size={14} />}
                    {activeRole === 'viewer' && i === 2 && <Sparkles size={14} />}
                  </span>
                  <div className="rv-node-copy">
                    <strong>{node.label}</strong>
                    <span>{node.kind}</span>
                  </div>
                </div>
              ))}
            </div>

            <div className={`rv-toast is-${step.toastTone}`}>
              <CheckCircle2 size={14} />
              <span>{step.toast}</span>
            </div>
          </div>

          <div className="rv-progress-track" aria-hidden="true">
            {config.steps.map((s, idx) => (
              <button
                key={s.title}
                type="button"
                className={`rv-progress-seg ${idx < stepIndex ? 'done' : ''} ${idx === stepIndex ? 'active' : ''}`}
                aria-label={`Jump to step ${idx + 1}: ${s.title}`}
                onClick={() => {
                  setStepIndex(idx);
                  setPlaying(false);
                }}
              >
                <span className={idx === stepIndex && playing ? 'rv-progress-fill is-running' : 'rv-progress-fill'} />
              </button>
            ))}
          </div>
        </div>

        {/* Role Description & Step Picker */}
        <div className="role-video-aside">
          <div className="role-aside-head">
            <span className="role-pill" style={{ borderColor: config.accent, color: config.accent }}>
              {config.label} · {config.pill}
            </span>
            <p className="role-aside-summary">{config.summary}</p>
          </div>

          <div className="rv-step-list" role="tablist" aria-label={`${config.label} workflow steps`}>
            {config.steps.map((s, idx) => (
              <button
                key={s.title}
                type="button"
                role="tab"
                aria-selected={idx === stepIndex}
                className={`rv-step-item ${idx === stepIndex ? 'active' : ''}`}
                style={idx === stepIndex ? ({ '--role-accent': config.accent } as React.CSSProperties) : undefined}
                onClick={() => {
                  setStepIndex(idx);
                  setPlaying(false);
                }}
              >
                <span className="rv-step-num">{idx + 1}</span>
                <span className="rv-step-text">
                  <strong>{s.title}</strong>
                  <span>{s.caption}</span>
                </span>
              </button>
            ))}
          </div>

          {onStartDemo && (
            <button
              type="button"
              className="btn-primary-sm rv-try-btn"
              onClick={() => onStartDemo(activeRole)}
            >
              <Play size={13} /> Try {config.label} Demo
            </button>
          )}
        </div>
      </div>
    </section>
  );
}
