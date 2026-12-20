# GraphTrace

**Interactive code & database knowledge graph explorer** built by **Nanditha P**. Turn legacy COBOL, SQL schemas, TypeScript/JavaScript, Python, and Rust repositories into a navigable Neo4j graph with visual impact analysis and grounded plain-English answers — no Cypher required.

[![Live App](https://img.shields.io/badge/Live-graphtrace--app.vercel.app-0ea5e9?style=flat-square)](https://graphtrace-app.vercel.app/)
[![CI](https://img.shields.io/github/actions/workflow/status/nandithaptechlogic-star/cognivex/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/nandithaptechlogic-star/cognivex/actions)
[![License: MIT](https://img.shields.io/badge/License-MIT-22c55e?style=flat-square)](LICENSE)

---

## Live Demo

- **Web App:** https://graphtrace-app.vercel.app/
- **API Health:** https://cognivex-explorer.onrender.com/api/health
- Click **Try Demo** on the landing page to explore an isolated, per-device 3-role sandbox (**Admin**, **Operator**, **Viewer**) — zero sign-up needed and never touches the live database.

---

## What It Does

- **Multi-Source Ingestion:** Parse GitHub repos, ZIP archives, local folders, custom files, or MariaDB schemas using ProLeap (`COBOL-85`, ANTLR4), `sqlglot` (SQL DDL), TypeScript/JS AST, Python AST, and `tree-sitter-rust`.
- **Interactive Graph Canvas:** React + TypeScript + Cytoscape.js with `COSE`, `fCoSE`, `Breadth-First (BFS)`, and `Dagre` layouts, minimap, progressive abstraction levels, project/module grouping, type filters, lazy expansion, source-line provenance, and JSON/CSV/PNG/SVG export.
- **Visual Impact Analysis:** Trace upstream dependents and downstream ripple effects (direct 1-hop vs. indirect multi-hop) with cycle termination.
- **Grounded AI Q&A:** Plain-English questions answered via Gemini (automatic `gemini-2.5-flash` fallback) or local Ollama, strictly grounded in read-only parameterized Cypher templates with anti-hallucination refusal when entities don't exist.
- **Multi-Tenant Access & Privacy:**
  - Role-based access across **Viewer** (read-only), **Operator** (opt-in linked editing & ingestion), **Company Admin** (project-scoped owner, share links, silent node edits, SHA-256 exportable audit log), and hidden **Platform Owner (`superadmin`)** (metadata/company counts only — `403` on all tenant files/graphs).
  - Strict `1 Admin → Many Operators` linking (`409 Conflict` if an operator attempts to link to a second admin).
  - Optional `AI_ALLOW_EXTERNAL=false` toggle to block outbound LLM calls for proprietary source code.

---

## Architecture

```mermaid
flowchart LR
    U[Browser / React + Cytoscape] -->|HTTPS + JWT| API[FastAPI Backend]
    U -.->|Try Demo| SB[Local 3-Role Sandbox]
    API --> N4J[(Neo4j AuraDB / Community)]
    API --> AUTH[(SQLite Auth & Collab Store)]
    API --> AI[Gemini / Ollama GraphRAG]
    API --> PARSE[ProLeap COBOL + SQL + AST Parsers]
    API --> BREVO[Brevo Transactional OTP Email]
```

---

## Security Highlights

- HS256 JWT auth with JTI revocation, `pbkdf2_sha256` (`240,000` iterations, random salt), CAPTCHA + hashed 6-digit OTP registration, and per-account login lockout (`5` failures / `5 min`).
- Dedicated least-privilege Neo4j `READ_ACCESS` driver for queries; parameterized Cypher and SQL queries throughout.
- Enforcing `Content-Security-Policy`, `Strict-Transport-Security`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Permissions-Policy`, and `X-Forwarded-For`-aware rate limiting with idle-bucket pruning.
- Upload caps (`500` files / `50 MiB` aggregate), extension allowlist, and path-traversal protection.
- Automated `pytest`, `vitest`, `pip-audit`, and `npm audit --omit=dev` checks in GitHub Actions (`.github/workflows/ci.yml`).

---

## Tech Stack

| Layer | Technologies |
|---|---|
| **Frontend** | React 18, TypeScript, Vite 6, Cytoscape.js, Lucide |
| **Backend** | Python, FastAPI, Pydantic v2, PyJWT, `httpx`, `neo4j` |
| **Parsers** | ProLeap COBOL Parser 2.4.0 (Java 21), `sqlglot`, `tree-sitter-rust` |
| **Data & Infra** | Neo4j AuraDB, SQLite, Docker, Render, Vercel, Brevo |
| **AI** | Gemini API (with fallback), Ollama (`qwen2.5-coder:7b` locally) |

---

## Local Quickstart

```powershell
# 1. Configure backend environment
Copy-Item backend\.env.example backend\.env

# 2. Install backend dependencies (use requirements-dev.txt for pytest)
cd backend
python -m pip install -r requirements-dev.txt

# 3. Install frontend dependencies
cd ..\frontend
npm.cmd install

# 4. Build parser & launch Neo4j + FastAPI + Vite
cd ..
.\start-local.ps1
```

Open `http://127.0.0.1:5173`. Run tests anytime with:

```powershell
# Backend
cd backend && python -m pytest tests/test_enterprise_collab_and_privacy.py -q

# Frontend
cd frontend && npm.cmd test -- --run && npm.cmd run build
```

---

## Project Layout

```text
cognivex/
├── .github/workflows/ci.yml   # Automated backend, frontend & audit CI
├── backend/                   # FastAPI API, Neo4j client, parsers, auth & collab stores
├── frontend/                  # React + Vite + Cytoscape UI & isolated Demo Sandbox
├── infra/                     # Dockerfile, render.yaml, docker-compose.yml
├── parser/                    # ProLeap COBOL-85 AST Java parser
├── samples/                   # Sample COBOL + SQL test fixtures
└── docs/                      # Architecture, build, demo & security guides
```

## Documentation

- [Build From Scratch Guide](docs/BUILD_FROM_SCRATCH.md)
- [Architecture Decisions](docs/ARCHITECTURE_DECISIONS.md)
- [Project Explanation](docs/PROJECT_EXPLANATION.md)
- [Demo Guide](docs/DEMO_GUIDE.md)
- [Security Audit](docs/SECURITY_AUDIT.md)
