import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import {
  Activity,
  ArrowRight,
  Database,
  Download,
  FolderGit2,
  MessageSquare,
  Moon,
  Play,
  Shield,
  Sun,
  UserCheck,
  UserPlus,
  Users,
  X,
} from 'lucide-react';
import { getDemoUser, loadDemoState, setActiveDemoRole } from '../demo/demoSandbox';
import type { AuthUser, HealthResponse, UserRole } from '../types/graph';
import { AuthPortal } from './AuthPortal';
import type { ThemeMode } from './GraphCanvas';

interface LandingPageProps {
  health: HealthResponse | null;
  theme: ThemeMode;
  onToggleTheme: () => void;
  demoViewerEnabled: boolean;
  onAuthenticated: (user: AuthUser, welcomeNotice?: string | null) => void;
  onOpenAuthPage?: (mode: 'login' | 'register') => void;
}

interface FlowNode {
  id: string;
  tier: 'entry' | 'logic' | 'data';
  title: string;
  subtitle: string;
  accent: string;
  summary: string;
  connectedTo: string[];
}

interface FlowLink {
  id: string;
  from: string;
  to: string;
  x1: number;
  y1: number;
  x2: number;
  y2: number;
}

const FLOW_NODES: FlowNode[] = [
  {
    id: 'login-route',
    tier: 'entry',
    title: 'Customer Portal',
    subtitle: 'Online banking screen',
    accent: '#818cf8',
    summary: 'Customer Portal calls Check Account before reading balances from Accounts Table.',
    connectedTo: ['check-password', 'users-table'],
  },
  {
    id: 'loan-flow',
    tier: 'entry',
    title: 'Nightly Billing',
    subtitle: 'Legacy batch program',
    accent: '#60a5fa',
    summary: 'Nightly Billing triggers Interest Engine to update Loans Table.',
    connectedTo: ['rate-calc', 'loans-table'],
  },
  {
    id: 'check-password',
    tier: 'logic',
    title: 'Check Account',
    subtitle: 'Verifies customer access',
    accent: '#34d399',
    summary: 'Check Account verifies permissions for Customer Portal using Accounts Table.',
    connectedTo: ['login-route', 'users-table'],
  },
  {
    id: 'rate-calc',
    tier: 'logic',
    title: 'Interest Engine',
    subtitle: 'Calculates monthly rate',
    accent: '#2dd4bf',
    summary: 'Interest Engine calculates charges for Nightly Billing across Accounts Table and Loans Table.',
    connectedTo: ['loan-flow', 'loans-table', 'users-table'],
  },
  {
    id: 'users-table',
    tier: 'data',
    title: 'Accounts Table',
    subtitle: 'Balances & status',
    accent: '#fbbf24',
    summary: 'Accounts Table is shared by both Customer Portal and Nightly Billing via Interest Engine.',
    connectedTo: ['login-route', 'check-password', 'rate-calc'],
  },
  {
    id: 'loans-table',
    tier: 'data',
    title: 'Loans Table',
    subtitle: 'Rates & due amounts',
    accent: '#f472b6',
    summary: 'Loans Table stores loan balances recalculated by Interest Engine.',
    connectedTo: ['loan-flow', 'rate-calc'],
  },
];

const FLOW_EDGES: Array<{ id: string; from: string; to: string }> = [
  { id: 'l1', from: 'login-route', to: 'check-password' },
  { id: 'l2', from: 'loan-flow', to: 'rate-calc' },
  { id: 'l3', from: 'check-password', to: 'users-table' },
  { id: 'l4', from: 'rate-calc', to: 'users-table' },
  { id: 'l5', from: 'rate-calc', to: 'loans-table' },
];

const FALLBACK_LINKS: FlowLink[] = [
  { id: 'l1', from: 'login-route', to: 'check-password', x1: 174, y1: 75, x2: 206, y2: 75 },
  { id: 'l2', from: 'loan-flow', to: 'rate-calc', x1: 174, y1: 151, x2: 206, y2: 151 },
  { id: 'l3', from: 'check-password', to: 'users-table', x1: 380, y1: 75, x2: 412, y2: 75 },
  { id: 'l4', from: 'rate-calc', to: 'users-table', x1: 380, y1: 146, x2: 412, y2: 80 },
  { id: 'l5', from: 'rate-calc', to: 'loans-table', x1: 380, y1: 151, x2: 412, y2: 151 },
];

