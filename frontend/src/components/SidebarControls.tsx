import { Filter, Layers, Search } from 'lucide-react';
import type { AbstractionLevel, GraphNode, GraphStats } from '../types/graph';
import { DARK_PALETTE, getEdgeColor, LIGHT_PALETTE, type ThemeMode } from '../utils/exportSvg';

interface SidebarControlsProps {
  level: AbstractionLevel;
  onLevelChange: (level: AbstractionLevel) => void;
  systemFilter?: string;
  onSystemFilterChange?: (sys: string) => void;
  availableSystems?: string[];
  programFilter: string;
  onProgramFilterChange: (prog: string) => void;
  searchQuery: string;
  onSearchQueryChange: (q: string) => void;
  onRunSearch: () => void;
  searchResults: GraphNode[];
  searchStatus: 'idle' | 'empty' | 'no_match' | 'results';
  onPickSearchResult: (node: GraphNode) => void;
  activeNodeTypes: Set<string>;
  onToggleNodeType: (type: string) => void;
  activeRelTypes: Set<string>;
  onToggleRelType: (type: string) => void;
  stats: GraphStats | null;
  theme?: ThemeMode;
}

function buildLevels(stats: GraphStats | null): Array<{ id: AbstractionLevel; label: string; hint: string }> {
  const counts = stats?.nodesByType ?? {};
  const hasCobol = (counts.Program ?? 0) > 0 || (counts.Section ?? 0) > 0 || (counts.Paragraph ?? 0) > 0;
  const hasPoly = (counts.Module ?? 0) > 0 || (counts.Class ?? 0) > 0 || (counts.Function ?? 0) > 0;
  const hasSqlCols = (counts.Column ?? 0) > 0;

  const levels: Array<{ id: AbstractionLevel; label: string; hint: string }> = [
    {
      id: 'system',
      label: 'Overview',
      hint: 'Top-level architecture, modules, tables & entry points',
    },
    {
      id: 'program',
      label: hasCobol && !hasPoly ? 'Programs' : hasCobol ? 'Programs & Modules' : 'Modules & Tables',
      hint: 'Files, modules, tables & direct dependencies',
    },
    {
      id: 'section',
      label: hasCobol && !hasPoly ? 'Sections' : hasCobol ? 'Sections & Classes' : 'Classes & Symbols',
      hint: 'Classes, structures & internal units',
    },
    {
      id: 'paragraph',
      label: hasCobol && !hasPoly ? 'Paragraphs' : hasCobol ? 'Paragraphs & Functions' : 'Functions & Routes',
      hint: 'Functions, API endpoints & call flows',
    },
    {
      id: 'variable',
      label: hasSqlCols ? 'Variables & Columns' : 'Variables & Data',
      hint: 'Data fields, variables & table columns',
    },
  ];

  return levels;
}

