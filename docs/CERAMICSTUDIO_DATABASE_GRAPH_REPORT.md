# CogniVex — Real-World MariaDB Schema Graph Report (`CeramicStudio-Database`)

**Source Engine:** Local MariaDB `12.2` (`127.0.0.1:3306`, database `ceramicstudio`)  
**Isolated Project Namespace:** `CERAMICSTUDIO-DATABASE`  
**Ingestion Workflow Tested:** `POST /api/ingest/mariadb` (read-only `information_schema` introspection)  

---

## 1. Data Privacy, Safety & Read-Only Integrity Verification

- **Strict Read-Only Transaction:** `ingest_mariadb_schema()` sets `SET SESSION TRANSACTION READ ONLY` and `START TRANSACTION READ ONLY`, querying strictly `information_schema.TABLES`, `COLUMNS`, `STATISTICS`, `TABLE_CONSTRAINTS`, `KEY_COLUMN_USAGE`, `REFERENTIAL_CONSTRAINTS`, `VIEWS`, `ROUTINES`, and `TRIGGERS`.
- **Zero Customer PII Copied:** Only schema metadata, column definitions, `AUTO_INCREMENT` values, and aggregate `information_schema.TABLES.TABLE_ROWS` estimates are read. No `SELECT` queries run against user tables.
- **Database Integrity Proof (`preSnapshot == postSnapshot`):**
  - Pre-ingestion & post-ingestion live verification confirmed exact equality (`mariadbIntact: true`): `10` base tables (`cart: 0, contact_messages: 0, customers: 1, orders: 10, order_audit: 0, order_items: 14, order_log: 19, products: 6, stock_log: 22, users: 0`), `2` views, `1` stored procedure, `4` triggers — completely unmodified.
- **Credential Protection & Error Guards Verified:**
  - Wrong password test returned `HTTP 400` with sentinel secret redacted (`pwRedacted: true`).
  - Missing database (`no_such_db_999`) returned `HTTP 400` (`Unknown database`).
  - Bad port (`3399` in `test_multi_source_isolation.py`) redacted password in `MariaDBIngestionError`.

---

## 2. Extracted Relational Schema & Graph Structure

- **Isolated Neo4j Stats (`GET /api/graph/stats?project=CERAMICSTUDIO-DATABASE`):**
  - **Total Nodes:** **`74`** (`Column: 56`, `Table: 10`, `Trigger: 4`, `View: 2`, `StoredProcedure: 1`, `System: 1`)
  - **Total Edges:** **`96`** (`HAS_COLUMN: 56`, `CONTAINS: 17`, `WRITES: 8`, `READS: 7`, `REFERENCES: 4`, `HAS_TRIGGER: 4`)
  - **Idempotency:** Repeat introspection (`1.62s` -> `0.95s`) yielded exact identical **`74` / `96`** counts.

### Exact Verified Entities & Relationships
- **Base Tables (`10`):** `CART`, `CONTACT_MESSAGES`, `CUSTOMERS`, `ORDERS`, `ORDER_AUDIT`, `ORDER_ITEMS`, `ORDER_LOG`, `PRODUCTS`, `STOCK_LOG`, `USERS` (`56` columns total with `dataType`, `nullable`, `isPrimaryKey`, `isUnique`, `isAutoIncrement`, `indexes: 16`, `approxRows`).
- **Declared Foreign Keys (`4` `REFERENCES` edges, `relationshipOrigin='declared_fk'` — zero name-guessed FKs):**
  1. `CART (CUSTOMER_ID)` `->` `CUSTOMERS (CUSTOMER_ID)`
  2. `CART (PRODUCT_ID)` `->` `PRODUCTS (PRODUCT_ID)`
  3. `ORDER_ITEMS (ORDER_ID)` `->` `ORDERS (ORDER_ID)`
  4. `ORDER_ITEMS (PRODUCT_ID)` `->` `PRODUCTS (PRODUCT_ID)`
  *(Note: `ORDERS` has a `customer_id` column, and no FK is fabricated because `information_schema.REFERENTIAL_CONSTRAINTS` declares only those 4 FKs.)*
- **Views (`2` `View` nodes + parsed `VIEW_DEFINITION` `READS` edges):**
  - `ORDER_SUMMARY` `READS` `ORDERS`
  - `ORDER_TOTALS` `READS` `PRODUCTS`, `ORDER_ITEMS`
- **Stored Procedure (`1` `StoredProcedure` node + parsed `ROUTINE_DEFINITION` `READS`/`WRITES` edges):**
  - `PLACE_ORDER`: `READS` (`CART`, `PRODUCTS`), `WRITES` (`CART`, `ORDER_ITEMS`, `PRODUCTS`, `ORDERS`)
- **Triggers (`4` `Trigger` nodes + `HAS_TRIGGER` + parsed `ACTION_STATEMENT` `READS`/`WRITES` edges):**
  - `AFTER_ORDER_INSERT` (`AFTER INSERT` on `ORDERS`) `->` `WRITES ORDER_LOG`
  - `CHECK_STOCK_BEFORE_ORDER` (`BEFORE INSERT` on `ORDER_ITEMS`) `->` `READS PRODUCTS`
  - `LOG_ORDER_TOTAL_UPDATE` (`AFTER UPDATE` on `ORDERS`) `->` `WRITES ORDER_AUDIT`
  - `REDUCE_STOCK_AFTER_ORDER` (`AFTER INSERT` on `ORDER_ITEMS`) `->` `READS PRODUCTS`, `WRITES PRODUCTS`, `WRITES STOCK_LOG`

---

## 3. UI Visualization & Limitations

- Live browser verification confirmed `2. System` (`18` nodes / `40` edges), `6. Variable` (`66` nodes / `56` edges showing `Column` nodes boundedly), `ORDERS` details & impact (`11 Direct`, `1 Indirect`, `Upstream 4`, `Downstream 8`), and the **`MariaDB Schema`** tab inside `Ingest Project`.
- **Unsupported / Out-of-Scope Note:** Live MariaDB schema introspection covers tables, columns, indexes, declared PK/UK/FKs, views, routines, and triggers; stored SQL inside external Node.js app files (`Projects\CeramicStudio\server.js`) was outside the live MariaDB schema input (`CERAMICSTUDIO-DATABASE`) unless explicitly ingested alongside it.