const KEY_FEATURES = [
  {
    id: 'upload',
    title: 'Turn any project into a visual map',
    description:
      'Drop in a folder, ZIP file, GitHub link, or database and see how files, functions, and tables connect.',
    badge: 'Any project source',
    example: 'Drop a folder or paste a GitHub link to inspect every relationship.',
    icon: FolderGit2,
  },
  {
    id: 'impact',
    title: 'See what breaks before editing',
    description:
      'Click any screen, function, or table column to highlight everything that depends on it upstream and downstream.',
    badge: 'Change safety',
    example: 'Click a table column once and immediately see every module that reads it.',
    icon: Activity,
  },
  {
    id: 'questions',
    title: 'Ask questions in plain English',
    description:
      'Ask what a file does or where a table is used and get clear answers linked right back to the exact file and line.',
    badge: 'Plain-English answers',
    example: '"Which modules touch Users Table?" returns direct answers with line links.',
    icon: MessageSquare,
  },
  {
    id: 'export',
    title: 'Search, arrange, and download',
    description:
      'Find any item fast, switch layouts, group related files together, and download your map as PNG, SVG, JSON, or CSV.',
    badge: 'Instant exports',
    example: 'Save clean high-res graph images or structured exports in one click.',
    icon: Download,
  },
];

const TEAM_MEMBERS = [
  { name: 'Nanditha P', role: 'Creator & Developer', initials: 'NP' },
];

