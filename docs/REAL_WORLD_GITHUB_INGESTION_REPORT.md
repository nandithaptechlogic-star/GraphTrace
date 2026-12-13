# CogniVex — Real-World GitHub Ingestion Report (`CodeGraph-GitHub`)

**Repository:** `https://github.com/codegraph-ai/CodeGraph`  
**Isolated Project Namespace:** `CODEGRAPH-GITHUB`  
**Ingestion Workflow Tested:** `POST /api/ingest/github` (shallow read-only `git clone --depth 1`)  

---

## 1. Repository Discovery & Language Coverage (Honest Assessment)

CogniVex does **NOT** claim support for CodeGraph's full polyglot suite (38+ languages referenced in CodeGraph's crates). During ingestion of `codegraph-ai/CodeGraph`, `discover_and_ingest_project()` discovered **`917`** files inside the shallow clone:

| Category | Exact File / Entity Count | CogniVex Status | Notes |
|---|---:|---|---|
| **Processed Code & Manifest Files** | **`549`** | **548 PASS, 1 FAIL** | Parsed via Python stdlib `ast` (`.py`), Rust structural parser (`.rs`), JS/TS structural scanner (`.js`/`.jsx`/`.ts`/`.tsx`/`.html`), and `Cargo.toml`/`package.json` manifest readers (`tomllib`/`json`). |
| **Intentional Malformed Fixture Caught** | **`1`** | **FAIL (Expected Diagnostic)** | `crates/codegraph-python/tests/fixtures/malformed.py` failed cleanly with `Python SyntaxError at line 4: '(' was never closed` without aborting the remaining 548 files. |
| **Skipped Unsupported Files** | **`368`** | **NOT SUPPORTED** | Explicitly counted per extension and skipped without fabrication: `.yml` (`170`), `.kt` (`41`), `.md` (`26`), `.c` (`19`), `.h` (`19`), `.sh` (`10`), `[no-ext]` (`7`), `.php` (`6`), `.cpp` (`5`), `.json` (`5`), `.toml` (`3`), `.cs` (`3`), `.groovy` (`3`), `.pl` (`3`), `.ex` (`3`), `.jl` (`3`), `.hs` (`3`), `.properties` (`3`), `.java` (`2`), `.rb` (`2`), `.yaml` (`2`), `.tf` (`2`), `.ml` (`2`), `.swift` (`2`), `.kts` (`2`), and 1 each of `.lock`, `.clj`, `.hpp`, `.css`, `.dart`, `.elm`, `.erl`, `.go`, `.lua`, `.m`, `.r`, `.scala`, `.sol`, `.zig`, `.jar`, `.bat`, `.xml`, `.ps1`, `.csproj`, `.vsixmanifest`, `.png`, `.svg`. |

---

## 2. Neo4j Graph Statistics & Verified Structural Evidence

- **Namespace Isolation Check (`GET /api/graph/stats?project=CODEGRAPH-GITHUB`):**
  - **Total Nodes:** **`6,190`** (`Function: 4,981`, `Class: 642`, `Module: 548`, `Variable: 18`, `System: 1`)
  - **Total Edges:** **`6,717`** (`DEFINES: 5,731`, `CONTAINS: 548`, `IMPORTS: 402`, `TESTS: 19`, `CALLS: 17`)
  - **Idempotency:** Repeat ingestion (`44.8s` -> `45.5s`) preserved exact counts (`6,190` nodes / `6,717` edges).
- **Verified Cross-Module & AST Examples (Direct Neo4j Queries):**
  - **Cargo Workspace & Crate Links (`Cargo.toml`):** `Cargo.toml` `IMPORTS` workspace member crates including `crates/codegraph-php/Cargo.toml`, `crates/codegraph-fortran/Cargo.toml`, `crates/codegraph-parser-api/Cargo.toml`, `crates/codegraph-yaml/Cargo.toml`, `crates/codegraph-zig/Cargo.toml`, `crates/codegraph-elm/Cargo.toml`, `crates/codegraph-lua/Cargo.toml`, `crates/codegraph-server/Cargo.toml` (line `1`).
  - **Python AST Calls:** Verified intra-module/class calls in `crates/codegraph-python/tests/fixtures/calls.py` (`main -> greet` line `6`, `Calculator.multiply -> Calculator.add` line `15`) and `comprehensive.py` (`Dog.fetch -> Animal.move` line `27`, `Cat.scratch -> Animal.move` line `36`, `main -> create_animal` line `49`, `main -> Cat.make_sound` line `53`).
  - **Rust Struct Provenance Verified in Browser:** Search for `"parser"` surfaced `Class BashParser` (`crates/codegraph-bash/src/parser_impl.rs`, line `19`, parser `cognivex-rust-structural:1.0`, `19 | pub struct BashParser {`, incoming `DEFINES` from `crates.codegraph-bash.src.parser_impl`).

---

## 3. Navigation, Scalability & Limitations

- **Frontend Progressive Navigation (`CODEGRAPH-GITHUB` selected in `Focus System`):**
  - `2. System` rendered **`81 nodes • 147 edges`** (`<= 120` limit, `overviewSystemBytes = 75,109 B`, `truncated = true`) instead of loading all `6,190` nodes into Chromium.
  - `3. Program` rendered **`98 nodes • 92 edges`**, `5. Paragraph` rendered **`140 nodes • 0 edges`**.
  - Search (`148.5 ms`), Expand (`23.3 ms`), Collapse (`82 -> 81` nodes), and Impact Analysis (`61.1 ms` on `mod:CODEGRAPH-GITHUB:mcp-package/package.json`) operated smoothly with `0` console/page errors.
- **Extracted vs. Unsupported Limitations:**
  - **Extracted Facts:** Python AST modules/classes/functions/calls/imports; Rust modules/structs/enums/traits/functions/`use`/`mod` imports; TypeScript/JS structural declarations and imports; `Cargo.toml`/`package.json` workspace & local path links.
  - **Unsupported Information:** Kotlin, C/C++, PHP, C#, Ruby, Go, Java, Lua, Zig, Elm, Scala, Swift, YAML, shell scripts (`368` files skipped); Rust trait dynamic dispatch / macro-generated call graphs (`CALLS` edges in Rust/TS are not inferred across unparsed external crates).
