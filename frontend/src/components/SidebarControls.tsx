import { Filter, Layers, Search } from 'lucide-react';
import type { AbstractionLevel, GraphNode, GraphStats } from '../types/graph';

interface SidebarControlsProps {
  level: AbstractionLevel;
  onLevelChange: (level: AbstractionLevel) => void;
  programFilter: string;
  onProgramFilterChange: (prog: string) => void;
  availablePrograms: string[];
  searchQuery: string;
  onSearchQueryChange: (q: string) => void;
  onRunSearch: () => void;
  searchResults: GraphNode[];
  onPickSearchResult: (node: GraphNode) => void;
  activeNodeTypes: Set<string>;
  onToggleNodeType: (type: string) => void;
  activeRelTypes: Set<string>;
  onToggleRelType: (type: string) => void;
  stats: GraphStats | null;
}

const LEVELS: Array<{ id: AbstractionLevel; label: string; hint: string }> = [
  { id: 'enterprise', label: '1. Enterprise', hint: 'Top-level domains & systems' },
  { id: 'system', label: '2. System', hint: 'Applications, programs & shared files' },
  { id: 'program', label: '3. Program', hint: 'Calls, data stores & business rules' },
  { id: 'section', label: '4. Section', hint: 'COBOL PROCEDURE DIVISION sections' },
  { id: 'paragraph', label: '5. Paragraph', hint: 'Execution paragraphs, performs & I/O' },
  { id: 'variable', label: '6. Variable', hint: 'Copybook & working-storage data items' },
];

const NODE_TYPE_LIST = ['System', 'Program', 'Section', 'Paragraph', 'File', 'BusinessRule', 'Variable'];
const REL_TYPE_LIST = ['CALLS', 'PERFORMS', 'READS', 'WRITES', 'APPLIES', 'USES', 'DEFINES', 'CHILD_OF'];

export function SidebarControls({
  level,
  onLevelChange,
  programFilter,
  onProgramFilterChange,
  availablePrograms,
  searchQuery,
  onSearchQueryChange,
  onRunSearch,
  searchResults,
  onPickSearchResult,
  activeNodeTypes,
  onToggleNodeType,
  activeRelTypes,
  onToggleRelType,
  stats,
}: SidebarControlsProps) {
  return (
    <aside className="sidebar-rail">
      <section className="panel-card">
        <div className="panel-title">
          <Layers size={15} /> Progressive Abstraction
        </div>
        <div className="level-list">
          {LEVELS.map((l) => (
            <button
              key={l.id}
              type="button"
              className={`level-btn ${level === l.id ? 'active' : ''}`}
              onClick={() => onLevelChange(l.id)}
            >
              <span className="level-name">{l.label}</span>
              <span className="level-hint">{l.hint}</span>
            </button>
          ))}
        </div>

        <label className="field-label" style={{ marginTop: 10 }}>
          Focus Program
        </label>
        <select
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
        <div className="panel-title">
          <Search size={15} /> Smart Entity Search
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
        <div className="panel-title">
          <Filter size={15} /> Filters {stats ? `(${stats.totalNodes} nodes)` : ''}
        </div>
        <div className="chip-group-label">Entity Types</div>
        <div className="chip-grid">
          {NODE_TYPE_LIST.map((t) => (
            <button
              key={t}
              type="button"
              className={`filter-chip ${activeNodeTypes.has(t) ? 'on' : ''}`}
              onClick={() => onToggleNodeType(t)}
            >
              {t}
              {stats?.nodesByType[t] ? ` (${stats.nodesByType[t]})` : ''}
            </button>
          ))}
        </div>

        <div className="chip-group-label" style={{ marginTop: 10 }}>
          Relationship Types
        </div>
        <div className="chip-grid">
          {REL_TYPE_LIST.map((r) => (
            <button
              key={r}
              type="button"
              className={`filter-chip ${activeRelTypes.has(r) ? 'on' : ''}`}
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
