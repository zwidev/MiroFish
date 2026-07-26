# Claude Security results

A whole-repository scan of `/home/user/MiroFish` (revision `4a76aa2`, branch `claude/security-plugin-setup-dyppje`) ran on 2026-07-26 at `medium` effort. **8 findings survived verification: 1 HIGH, 7 MEDIUM.** The dominant theme is that the Flask backend has **no authentication or authorization on any route** (F2, F3, F8) and derives filesystem/SQLite paths from unvalidated request input (F1, F4, F6, F7), so an unauthenticated caller can delete data, read across the sandbox, and drive costly LLM work — which matters most in the shared `mirofish-pool` multi-tenant deployment. 29 candidates were panel-reviewed; 21 were rejected.

## Coverage

The inventory partitioned the tree into eight components, all scanned: **backend-api** (Flask blueprints), **backend-services** (graph builder, simulation runner, agents), **backend-config-utils**, **backend-scripts**, **frontend-app** (Vue 3), **frontend-build-config**, **deployment-config** (docker-compose, Dockerfile), and **ci-workflows**. Deliberately not scanned: docs/license, static/frontend image assets, backend lockfiles, and `.git` — each non-executable or third-party. The completeness check ran and passed: all four top-level directories (`.github`, `backend`, `frontend`, `static`) are accounted for, so this is a "covered" result. Memory-safety research was pruned for the three Python components (no manual memory management).

All 30 researchers returned; nothing was truncated by a cap (`unverifiedByCap = 0`, `unreviewed_candidate_sites = 0`). The scan reads code only — nothing was executed, no exploit fired, and the "unauthenticated / internet-reachable" characterizations are read from `run.py` (binds `0.0.0.0:5001`), `docker-compose.yml` (publishes 3000/5001), `vite.config.js`, and `app/__init__.py` (CORS `origins:'*'`, no auth), not observed live. As a fork of upstream 666ghj/MiroFish, most of this surface is inherited from upstream rather than introduced by this fork.

## Findings

F2, F3, and F8 are one root cause — no authentication layer anywhere, so every `/api/*` route is open — reported at three sinks (the project/report routes, the simulation service, and the network-exposed dev-server proxy). F1, F4, F6, and F7 are the same "unvalidated id/param → filesystem path" pattern at four sinks; validating ids against `^(proj|sim)_[0-9a-f]{12}$` and confining resolved paths under the intended root closes all four.

### F1 — Unauthenticated, unvalidated project_id reaches shutil.rmtree — path traversal / arbitrary directory deletion (HIGH, confidence medium)

**Impact.** An unauthenticated request can recursively delete a directory outside the intended projects folder. With `project_id='..'` (percent-encoded as `%2e%2e`, which the Flask string converter permits since it contains no `/`), `_get_project_dir` resolves to `backend/uploads`, and `rmtree` destroys every project, simulation, report, and uploaded document — total data-loss DoS for the instance (all tenants in the `mirofish-pool` deployment).

**Where.** `backend/app/models/project.py:237` in `ProjectManager.delete_project`.

**What.** `project_id` from the `DELETE /api/graph/project/<project_id>` route (api/graph.py:70) flows unvalidated through `_get_project_dir`'s `os.path.join` (project.py:115) into `shutil.rmtree`; it is never checked against the minted `proj_<hex>` format, so `..` escapes `PROJECTS_DIR`.

**Exploit scenario.** The attacker sends `DELETE /api/graph/project/%2e%2e`. Flask routes it to `delete_project` with `project_id='..'`; `_get_project_dir` returns `os.path.join('.../backend/uploads/projects','..')` = `.../backend/uploads`; `os.path.exists` is true; `shutil.rmtree` wipes the entire uploads tree.

**Preconditions.**
- No authentication is enforced on any `/api` route and CORS is `origins:'*'`.
- Attacker can send a raw or percent-encoded `..` segment that Werkzeug's default string converter routes without normalizing (a deeper `../..` is blocked because the string converter rejects `/`).

