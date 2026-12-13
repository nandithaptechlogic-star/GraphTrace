import { Filter, Layers, Search } from 'lucide-react';
import type { AbstractionLevel, GraphNode, GraphStats } from '../types/graph';
import { DARK_PALETTE, LIGHT_PALETTE, type ThemeMode } from '../utils/exportSvg';

interface SidebarControlsProps {
  level: AbstractionLevel;
  onLevelChange: (level: AbstractionLevel) => void;
  systemFilter?: string;
  onSystemFilterChange?: (sys: string) => void;
  availableSystems?: string[];
  programFilter: string;
  onProgramFilterChange: (prog: string) => void;
  availablePrograms: string[];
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
  const hasPoly = (counts.Module ?? 0) > 0 || (counts.Class ?? 0) > 0 || (counts.Function ?? 0) > 0;
  const hasSqlCols = (counts.Column ?? 0) > 0;
  return [
    { id: 'enterprise', label: '1. Enterprise', hint: 'Top-level domains & systems' },
    { id: 'system', label: '2. System', hint: 'Applications, systems & shared stores' },
    {
      id: 'program',
      label: hasPoly ? '3. Program / Module' : '3. Program',
      hint: hasPoly ? 'Programs, modules, tables & rules' : 'Calls, data stores & business rules',
    },
    {
      id: 'section',
      label: hasPoly ? '4. Section / Class' : '4. Section',
      hint: hasPoly ? 'COBOL sections, classes & methods' : 'COBOL PROCEDURE DIVISION sections',
    },
    {
      id: 'paragraph',
      label: hasPoly ? '5. Paragraph / Function' : '5. Paragraph',
      hint: hasPoly ? 'Paragraphs, functions, calls & I/O' : 'Execution paragraphs, performs & I/O',
    },
    {
      id: 'variable',
      label: hasSqlCols ? '6. Variable / Column' : '6. Variable',
      hint: hasSqlCols ? 'Copybooks, variables & table columns' : 'Copybook & working-storage data items',
    },
  ];
}

const BASE_NODE_TYPES = ['System', 'Program', 'Section', 'Paragraph', 'File', 'Table', 'BusinessRule', 'Variable'];
const BASE_REL_TYPES = ['CALLS', 'PERFORMS', 'READS', 'WRITES', 'APPLIES', 'USES', 'DEFINES', 'CHILD_OF', 'REFERENCES'];

export function SidebarControls({
  level,
  onLevelChange,
  systemFilter = '',
  onSystemFilterChange,
  availableSystems = [],
  programFilter,
  onProgramFilterChange,
  availablePrograms,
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
  return (
    <aside className="sidebar-rail">
      <section className="panel-card">
        <div className="panel-title" title="Progressive abstraction layers">
          <Layers size={14} /> Layers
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

        {onSystemFilterChange && (
          <>
            <label className="field-label" style={{ marginTop: 10 }}>
              Focus System
            </label>
            <select
              aria-label="Focus System"
              className="select-full"
              value={systemFilter}
              onChange={(e) => onSystemFilterChange(e.target.value)}
            >
              <option value="">All Systems</option>
              {availableSystems.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </>
        )}

        <label className="field-label" style={{ marginTop: 10 }}>
          Focus Program
        </label>
        <select
          aria-label="Focus Program"
          className="select-full"
          value={programFilter}
          onChange={(e) => onProgramFilterChange(e.target.value)}
        >
          <option value="">All Programs</option>
          {availablePrograms.map((p) => (
            <option key={p} value={p}>
              {p}
            </option>
          ))}
        </select>
      </section>

      <section className="panel-card">
        <div className="panel-title" title="Smart entity search">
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
            placeholder="Search program, variable, rule..."
            value={searchQuery}
            onChange={(e) => onSearchQueryChange(e.target.value)}
          />
          <button type="submit" className="btn-primary-sm">
            Find
          </button>
        </form>
        {searchStatus === 'empty' && (
          <div className="muted-text" style={{ marginTop: 6 }}>
            Enter a program, section, paragraph, file, or variable name.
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
        <div className="chip-group-label">Entity Types</div>
        <div className="entity-filter-grid">
          {Array.from(new Set([...BASE_NODE_TYPES, ...Object.keys(stats?.nodesByType ?? {})]))
            .filter((t) => t !== 'Enterprise' && (BASE_NODE_TYPES.includes(t) || (stats?.nodesByType[t] ?? 0) > 0))
            .map((t) => {
              const isOn = activeNodeTypes.has(t);
              const count = stats?.nodesByType[t];
              const dotColor = palette[t]?.bg ?? '#64748b';
              return (
                <button
                  key={t}
                  type="button"
                  className={`entity-filter-row ${isOn ? 'on' : 'off'}`}
                  onClick={() => onToggleNodeType(t)}
                  title={`${t}${count ? ` (${count})` : ''}`}
                >
                  <span className="entity-filter-dot" style={{ background: dotColor }} />
                  <span className="truncate">{t}</span>
                  {count ? (
                    <>
                      {' '}
                      <span className="entity-filter-count">({count})</span>
                    </>
                  ) : null}
                </button>
              );
            })}
        </div>

        <div className="chip-group-label" style={{ marginTop: 12 }}>
          Relationship Types
        </div>
        <div className="chip-grid">
          {Array.from(new Set([...BASE_REL_TYPES, ...Object.keys(stats?.edgesByType ?? {})]))
            .filter((r) => BASE_REL_TYPES.includes(r) || (stats?.edgesByType[r] ?? 0) > 0)
            .map((r) => (
              <button
                key={r}
                type="button"
                className={`rel-filter-chip ${activeRelTypes.has(r) ? 'on' : ''}`}
                onClick={() => onToggleRelType(r)}
              >
                {r}
              </button>
            ))}
        </div>
      </section>
    </aside>
  );
}