function ConstellationBackdrop({ theme }: { theme: ThemeMode }) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    let ctx: CanvasRenderingContext2D | null = null;
    try {
      ctx = canvas.getContext('2d');
    } catch {
      ctx = null;
    }
    if (!ctx) return;

    const reduceMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false;
    let rafId = 0;
    let width = window.innerWidth || 1280;
    let height = window.innerHeight || 800;
    const pointer = { x: -9999, y: -9999, active: false };

    interface Vertex {
      x: number;
      y: number;
      vx: number;
      vy: number;
      r: number;
    }

    const count = Math.min(48, Math.max(24, Math.floor((width * height) / 36000)));
    const nodes: Vertex[] = Array.from({ length: count }, (_, idx) => {
      const seedA = Math.sin(idx * 12.9898) * 43758.5453;
      const seedB = Math.cos(idx * 78.233) * 24634.6345;
      const rx = seedA - Math.floor(seedA);
      const ry = seedB - Math.floor(seedB);
      return {
        x: rx * width,
        y: ry * height,
        vx: ((idx % 2 === 0 ? 1 : -1) * (0.14 + (idx % 5) * 0.04)),
        vy: ((idx % 3 === 0 ? -1 : 1) * (0.12 + (idx % 4) * 0.04)),
        r: 1.4 + (idx % 3) * 0.55,
      };
    });

    const syncSize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = window.innerWidth || 1280;
      height = window.innerHeight || 800;
      canvas.width = Math.floor(width * dpr);
      canvas.height = Math.floor(height * dpr);
      canvas.style.width = `${width}px`;
      canvas.style.height = `${height}px`;
      ctx?.setTransform(dpr, 0, 0, dpr, 0, 0);
    };

    const drawFrame = () => {
      if (!ctx) return;
      ctx.clearRect(0, 0, width, height);

      const dark = theme === 'dark';
      const lineBase = dark ? '129, 140, 248' : '67, 56, 202';
      const dotBase = dark ? '52, 211, 153' : '16, 185, 129';
      const maxDist = 175;
      const pointerDist = 210;

      for (let i = 0; i < nodes.length; i += 1) {
        const a = nodes[i];
        if (!reduceMotion) {
          a.x += a.vx;
          a.y += a.vy;
          if (a.x < -20) a.x = width + 20;
          if (a.x > width + 20) a.x = -20;
          if (a.y < -20) a.y = height + 20;
          if (a.y > height + 20) a.y = -20;
        }

        for (let j = i + 1; j < nodes.length; j += 1) {
          const b = nodes[j];
          const dx = a.x - b.x;
          const dy = a.y - b.y;
          const dist = Math.hypot(dx, dy);
          if (dist > maxDist) continue;

          let alpha = (1 - dist / maxDist) * (dark ? 0.16 : 0.12);
          if (pointer.active) {
            const mx = (a.x + b.x) / 2 - pointer.x;
            const my = (a.y + b.y) / 2 - pointer.y;
            const pDist = Math.hypot(mx, my);
            if (pDist < pointerDist) {
              alpha += (1 - pDist / pointerDist) * (dark ? 0.24 : 0.18);
            }
          }
          ctx.beginPath();
          ctx.moveTo(a.x, a.y);
          ctx.lineTo(b.x, b.y);
          ctx.strokeStyle = `rgba(${lineBase}, ${alpha.toFixed(3)})`;
          ctx.lineWidth = 1;
          ctx.stroke();
        }

        if (pointer.active) {
          const pd = Math.hypot(a.x - pointer.x, a.y - pointer.y);
          if (pd < pointerDist) {
            const pAlpha = (1 - pd / pointerDist) * (dark ? 0.34 : 0.24);
            ctx.beginPath();
            ctx.moveTo(a.x, a.y);
            ctx.lineTo(pointer.x, pointer.y);
            ctx.strokeStyle = `rgba(${dotBase}, ${pAlpha.toFixed(3)})`;
            ctx.lineWidth = 1.1;
            ctx.stroke();
          }
        }
      }

      for (let i = 0; i < nodes.length; i += 1) {
        const n = nodes[i];
        let dotAlpha = dark ? 0.32 : 0.24;
        if (pointer.active) {
          const pd = Math.hypot(n.x - pointer.x, n.y - pointer.y);
          if (pd < pointerDist) dotAlpha += (1 - pd / pointerDist) * 0.45;
        }
        ctx.beginPath();
        ctx.arc(n.x, n.y, n.r, 0, Math.PI * 2);
        ctx.fillStyle = i % 3 === 0 ? `rgba(${dotBase}, ${dotAlpha.toFixed(3)})` : `rgba(${lineBase}, ${dotAlpha.toFixed(3)})`;
        ctx.fill();
      }

      if (!reduceMotion) {
        rafId = window.requestAnimationFrame(drawFrame);
      }
    };

    const onPointerMove = (e: PointerEvent) => {
      pointer.x = e.clientX;
      pointer.y = e.clientY;
      pointer.active = true;
    };
    const onPointerLeave = () => {
      pointer.active = false;
    };

    syncSize();
    drawFrame();
    window.addEventListener('resize', syncSize);
    window.addEventListener('pointermove', onPointerMove, { passive: true });
    window.addEventListener('pointerleave', onPointerLeave);

    return () => {
      window.cancelAnimationFrame(rafId);
      window.removeEventListener('resize', syncSize);
      window.removeEventListener('pointermove', onPointerMove);
      window.removeEventListener('pointerleave', onPointerLeave);
    };
  }, [theme]);

  return <canvas ref={canvasRef} className="constellation-canvas" aria-hidden="true" />;
}