**Fix.** Validate `project_id` against a strict allowlist (`re.fullmatch(r'proj_[0-9a-f]{12}', project_id)`) before any path construction, and after building the path assert `os.path.commonpath([realpath, PROJECTS_DIR]) == realpath(PROJECTS_DIR)`. Add authentication/authorization on the route. (CWE-22)

**Verification.** 3/3 lens verifiers confirmed.

### F2 — No authentication or ownership checks on any API endpoint (MEDIUM, confidence high)

**Impact.** Any unauthenticated network client that reaches the API can enumerate all projects, simulations, and reports (including uploaded document text and LLM-generated content), download any report, delete any project/report, and start/stop/interview any simulation (driving attacker-controlled prompts to the OASIS LLM agents at the operator's expense). In the shared `mirofish-pool` deployment this crosses tenant boundaries.

**Where.** `backend/app/api/graph.py:60` in `list_projects` (representative of every blueprint route).

**What.** Every blueprint route is registered without any auth (no `login_required`/`session`/`current_user`/`Authorization` anywhere) and resources carry no owner; `list_projects` returns every project's full data to any caller, and per-resource getters/deleters key only on a bare identifier.

**Exploit scenario.** The attacker calls `GET /api/graph/project/list` to enumerate all `proj_` ids and their data, then `GET /api/report/<id>/download` to exfiltrate another user's report, `DELETE /api/graph/project/<id>` to destroy it, and `POST /api/simulation/interview` to run costly LLM calls — all without any credential.

**Preconditions.**
- The backend is reachable by the attacker (`run.py` binds `0.0.0.0:5001`; docker-compose exposes 5001) and is not fronted by an external auth gateway.

**Fix.** Introduce authentication and per-resource authorization (bind each project/simulation/report to an owner and verify the caller on every route), or restrict binding to loopback and require the ZenCore gateway to enforce access control; do not rely on identifier guessability.

**Verification.** 3/3 lens verifiers confirmed.

### F3 — No authentication or ownership check on any simulation operation (MEDIUM, confidence high)

**Impact.** An unauthenticated client that can reach the backend can enumerate every simulation via `GET /api/simulation/list`, then stop (kill) any running simulation, wipe its data (`cleanup_simulation_logs`), start new subprocesses (LLM cost / resource abuse), and read all posts, comments, and interview transcripts of every project. In the multi-tenant `mirofish-pool` deployment this is cross-tenant data access and destruction.

**Where.** `backend/app/services/simulation_runner.py:761` in `SimulationRunner._terminate_process`.

**What.** The request-body/URL `simulation_id` accepted by every simulation route is the untrusted source; the sink is process termination (`os.killpg`) — and every read/control/destroy operation in this service is reachable with only an attacker-chosen id, because `create_app` registers no auth and no route binds a simulation to an owner.

**Exploit scenario.** The attacker calls `POST /api/simulation/stop {"simulation_id":"sim_..."}` (ids from the unauthenticated `GET /api/simulation/list`) to terminate a victim's running simulation, or `POST /api/simulation/interview/history` to exfiltrate its agent interview transcripts. No credentials or CSRF token required.

**Preconditions.**
- Network reachability to the backend (docker-compose exposes :5001; CORS is `origins=*`).
- No API gateway performing auth in front of the backend.

**Fix.** Introduce authentication and per-resource authorization: bind each simulation/project to an owner (or tenant) and verify the caller owns the referenced `simulation_id` in every route/service before reads, control actions, or deletions. Restrict CORS to trusted origins. (CWE-862)

**Verification.** 3/3 lens verifiers confirmed.

### F4 — Unvalidated project_id builds filesystem path (path traversal / absolute-path injection) (MEDIUM, confidence high)

**Impact.** An unauthenticated caller can make the server open and JSON-parse files outside the `uploads/projects` tree (any directory, via `..` or an absolute path). Read is constrained to the fixed trailing filenames `project.json` / `extracted_text.txt`, so it is a directory-traversal read primitive rather than fully arbitrary file read, but it breaks the intended containment.

**Where.** `backend/app/models/project.py:115` in `_get_project_dir`.

**What.** `project_id` arrives unvalidated from JSON request bodies (graph.py:298 `build_graph`, simulation.py:196 `create_simulation`) and is joined directly into a filesystem path with no format check and no confinement to `PROJECTS_DIR`; the path feeds `open()`/`json.load()` in `get_project` and `get_extracted_text`.

**Exploit scenario.** The attacker sends `POST /api/graph/build` with `{"project_id": "../../../../../../var/lib/othertenant"}`. `get_project` builds `/var/lib/othertenant/project.json` and, if it exists, opens and parses it; `build_graph` also reads `../extracted_text.txt` from the traversed directory. An absolute `project_id` (`/srv/secret`) likewise reads `/srv/secret/project.json`.

**Preconditions.**
- Attacker can reach `POST /api/graph/build` or `POST /api/simulation/create` (routes unauthenticated; only a logging `before_request` and CORS `origins '*'`).
- `os.path.join` treats an absolute `project_id` as a full path override, and `..` segments escape `PROJECTS_DIR`.

**Fix.** Validate `project_id` against `^proj_[0-9a-f]{12}$` before use, or resolve the final path and assert it is within `PROJECTS_DIR` (realpath prefix check) in `_get_project_dir`. Reject any `project_id` containing path separators, `..`, or that is absolute.

**Verification.** 2/3 lens verifiers confirmed.

### F5 — Stored XSS: report section content rendered via v-html with no HTML escaping (MEDIUM, confidence high)

**Impact.** Arbitrary JS execution in the app origin when a generated report section is displayed.

**Where.** `frontend/src/components/Step5Interaction.vue:51` (the `generated-content` `v-html` binding / `renderMarkdown`).

**What.** `generatedSections[idx+1]` is report-section text from backend agent logs (`loadAgentLogs`, `log.details.content`) — LLM output seeded from uploaded documents — passed to `renderMarkdown()` (no escaping) and bound with `v-html`.

**Exploit scenario.** A seed document steers the Report Agent to emit a section body containing an `<iframe srcdoc>` / `onerror` payload; opening the report executes it.

**Preconditions.**
- Attacker gets HTML into a report section via LLM output (prompt injection through uploaded seed content) or a malicious backend response.
- User views the report section.

**Fix.** Escape or sanitize section HTML before the `v-html` binding (e.g. DOMPurify), or render as text.

**Verification.** 2/3 lens verifiers confirmed.

### F6 — Path traversal via unvalidated 'platform' query param opens attacker-chosen SQLite file (MEDIUM, confidence medium)

**Impact.** An unauthenticated attacker can direct the SQLite read outside `uploads/simulations/<simulation_id>/` to any `*_simulation.db` database on the host, disclosing rows from other simulations' databases.

**Where.** `backend/app/api/simulation.py:2019` in `get_simulation_posts`.

**What.** The untrusted `platform` query value (`request.args`, line 1995) is interpolated into a filename and joined into a path (2004-2005) with no validation, then opened with `sqlite3.connect` (2019); unlike `start_simulation`/`interview` which allowlist `platform` to twitter/reddit/parallel, this route never checks it, so `../` escapes the simulation directory.

**Exploit scenario.** The attacker requests `/api/simulation/<valid_sim_id>/posts?platform=..%2f..%2f<other_sim_id>%2freddit`. `os.path.join` builds a path escaping the current directory; `os.path.exists` passes; `sqlite3.connect` opens the other database and `SELECT * FROM post` returns its rows.

**Preconditions.**
- No authentication layer in front of the blueprint (default deployment).
- Target path exists and is a valid SQLite DB with a `post` table (the appended `_simulation.db` suffix constrains reachable filenames).

**Fix.** Validate `platform` against an explicit allowlist (`{'twitter','reddit'}`) before building any path, exactly as `start_simulation` (line 1517) and `interview` (2216) do; reject anything else with a 400. Additionally resolve with `os.path.realpath` and confirm it stays within the simulation directory.

**Verification.** 2/3 lens verifiers confirmed.

### F7 — Unvalidated simulation_id builds sqlite path, enabling directory traversal to arbitrary *_simulation.db (MEDIUM, confidence medium)

**Impact.** By supplying `simulation_id` values containing `../` an attacker escapes the `uploads/simulations` sandbox and reads the interview/trace contents of any file named `twitter_simulation.db` or `reddit_simulation.db` elsewhere on the host (info disclosure of other simulations'/tenants' agent conversations).

**Where.** `backend/app/services/simulation_runner.py:1670` in `SimulationRunner._get_interview_history_from_db`.

**What.** `simulation_id` from the `POST /api/simulation/interview/history` body is concatenated via `os.path.join` into `RUN_STATE_DIR` with no `../`/allowlist check and opened as a SQLite database, whose `trace` table is dumped to the response.

**Exploit scenario.** `POST /api/simulation/interview/history {"simulation_id":"../../<other-dir>"}` causes `sqlite3.connect` on a database outside the caller's simulation directory and returns its trace rows.

**Preconditions.**
- Network reachability to the backend.
- Target file path ends in `twitter_simulation.db` or `reddit_simulation.db` (fixed suffix constrains the read).

**Fix.** Validate `simulation_id` against `^sim_[a-f0-9]{12}$` at the API boundary and/or resolve the final path and assert it is within `RUN_STATE_DIR` (`os.path.commonpath`) before opening. (CWE-22)

**Verification.** 2/3 lens verifiers confirmed.

### F8 — Dev server bound to all interfaces exposes an unauthenticated backend API proxy to the network (MEDIUM, confidence medium)

**Impact.** An unauthenticated attacker with network reachability can drive backend state-changing operations through the proxied `/api/*` routes (e.g. `POST /api/report/generate`, simulation start), consuming LLM API credits and spawning simulation subprocesses, and read other users' project/report data — no login or token anywhere in the request path.

**Where.** `frontend/package.json:7` (`scripts.dev` = `vite --host`).

**What.** The untrusted source is any network peer that can reach the host; the sink is the `vite --host` binding (`0.0.0.0`), which fronts the `/api` proxy in `vite.config.js:11-15` that forwards unchecked to a backend with no authentication (`app/__init__.py:43` CORS `origins:'*'`, no auth on any blueprint).

**Exploit scenario.** The MiroFish container is started via docker-compose on a host reachable from a LAN or the internet. `vite --host` binds the frontend to `0.0.0.0:3000` and the `/api` proxy relays to the backend at `localhost:5001`. An attacker on the same network browses to `http://<host>:3000` and issues `POST /api/report/generate` and `POST /api/simulation/...`; the proxy forwards them and the backend, performing no authentication, executes them.

**Preconditions.**
- Attacker can reach the host on port 3000 (or the app runs outside a trusted, isolated network).
- Backend has no authentication layer (`app/__init__.py`; `run.py:40` binds `0.0.0.0`).
- Deployment uses the shipped Docker image, whose CMD is `npm run dev` (Dockerfile:29) with ports 3000/5001 published.

**Fix.** Do not ship the Vite dev server (`vite --host`) as the production runtime; serve built static assets behind a hardened server. If a dev server is exposed, bind it to loopback and add authentication/authorization on the backend `/api/*` routes rather than relying on network isolation; restrict CORS to trusted origins. (CWE-306)

**Verification.** 3/3 lens verifiers confirmed.

## What was verified

The scan ran the full medium-effort pipeline: an inventory partition (checked complete), a threat model per component, one researcher per component × category cell (30 dispatched, all returned), and one breadth sweep, producing 32 raw candidates deduplicated to 29. Candidates were challenged by three-voter adversarial panels (72 votes; a 2-of-3 majority keeps a finding). Eight were kept and 21 rejected. Four survivors were unanimous (3/3): F1, F2, F3, F8; F4, F5, F6, F7 passed 2/3, so their confidence is clamped below `high` where the panel wasn't unanimous. The renderer stamps `verification.status` from this vote record. Nothing in the scan executed the repository's code — every finding is derived from reading source and deployment config; no exploit was fired. This is a fork of upstream 666ghj/MiroFish, so most of this surface is inherited; per the fork's own conventions, fixes here should stay minimal and reconcilable with upstream (or be enforced at the `mirofish-pool` gateway layer that fronts it in the ZenCore deployment).
