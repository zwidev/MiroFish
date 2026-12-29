# CLAUDE.md — MiroFish

**`zwidev/mirofish`** — a fork of the open-source **[666ghj/MiroFish](https://github.com/666ghj/MiroFish)**
swarm-intelligence prediction engine. MiroFish extracts seed information (news, drafts, signals)
and builds a high-fidelity parallel digital world where thousands of agents with independent
personas, long-term memory, and behavioral logic interact and socially evolve — producing a
prediction report plus an interactive simulated world.

> This fork is integrated into the ZenCore platform: it is the upstream reference for the
> `mirofish-pool` stack and `deployment/mirofish-patches/` in `zwidev/zencore` /
> `zwidev/zencore-tenant-templates`. **Before changing MiroFish integration in those repos,
> reconcile against this upstream README.** Default branch: `main`. License: **AGPL-3.0**.

## Architecture

- **Frontend** (`frontend/`): **Vue 3 + Vite + Vue Router + D3** (`vite --host`). Dev port **3000**.
- **Backend** (`backend/`): **Flask** (`flask` + `flask-cors`) Python app, managed with **uv**.
  Dev port **5001**. Entry: `backend/run.py` → `app.create_app()`; config in `backend/app/config.py`
  (validated on boot). Requires **Python >=3.11**.
- **Simulation engine**: **OASIS** (`camel-oasis` / `camel-ai`) for social-interaction simulation.
- **Memory graph**: **Zep Cloud** (`zep-cloud`).
- **LLM**: any OpenAI-SDK-compatible API (`openai`); optional separate "boost" LLM for speed.

### Backend modules (`backend/app/`)

```
api/         graph.py, report.py, simulation.py        (Flask blueprints / routes)
models/      project.py, task.py
services/    graph_builder, oasis_profile_generator, ontology_generator, report_agent,
             simulation_config_generator, simulation_ipc, simulation_manager,
             simulation_runner, text_processor, zep_entity_reader, zep_graph_memory_updater
utils/       shared helpers
config.py    env-driven config + validation
```

## Build & run

```bash
npm run setup:all     # npm install (root + frontend) and `uv sync` in backend
npm run dev           # concurrently runs backend (uv run python run.py) + frontend (vite)
npm run backend       # backend only  → :5001
npm run frontend      # frontend only → :3000
npm run build         # vite build (frontend)
```

Docker: `docker-compose.yml` runs `ghcr.io/666ghj/mirofish:latest`, reads `.env`, exposes
`3000` (frontend) and `5001` (backend), mounts `./backend/uploads`.

## Configuration (`.env` in repo root)

Copy `.env.example`. Key vars: `LLM_API_KEY` / `LLM_BASE_URL` / `LLM_MODEL_NAME` (OpenAI-compatible;
upstream suggests Alibaba Bailian `qwen-plus`), `ZEP_API_KEY` (memory graph), and optional
`LLM_BOOST_*` (omit the boost vars entirely if unused — do not leave them blank).
`MIROFISH_API_TOKEN` is required for destructive API actions (fail closed if unset). Set
`VITE_MIROFISH_API_TOKEN` to the same value so the frontend can send `Authorization: Bearer …`.

## Conventions

- This is a **fork**: keep changes minimal and reconcilable with the 666ghj upstream so ZenCore's
  `mirofish-patches` continue to apply. Prefer patches over divergent rewrites.
- Much of the codebase and docs are in **Chinese** (`README.md` 中文, `README-EN.md` English) —
  match the surrounding language when editing comments/strings.
- Never commit secrets — keep keys in `.env` (gitignored).
- Develop on your assigned branch; create it from `main` if missing.