function CodeMapPreview() {
  const [selectedId, setSelectedId] = useState<string>('check-password');
  const [hoveredId, setHoveredId] = useState<string | null>(null);
  const [focusPath, setFocusPath] = useState<boolean>(true);
  const [previewRole, setPreviewRole] = useState<'admin' | 'operator' | 'viewer'>('admin');
  const stageRef = useRef<HTMLDivElement | null>(null);
  const [stageBox, setStageBox] = useState<{ w: number; h: number; links: FlowLink[] }>({
    w: 600,
    h: 210,
    links: FALLBACK_LINKS,
  });

  const measureLinks = useCallback(() => {
    const stageEl = stageRef.current;
    if (!stageEl) return;
    const stageRect = stageEl.getBoundingClientRect();
    if (stageRect.width < 100 || stageRect.height < 60) return;

    const cardEls = stageEl.querySelectorAll<HTMLElement>('[data-flow-node]');
    const rects = new Map<string, DOMRect>();
    cardEls.forEach((el) => {
      const id = el.dataset.flowNode;
      if (id) rects.set(id, el.getBoundingClientRect());
    });

    const computed: FlowLink[] = [];
    for (const edge of FLOW_EDGES) {
      const src = rects.get(edge.from);
      const dst = rects.get(edge.to);
      if (!src || !dst) continue;
      computed.push({
        id: edge.id,
        from: edge.from,
        to: edge.to,
        x1: src.right - stageRect.left,
        y1: src.top - stageRect.top + src.height / 2,
        x2: dst.left - stageRect.left,
        y2: dst.top - stageRect.top + dst.height / 2,
      });
    }
    if (computed.length === FLOW_EDGES.length) {
      setStageBox({
        w: Math.round(stageRect.width),
        h: Math.round(stageRect.height),
        links: computed,
      });
    }
  }, []);

  useLayoutEffect(() => {
    measureLinks();
    const stageEl = stageRef.current;
    if (!stageEl || typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(() => measureLinks());
    ro.observe(stageEl);
    window.addEventListener('resize', measureLinks);
    document.fonts?.ready?.then(() => measureLinks()).catch(() => undefined);
    return () => {
      ro.disconnect();
      window.removeEventListener('resize', measureLinks);
    };
  }, [measureLinks]);

  const activeId = hoveredId ?? selectedId;
  const activeNode = FLOW_NODES.find((n) => n.id === activeId) ?? FLOW_NODES[2];

  const isHighlightedNode = (nodeId: string) => {
    if (!focusPath && !hoveredId) return true;
    return nodeId === activeNode.id || activeNode.connectedTo.includes(nodeId);
  };

  const isHighlightedLink = (link: FlowLink) => {
    if (!focusPath && !hoveredId) return true;
    return link.from === activeNode.id || link.to === activeNode.id;
  };

  const tiers: Array<{ key: FlowNode['tier']; label: string }> = [
    { key: 'entry', label: 'Screens & Routes' },
    { key: 'logic', label: 'Functions' },
    { key: 'data', label: 'Database Tables' },
  ];

  const handleCardPointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    e.currentTarget.style.setProperty('--mx', `${e.clientX - rect.left}px`);
    e.currentTarget.style.setProperty('--my', `${e.clientY - rect.top}px`);
  };

  const previewRoles: Record<'admin' | 'operator' | 'viewer', { label: string; tag: string; file: string; action: string; accent: string }> = {
    admin: {
      label: 'Admin',
      tag: 'Full Control',
      file: 'ACCTMGR.cbl',
      action: 'Shared node link · Silent edit saved · Sees linked operator activity',
      accent: '#818cf8',
    },
    operator: {
      label: 'Operator',
      tag: 'Build & Edit',
      file: 'RATECALC.cbl',
      action: 'Uploaded 3 files · Updated node note · Opt-in link active',
      accent: '#34d399',
    },
    viewer: {
      label: 'Viewer',
      tag: 'Read-Only',
      file: 'LOAN_LEDGER.sql',
      action: 'Tracing impact path · Asked AI question · Edits locked',
      accent: '#60a5fa',
    },
  };
  const currentPreviewRole = previewRoles[previewRole];

  return (
    <div className="glass-diagram-card" data-ui="true" onPointerMove={handleCardPointerMove}>
      <div className="gd-window-bar">
        <div className="gd-window-dots" aria-hidden="true">
          <span />
          <span />
          <span />
        </div>
        <span className="gd-window-path">graphtrace / sample-preview</span>
        <div className="gd-toggle-group" role="tablist" aria-label="Diagram display mode">
          <button
            type="button"
            role="tab"
            aria-selected={!focusPath}
            className={`gd-toggle-btn ${!focusPath ? 'active' : ''}`}
            onClick={() => setFocusPath(false)}
          >
            All links
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={focusPath}
            className={`gd-toggle-btn ${focusPath ? 'active' : ''}`}
            onClick={() => setFocusPath(true)}
          >
            Follow path
          </button>
        </div>
      </div>

      <div className="gd-header">
        <div className="gd-heading-group">
          <span className="gd-title">Interactive connection map</span>
          <span className="gd-subtitle">Hover or click any block to trace links</span>
        </div>
      </div>

      <div className="gd-stage" ref={stageRef}>
        <svg
          className="gd-lines-svg"
          viewBox={`0 0 ${stageBox.w} ${stageBox.h}`}
          preserveAspectRatio="none"
          aria-hidden="true"
        >
          {stageBox.links.map((link) => {
            const active = isHighlightedLink(link);
            const midX = (link.x1 + link.x2) / 2;
            const pathD = `M ${link.x1} ${link.y1} C ${midX} ${link.y1}, ${midX} ${link.y2}, ${link.x2} ${link.y2}`;
            return (
              <g key={link.id} className={`gd-edge ${active ? 'is-active' : 'is-dimmed'}`}>
                <path d={pathD} className="gd-edge-base" />
                {active && <path d={pathD} className="gd-edge-flow" />}
              </g>
            );
          })}
        </svg>

        <div className="gd-columns">
          {tiers.map((tier) => (
            <div key={tier.key} className="gd-col">
              <div className="gd-col-label">{tier.label}</div>
              <div className="gd-col-cards">
                {FLOW_NODES.filter((n) => n.tier === tier.key).map((node) => {
                  const isActive = node.id === activeNode.id;
                  const isConnected = isHighlightedNode(node.id);
                  return (
                    <button
                      key={node.id}
                      type="button"
                      data-flow-node={node.id}
                      className={`gd-node-card ${isActive ? 'is-selected' : ''} ${
                        isConnected ? 'is-lit' : 'is-dimmed'
                      }`}
                      onMouseEnter={() => setHoveredId(node.id)}
                      onMouseLeave={() => setHoveredId(null)}
                      onFocus={() => setHoveredId(node.id)}
                      onBlur={() => setHoveredId(null)}
                      onClick={() => setSelectedId(node.id)}
                    >
                      <span className="gd-node-accent" style={{ background: node.accent }} />
                      <span className="gd-node-text">
                        <strong>{node.title}</strong>
                        <span>{node.subtitle}</span>
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="gd-footer">
        <span className="gd-footer-dot" style={{ background: activeNode.accent }} />
        <p>{activeNode.summary}</p>
      </div>

      <div className="gd-role-preview" role="region" aria-label="Role preview on demo file">
        <div className="gd-role-tabs" role="tablist" aria-label="Preview workspace role">
          {(['admin', 'operator', 'viewer'] as const).map((r) => (
            <button
              key={r}
              type="button"
              role="tab"
              aria-selected={previewRole === r}
              className={`gd-role-tab ${previewRole === r ? 'active' : ''}`}
              onClick={() => setPreviewRole(r)}
            >
              {previewRoles[r].label}
            </button>
          ))}
        </div>
        <div className="gd-role-live-row">
          <span className="gd-role-badge" style={{ borderColor: currentPreviewRole.accent, color: currentPreviewRole.accent }}>
            {currentPreviewRole.tag}
          </span>
          <span className="gd-role-file">{currentPreviewRole.file}</span>
          <span className="gd-role-action">{currentPreviewRole.action}</span>
        </div>
      </div>
    </div>
  );
}

export function ProjectTeamOverview() {
  return (
    <div className="about-overview-stack">
      <div className="about-plain-card">
        <h3>What GraphTrace does</h3>
        <p>
          Upload a project folder, GitHub link, or database and see how screens, functions, and tables connect before
          making changes.
        </p>
      </div>
      <div className="team-pill-row">
        {TEAM_MEMBERS.map((m) => (
          <div key={m.name} className="team-pill-item">
            <span className="team-avatar" aria-hidden="true">
              {m.initials}
            </span>
            <div className="team-meta">
              <span className="team-person">{m.name}</span>
              <span className="team-role">{m.role}</span>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

export function LandingPage({
  health,
  theme,
  onToggleTheme,
  demoViewerEnabled,
  onAuthenticated,
}: LandingPageProps) {
  const [authDialogMode, setAuthDialogMode] = useState<'login' | 'register' | null>(null);
  const [demoDialogOpen, setDemoDialogOpen] = useState(false);
  const [activeFeatureId, setActiveFeatureId] = useState<string>(KEY_FEATURES[0].id);

  const handleStartDemo = (role: UserRole) => {
    loadDemoState();
    setActiveDemoRole(role);
    setDemoDialogOpen(false);
    onAuthenticated(getDemoUser(role), null);
  };

  useEffect(() => {
    if (!authDialogMode && !demoDialogOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setAuthDialogMode(null);
        setDemoDialogOpen(false);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [authDialogMode, demoDialogOpen]);

  const scrollToSection = (id: string) => {
    document.getElementById(id)?.scrollIntoView?.({ behavior: 'smooth', block: 'start' });
  };

  const activeFeature = KEY_FEATURES.find((f) => f.id === activeFeatureId) ?? KEY_FEATURES[0];
  const ActiveFeatureIcon = activeFeature.icon;

  return (
    <div className="site-shell glass-landing">
      <div className="glass-ambient" aria-hidden="true">
        <ConstellationBackdrop theme={theme} />
        <span className="ambient-orb orb-one" />
        <span className="ambient-orb orb-two" />
        <span className="ambient-orb orb-three" />
      </div>

      <div className="glass-container">
        <header className="glass-nav">
          <div className="brand-block" title="GraphTrace">
            <div className="brand-mark" aria-hidden="true">
              <svg width="16" height="16" viewBox="0 0 20 20" fill="none">
                <path d="M5 14L10 5L15 14" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" />
                <path d="M5 14H15" stroke="currentColor" strokeWidth="1.5" strokeOpacity="0.65" strokeLinecap="round" />
                <circle cx="10" cy="5" r="2.2" fill="currentColor" />
                <circle cx="5" cy="14" r="2.2" fill="currentColor" />
                <circle cx="15" cy="14" r="2.2" fill="currentColor" />
              </svg>
            </div>
            <span className="brand-title">GraphTrace</span>
          </div>

          <nav className="glass-nav-links" aria-label="Primary navigation">
            <button type="button" className="nav-glass-link" onClick={() => scrollToSection('sec-features')}>
              Features
            </button>
            <button type="button" className="nav-glass-link" onClick={() => scrollToSection('sec-roles')}>
              Roles
            </button>
            <button type="button" className="nav-glass-link" onClick={() => scrollToSection('sec-team')}>
              Author
            </button>
            <button type="button" className="nav-glass-link" onClick={() => setAuthDialogMode('login')}>
              Login
            </button>
            <button type="button" className="nav-glass-link" onClick={() => setAuthDialogMode('register')}>
              Sign Up
            </button>
          </nav>

          <div className="glass-nav-actions">
            <span
              className={`status-pill ${health === null ? '' : health.neo4j.connected ? 'ok' : 'bad'}`}
              title={health === null ? 'Waking backend service...' : undefined}
            >
              <Database size={13} />
              {health === null ? 'Waking backend...' : health.neo4j.connected ? 'Neo4j Live' : 'Neo4j Offline'}
            </span>
            <button
              type="button"
              className="icon-btn glass-icon-btn"
              aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
              title={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
              onClick={onToggleTheme}
            >
              {theme === 'dark' ? <Sun size={15} /> : <Moon size={15} />}
            </button>
          </div>
        </header>

        <main className="glass-main">
          <section className="glass-hero-centered">
            <div className="hero-pill-note">
              <span className="hero-pill-dot" aria-hidden="true" />
              <span>Legacy code hides how things connect. We bring it into view.</span>
            </div>

            <h1 className="site-h1 site-h1-centered">
              See Inside <span className="hero-accent-word">Legacy Systems</span>
              <br />
              Before You Change a Line.
            </h1>

            <p className="site-hero-lead site-hero-lead-centered">
              Turn complex programs, databases, and repositories into one interactive map so you can trace
              dependencies, spot hidden impact, and get answers in plain English.
            </p>

            <div className="hero-actions hero-actions-centered">
              <button
                type="button"
                className="site-cta-btn glass-cta-primary"
                onClick={() => setAuthDialogMode('login')}
              >
                <span>Login</span>
                <ArrowRight size={16} className="btn-arrow-icon" />
              </button>
              <button
                type="button"
                className="glass-cta-secondary hero-secondary-btn"
                onClick={() => setAuthDialogMode('register')}
              >
                <UserPlus size={14} /> Create account
              </button>
              <button
                type="button"
                className="glass-cta-secondary hero-secondary-btn"
                onClick={() => setDemoDialogOpen(true)}
              >
                <Play size={14} /> Try Demo
              </button>
            </div>

            <div className="glass-hero-stage">
              <CodeMapPreview />
            </div>
          </section>

          <section id="sec-features" className="features-split-stage">
            <div className="features-spotlight-col">
              <div className="section-head-plain">
                <h2>What GraphTrace does</h2>
                <p>Built to help you read unfamiliar systems without digging through every file.</p>
              </div>

              <div key={activeFeature.id} className="feature-spotlight-card">
                <div className="spotlight-top">
                  <span className="feature-icon-wrap is-lit" aria-hidden="true">
                    <ActiveFeatureIcon size={18} />
                  </span>
                  <span className="spotlight-badge">{activeFeature.badge}</span>
                </div>
                <h3>{activeFeature.title}</h3>
                <p>{activeFeature.description}</p>
                <div className="spotlight-example">{activeFeature.example}</div>
              </div>
            </div>

            <div className="features-track-col" role="tablist" aria-label="GraphTrace capabilities">
              {KEY_FEATURES.map((feat) => {
                const Icon = feat.icon;
                const active = feat.id === activeFeatureId;
                return (
                  <button
                    key={feat.id}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    className={`feature-track-row ${active ? 'active' : ''}`}
                    onMouseEnter={() => setActiveFeatureId(feat.id)}
                    onFocus={() => setActiveFeatureId(feat.id)}
                    onClick={() => setActiveFeatureId(feat.id)}
                  >
                    <span className="feature-icon-wrap" aria-hidden="true">
                      <Icon size={17} />
                    </span>
                    <span className="feature-track-copy">
                      <strong>{feat.title}</strong>
                      <span>{feat.description}</span>
                    </span>
                  </button>
                );
              })}
            </div>
          </section>

          <section id="sec-roles" className="roles-showcase-band">
            <div className="section-head-plain roles-head">
              <h2>Three roles, clear boundaries</h2>
              <p>Every workspace separates ownership, editing, and read-only exploration by design.</p>
            </div>
            <div className="roles-grid">
              <div className="role-showcase-card">
                <div className="role-card-top">
                  <span className="role-dot" style={{ background: '#818cf8' }} />
                  <strong>Admin</strong>
                  <span className="role-pill">Owner</span>
                </div>
                <p>
                  Creates and owns the workspace. Uploads repositories, invites operators, shares specific node links,
                  and monitors activity only from operators who explicitly opt in.
                </p>
              </div>
              <div className="role-showcase-card">
                <div className="role-card-top">
                  <span className="role-dot" style={{ background: '#34d399' }} />
                  <strong>Operator</strong>
                  <span className="role-pill">Builder</span>
                </div>
                <p>
                  Uploads code files, edits notes on projects they manage, and can remove only their own uploads.
                  Admin-owned projects stay protected from accidental deletion.
                </p>
              </div>
              <div className="role-showcase-card">
                <div className="role-card-top">
                  <span className="role-dot" style={{ background: '#60a5fa' }} />
                  <strong>Viewer</strong>
                  <span className="role-pill">Read-Only</span>
                </div>
                <p>
                  Explores the visual graph, traces upstream and downstream change impact, and asks plain-English
                  questions backed by graph evidence — with edits and uploads locked.
                </p>
              </div>
            </div>
            <div className="how-it-works-strip" aria-label="How GraphTrace works">
              <div className="how-step">
                <span className="how-num">1</span>
                <span><strong>Upload or connect</strong> a GitHub repo, ZIP, or SQL/COBOL files.</span>
              </div>
              <div className="how-step">
                <span className="how-num">2</span>
                <span><strong>Map &amp; trace</strong> dependencies, impact paths, and ask AI grounded in the graph.</span>
              </div>
              <div className="how-step">
                <span className="how-num">3</span>
                <span><strong>Try Demo or invite</strong> your team with strict Admin, Operator, and Viewer controls.</span>
              </div>
            </div>
          </section>

          <section id="sec-team" className="team-strip-band">
            <div className="team-strip-head">
              <h2>Built By</h2>
              <p>Designed and developed by Nanditha P.</p>
            </div>
            <div className="team-pill-row">
              {TEAM_MEMBERS.map((m) => (
                <div key={m.name} className="team-pill-item">
                  <span className="team-avatar" aria-hidden="true">
                    {m.initials}
                  </span>
                  <div className="team-meta">
                    <span className="team-person">{m.name}</span>
                    <span className="team-role">{m.role}</span>
                  </div>
                </div>
              ))}
            </div>
          </section>
        </main>

        <footer className="glass-footer-strip">
          <span>GraphTrace · Built by Nanditha P</span>
          <span>Visual code &amp; database explorer</span>
        </footer>
      </div>

      {demoDialogOpen && (
        <div className="auth-popup-backdrop" onClick={() => setDemoDialogOpen(false)}>
          <div
            className="auth-popup-card"
            role="dialog"
            aria-modal="true"
            aria-labelledby="demo-dialog-title"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="auth-popup-head">
              <div className="brand-block">
                <span className="brand-title" id="demo-dialog-title">Choose Demo Role</span>
              </div>
              <button
                type="button"
                className="icon-btn glass-icon-btn"
                aria-label="Close demo selector"
                onClick={() => setDemoDialogOpen(false)}
              >
                <X size={16} />
              </button>
            </div>
            <p className="muted-text" style={{ fontSize: 13, marginBottom: 14 }}>
              Explore a private interactive preview with sample data. Changes stay local to your session.
            </p>
            <div className="stack-sm">
              <button
                type="button"
                className="btn-secondary-sm"
                style={{ justifyContent: 'flex-start', padding: '12px 14px', gap: 10, textAlign: 'left' }}
                onClick={() => handleStartDemo('admin')}
              >
                <Shield size={16} />
                <span>
                  <strong>Admin</strong>
                  <span className="muted-text" style={{ display: 'block', fontSize: 12 }}>
                    Share links, request operator links, silent edits &amp; activity log
                  </span>
                </span>
              </button>
              <button
                type="button"
                className="btn-secondary-sm"
                style={{ justifyContent: 'flex-start', padding: '12px 14px', gap: 10, textAlign: 'left' }}
                onClick={() => handleStartDemo('operator')}
              >
                <Users size={16} />
                <span>
                  <strong>Operator</strong>
                  <span className="muted-text" style={{ display: 'block', fontSize: 12 }}>
                    Accept/decline admin links &amp; edit shared nodes independently
                  </span>
                </span>
              </button>
              <button
                type="button"
                className="btn-secondary-sm"
                style={{ justifyContent: 'flex-start', padding: '12px 14px', gap: 10, textAlign: 'left' }}
                onClick={() => handleStartDemo('viewer')}
              >
                <UserCheck size={16} />
                <span>
                  <strong>Viewer</strong>
                  <span className="muted-text" style={{ display: 'block', fontSize: 12 }}>
                    Read-only graph exploration, impact analysis &amp; sample queries
                  </span>
                </span>
              </button>
            </div>
          </div>
        </div>
      )}

      {authDialogMode && (
        <div className="auth-popup-backdrop" onClick={() => setAuthDialogMode(null)}>
          <div
            className="auth-popup-card"
            role="dialog"
            aria-modal="true"
            aria-labelledby="auth-modal-title"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="auth-popup-head">
              <div className="brand-block">
                <span className="brand-title">GraphTrace</span>
              </div>
              <button
                type="button"
                className="icon-btn glass-icon-btn"
                aria-label="Close authentication popup"
                onClick={() => setAuthDialogMode(null)}
              >
                <X size={16} />
              </button>
            </div>
            <AuthPortal
              initialMode={authDialogMode}
              demoViewerEnabled={demoViewerEnabled}
              onAuthenticated={(user, welcomeNotice) => {
                setAuthDialogMode(null);
                onAuthenticated(user, welcomeNotice);
              }}
            />
          </div>
        </div>
      )}
    </div>
  );
}

interface AboutTeamModalProps {
  open: boolean;
  onClose: () => void;
}

export function AboutTeamModal({ open, onClose }: AboutTeamModalProps) {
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
    <div className="modal-backdrop" onClick={onClose}>
      <div
        className="modal-card"
        style={{ maxWidth: 820 }}
        role="dialog"
        aria-modal="true"
        aria-labelledby="about-modal-title"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="modal-header">
          <h2 id="about-modal-title">About GraphTrace</h2>
          <button type="button" className="icon-btn" aria-label="Close about dialog" onClick={onClose}>
            <X size={16} />
          </button>
        </div>
        <ProjectTeamOverview />
      </div>
    </div>
  );
}
