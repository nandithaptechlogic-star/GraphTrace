# CogniVex — Real-World Multi-Source Performance & Scale Measurements

**Environment:** Windows 11, Neo4j `5.26.0`, FastAPI + Uvicorn, Vite/React + Cytoscape.js (`verify_real_world_3_sources.py` + `task-2147` + Chromium browser session `fed2c8cd-e0fa-4d2b-ace2-fb3bbc4fd458`)  
**Important Disclosure:** All figures below come from **real extracted repositories and MariaDB schema**—zero synthetic performance fixtures were mixed into these measurements.

---

## 1. Per-Dataset Ingestion & Graph Construction Metrics

| Metric | `CodeGraph-GitHub` | `Aegis-Node` (`Desktop Staging ZIP`) | `CeramicStudio-Database` (`MariaDB`) |
|---|---:|---:|---:|
| **Files / Objects Discovered** | `917` files | `62` files (raw Desktop `.venv`/binaries excluded from staging ZIP) | `10` tables, `56` cols, `2` views, `1` proc, `4` triggers, `16` idx |
| **Supported Files Parsed** | `549` (`548 ok`, `1 error`: `malformed.py`) | `34` (`34 ok`, `0 error`) | `1` live schema introspection (`status: ok`) |
| **Unsupported Files Skipped** | `368` (`.yml`, `.kt`, `.c`, `.h`, `.php`, `.sh`, etc.) | `28` (`.bat`, `.sh`, `.md`, `.service`, `.yml`, `Dockerfile`, `.conf`) | `N/A` (live DB schema only) |
| **Entities Created in Neo4j** | `6,190` | `458` | `74` |
| **Relationships Created in Neo4j** | `6,717` | `656` | `96` |
| **First Ingestion Duration** | `44,817.0 ms` (`~44.8 s`, includes remote git clone) | `2,085.9 ms` (`~2.09 s`) | `1,617.8 ms` (`~1.62 s`) |
| **Repeat Ingestion Duration (Idempotent)** | `45,537.1 ms` | `1,884.3 ms` | `948.9 ms` |

---

## 2. Query, Search, Expansion & Impact Latencies (Live Measurements)

| Operation | `CodeGraph-GitHub` (`6,190` nodes) | `Aegis-Node` (`458` nodes) | `CeramicStudio-Database` (`74` nodes) |
|---|---:|---:|---:|
| **System Overview Latency (`limit=120`)** | `587.0 ms` (`68` nodes, `75,109 B`, `trunc=true`) | `44.4 ms` (`42` nodes, `43,159 B`) | `95.5 ms` (`18` nodes, `25,006 B`) |
| **Program / Variable Overview Latency** | `295.8 ms` (`program`, `78` nodes) | `48.6 ms` (`program`, `120` nodes) | `136.6 ms` (`variable`, `66` `Column` nodes) |
| **Search Response Time (`limit=25`)** | `148.5 ms` (`q=parse`, `25` hits) | `30.2 ms` (`q=ingest`, `3` hits) | `30.7 ms` (`q=order`, `25` hits) |
| **Expand Neighborhood (`limit=50`)** | `23.3 ms` (`3` nodes on `mcp-package/package.json`) | `44.0 ms` (`50` nodes on `main.py`) | `17.2 ms` (`8` nodes on `ORDER_LOG`) |
| **Impact Traversal (`direction=both`, `depth=4`)** | `61.1 ms` (`1` direct, `0` indirect) | `202.0 ms` (`61` direct, `113` indirect on `main.py`) | `90.4 ms` (`6` direct, `0` indirect on `ORDER_LOG`) |

---

## 3. Browser Rendering & Memory Observations

- **Frontend Responsiveness:** With **`6,939` nodes** live in Neo4j, initial browser load (`118` nodes / `168` edges) and project-scoped navigation (`CODEGRAPH-GITHUB` `81`–`140` nodes, `AEGIS-NODE` `42` nodes, `CERAMICSTUDIO-DATABASE` `18`–`66` nodes) rendered smoothly with `0` console/page errors and responsive zoom (`2%–1600%`) and pan.
- **Process Working Set Memory (`Get-Process java, python` during live `6,939`-node state):**
  - Neo4j JVM (`java` PID `18980`): **`197.6 MB`**
  - FastAPI Uvicorn (`python` PID `27188`): **`70.0 MB`**