export function SidebarControls({
  level,
  onLevelChange,
  systemFilter = '',
  onSystemFilterChange,
  availableSystems = [],
  programFilter,
  onProgramFilterChange,
  searchQuery,
  onSearchQueryChange,
  onRunSearch,
  searchResults,
  searchStatus,
  onPickSearchResult,
  activeNodeTypes,
  onToggleNodeType,
  activeRelTypes,
  onToggleRelType,
  stats,
  theme = 'light',
}: SidebarControlsProps) {
  const palette = theme === 'dark' ? DARK_PALETTE : LIGHT_PALETTE;

  const entityEntries = Object.entries(stats?.nodesByType ?? {})
    .filter(([t, count]) => t !== 'Enterprise' && t !== 'System' && count > 0)
    .sort((a, b) => b[1] - a[1]);

  const relEntries = Object.entries(stats?.edgesByType ?? {})
    .filter(([r, count]) => r !== 'HAS_SYSTEM' && count > 0)
    .sort((a, b) => b[1] - a[1]);

  return (
    <aside className="sidebar-rail">
      <section className="panel-card">
        <div className="panel-title">
          <Layers size={14} /> Views
        </div>
        <div className="level-list">
          {buildLevels(stats).map((l) => (
            <button
              key={l.id}
              type="button"
              title={l.hint}
              className={`level-btn ${level === l.id ? 'active' : ''}`}
              onClick={() => onLevelChange(l.id)}
            >
              <span className="level-name">{l.label}</span>
            </button>
          ))}
        </div>

        {onSystemFilterChange && availableSystems.length > 0 && (
          <>
            <label className="field-label" style={{ marginTop: 10 }}>
              Focus Project
            </label>
            <select
              aria-label="Filter by project"
              className="select-full"
              value={systemFilter}
              onChange={(e) => onSystemFilterChange(e.target.value)}
            >
              <option value="">All Projects</option>
              {availableSystems.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </>
        )}

        {programFilter && (
          <button
            type="button"
            className="filter-chip on"
            style={{ marginTop: 8, width: '100%', textAlign: 'left' }}
            onClick={() => onProgramFilterChange('')}
            title="Clear active unit focus"
          >
            Focused: {programFilter} &times;
          </button>
        )}
      </section>

      <section className="panel-card">
        <div className="panel-title">
          <Search size={14} /> Search
        </div>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            onRunSearch();
          }}
          className="search-row"
        >
          <input
            type="text"
            placeholder="Search file, function, table..."
            value={searchQuery}
            onChange={(e) => onSearchQueryChange(e.target.value)}
          />
          <button type="submit" className="btn-primary-sm">
            Find
          </button>
        </form>
        {searchStatus === 'empty' && (
          <div className="muted-text" style={{ marginTop: 6 }}>
            Enter a file, function, class, table, or symbol name.
          </div>
        )}
        {searchStatus === 'no_match' && (
          <div className="warn-box" style={{ marginTop: 8 }}>
            No matching entities found for &ldquo;{searchQuery}&rdquo;.
          </div>
        )}
        {searchResults.length > 0 && (
          <ul className="search-results">
            {searchResults.map((node) => (
              <li key={node.id}>
                <button type="button" onClick={() => onPickSearchResult(node)}>
                  <span className="badge-type">{node.nodeType}</span>
                  <span className="truncate">{node.label}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="panel-card">
        <div
          className="panel-title"
          title={stats ? `Filter entity and relationship types (${stats.totalNodes} nodes)` : 'Filter entity and relationship types'}
        >
          <Filter size={14} /> Filters
        </div>

        {entityEntries.length === 0 && relEntries.length === 0 ? (
          <div className="muted-text">Ingest a project or schema to inspect entity and relationship filters.</div>
        ) : (
          <>
            {entityEntries.length > 0 && (
              <>
                <div className="chip-group-label">Entity Types</div>
                <div className="entity-filter-grid">
                  {entityEntries.map(([t, count]) => {
                    const isOn = activeNodeTypes.has(t);
                    const dotColor = palette[t]?.bg ?? '#64748b';
                    return (
                      <button
                        key={t}
                        type="button"
                        className={`entity-filter-row ${isOn ? 'on' : 'off'}`}
                        onClick={() => onToggleNodeType(t)}
                        title={`${t} (${count})`}
                      >
                        <span className="entity-filter-dot" style={{ background: dotColor }} />
                        <span className="truncate">{t}</span>{' '}
                        <span className="entity-filter-count">({count})</span>
                      </button>
                    );
                  })}
                </div>
              </>
            )}

            {relEntries.length > 0 && (
              <>
                <div className="chip-group-label" style={{ marginTop: 12 }}>
                  Relationship Types
                </div>
                <div className="chip-grid">
                  {relEntries.map(([r]) => (
                    <button
                      key={r}
                      type="button"
                      className={`rel-filter-chip ${activeRelTypes.has(r) ? 'on' : ''}`}
                      onClick={() => onToggleRelType(r)}
                    >
                      <span className="rel-swatch" style={{ background: getEdgeColor(r, theme) }} />
                      <span>{r}</span>
                    </button>
                  ))}
                </div>
              </>
            )}
          </>
        )}
      </section>
    </aside>
  );
}
