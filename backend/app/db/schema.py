"""Neo4j schema constraints and indexes for the CogniVex knowledge graph."""

from app.db.neo4j_client import Neo4jManager

SCHEMA_STATEMENTS = [
    "CREATE CONSTRAINT enterprise_id_unique IF NOT EXISTS FOR (n:Enterprise) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT system_id_unique IF NOT EXISTS FOR (n:System) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT program_id_unique IF NOT EXISTS FOR (n:Program) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT section_id_unique IF NOT EXISTS FOR (n:Section) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT paragraph_id_unique IF NOT EXISTS FOR (n:Paragraph) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT variable_id_unique IF NOT EXISTS FOR (n:Variable) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT file_id_unique IF NOT EXISTS FOR (n:File) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT rule_id_unique IF NOT EXISTS FOR (n:BusinessRule) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT copybook_id_unique IF NOT EXISTS FOR (n:Copybook) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT table_id_unique IF NOT EXISTS FOR (n:Table) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT column_id_unique IF NOT EXISTS FOR (n:Column) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT view_id_unique IF NOT EXISTS FOR (n:View) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT proc_id_unique IF NOT EXISTS FOR (n:StoredProcedure) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT dyn_call_id_unique IF NOT EXISTS FOR (n:DynamicCallTarget) REQUIRE n.id IS UNIQUE",
    "CREATE INDEX program_name_idx IF NOT EXISTS FOR (n:Program) ON (n.name)",
    "CREATE INDEX section_name_idx IF NOT EXISTS FOR (n:Section) ON (n.name)",
    "CREATE INDEX paragraph_name_idx IF NOT EXISTS FOR (n:Paragraph) ON (n.name)",
    "CREATE INDEX variable_name_idx IF NOT EXISTS FOR (n:Variable) ON (n.name)",
    "CREATE INDEX file_name_idx IF NOT EXISTS FOR (n:File) ON (n.name)",
    "CREATE INDEX rule_name_idx IF NOT EXISTS FOR (n:BusinessRule) ON (n.name)",
    "CREATE INDEX table_name_idx IF NOT EXISTS FOR (n:Table) ON (n.name)",
    "CREATE INDEX copybook_name_idx IF NOT EXISTS FOR (n:Copybook) ON (n.name)",
]


def ensure_schema(db: Neo4jManager) -> int:
    """Create idempotent constraints and indexes using the write session."""
    applied = 0
    with db.write_session() as session:
        for stmt in SCHEMA_STATEMENTS:
            session.run(stmt)
            applied += 1
    return applied
