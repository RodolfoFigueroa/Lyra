---
title: Configure Lyra, resources, and storage
description: Configure lyra.toml, worker parallelism, plugin resources, Valkey, reverse-proxy trust, and shared SQLite result storage.
contentType: How-to
sidebar: { label: "Configure Lyra, resources, and storage" }
---

Configure a Lyra deployment through one shared `lyra.toml`, pass API keys through environment variables, bind plugin resource credentials, connect Valkey, and manage single-host SQLite result storage. Each API process loads one startup snapshot shared by its HTTP endpoints and [Model Context Protocol (MCP) tools](../../use/mcp/).

Use the [configuration reference](../../reference/generated/configuration/) for every field, default, and constraint.

## Start from a minimal configuration

Every valid `lyra.toml` requires `schema_version = 8` plus `[api]`, `[valkey]`, `[logging]`, and `[plugins]` sections. Optional sections apply field defaults automatically even when you set only a subset of keys:

```toml title="lyra.toml"
schema_version = 8
result_store_path = "/lyra_data/results.sqlite3"

[api]
public_base_url = "https://lyra.example.com"

[valkey]
url = "redis://valkey:6379/0"

[logging]
level = "INFO"

[plugins]
[[plugins.installed]]
distribution = "lyra-city-example"

[worker]
concurrency = 6
max_parallel_metrics = 1
session_cache_bytes = 268435456
```

Give the API and every worker the same configuration file, validate it offline, and restart both services after edits.

## Place configuration and secrets

Mount `lyra.toml` read-only at `/lyra_data/config/lyra.toml` in containers, or pass `--config /path/to/lyra.toml` to both `python -m lyra.server.main` and `python -m lyra.server.worker_launcher`.

Tune queue routing, process concurrency, in-job parallelism, and session memory through `[jobs]` and `[worker]`:

- **`jobs.queue`**: Redis Queue (RQ) name shared by the API and workers (default `"lyra"`)
- **`worker.concurrency`**: number of RQ worker processes pulling jobs from the queue (default `1`; each process executes one job at a time)
- **`worker.max_parallel_metrics`**: maximum metric handler threads running independent ready branches inside one job (default `1`, sequential; increase only when all enabled plugins are thread-safe)
- **`worker.session_cache_bytes`**: in-memory byte limit per session for `SessionMemo`, defaulting to `268435456` (256&nbsp;MB); values exceeding this limit spill to temporary disk files until the session closes, and `0` spills immediately
- **`worker.temp_dir`**: absolute parent directory for per-job scratch files (defaults to `/lyra_data/cache/jobs`)

Supply API credentials through environment variables on the API process only:

| Variable | Required by | Purpose |
| --- | --- | --- |
| `LYRA_AGENT_API_KEY` | API | Job submission, result downloads, reports, and MCP |
| `LYRA_ADMIN_API_KEY` | API | Administrator HTTP routes and `lyra-admin` CLI |

The API requires both keys with distinct values even when `mcp.enabled` is `false`. Give consumers the agent key, keep the administrator key for operators, and never pass API keys to worker processes.

## Configure plugin resources

Use the plugin’s registration name when you configure an [I/O resource](../../plugins/resources/#define-an-io-resource). In the city deployment, set each `path` under the corresponding table in `lyra.toml`:

| Resource table | File |
| --- | --- |
| `[resources.city_streets.config]` | `/app/data/streets.parquet` |
| `[resources.city_blocks.config]` | `/app/data/blocks.parquet` |

For a PostgreSQL with PostGIS resource named `city_db` backed by `PostgresIO`, set non-secret connection fields under `[resources.city_db.config]` and bind its `password` secret to a mounted UTF-8 file in `/lyra_data/secrets/`:

```toml
[resources.city_db.config]
host = "postgis.internal"
port = 5432
database = "urban_analytics"
user = "lyra_reader"

[resources.city_db.secrets.password]
file = "/lyra_data/secrets/city-db-password"
```

To read the password from a worker environment variable instead, replace the secret block with an `env` reference:

```toml
[resources.city_db.secrets.password]
env = "CITY_DB_PASSWORD"
```

Each secret block accepts exactly one key: `file` or `env`. Mount credential files or export referenced environment variables on every worker that runs the resource. Workers validate plugin-specific resource settings and resolve credentials when they first acquire the resource during a job; offline validation checks only the TOML structure.

## Validate a configuration file

Validate `lyra.toml` offline before deploying, in human-readable text or JSON:

```sh
uv run lyra-admin config validate ./lyra.toml
uv run lyra-admin --json config validate ./lyra.toml
```

Offline validation checks TOML syntax, schema constraints, URL rules, and plugin entries without connecting to Valkey or reading secrets. With `--json`, valid files print `{"valid": true, "schema_version": 8}` and exit with code `0`; invalid configuration exits with code `2`, and unreadable files exit with code `1`.

## Connect the API and workers to Valkey

Set `valkey.url` to an endpoint reachable from both the API and workers. Lyra accepts `redis://`, `rediss://`, and absolute three-slash `unix:///` URLs (and rejects `valkey://` because the underlying `redis-py` and RQ clients require `redis://`, `rediss://`, or `unix:///`):

| Transport | Example `valkey.url` |
| --- | --- |
| Network | `redis://valkey:6379/0` |
| Encrypted network with TLS and auth | `rediss://:your_valkey_password_here@valkey.example.com:6380/0` |
| Unix socket | `unix:///run/valkey/valkey.sock` |

Configure Valkey with `maxmemory-policy noeviction` (never `allkeys-lru` or `volatile-lru`). Evicting active RQ keys drops queued jobs, worker heartbeats, and live progress records.

`GET /ready` probes both SQLite and Valkey within `valkey.readiness_timeout_seconds` (default `1s`). When both respond, `/ready` returns HTTP 200 with `status: "ready"`. When SQLite is readable but Valkey is unreachable, `/ready` returns HTTP 200 with `status: "degraded"`: callers can still retrieve completed jobs and reports from SQLite, while new submissions and live queue queries fail. Check `status == "ready"` in deployment healthchecks before sending new job traffic.

## Set the public URL

Set `api.public_base_url` to the external URL clients use to reach Lyra. Lyra builds authenticated download handoff URLs from this value.

Follow these validation rules when setting `api.public_base_url` and `mcp.mount_path`:

- **`api.public_base_url`**: must be an absolute `http://` or `https://` URL with no embedded credentials, query string, or fragment; remote deployments require HTTPS and a multi-label hostname (`api.public_base_url` rejects single-label internal Docker hostnames such as `http://api:5219`, allowing HTTP only for loopback addresses like `http://localhost:5219`)
- **`mcp.mount_path`**: must start with `/` and **rejects a trailing `/`** (set `mount_path = "/mcp"`, not `"/mcp/"`), even though MCP clients connect to the public endpoint with a trailing slash (`https://lyra.example.com/mcp/`)

## Configure a reverse proxy

When running Lyra behind your own reverse proxy, set `api.public_base_url` to the external proxy URL and restrict `api.forwarded_allow_ips` to the proxy’s exact IP addresses or CIDR ranges (avoid wildcard trust if untrusted clients can reach the API port directly).

Configure the proxy to forward `Authorization`, `X-Forwarded-Proto`, and `X-Forwarded-For`, and **preserve the `Host` header** matching `api.public_base_url`. Lyra’s MCP server enables DNS-rebinding protection and rejects requests whose `Host` header does not match the configured public host. Verify that clients can both submit jobs and download results through the proxy path.

## Store computation results

Configure one SQLite database file on a single host so the API and every worker share durable job history and cached computations. Keep the file outside per-job scratch directories.

`result_store_path` defaults to `/lyra_data/results.sqlite3`. To choose another absolute path, set it before any TOML table header:

```toml
result_store_path = "/srv/lyra/results.sqlite3"
```

Lyra creates the parent directory on initialization and requires read/write permission on both the file and its parent directory for SQLite journal files. Keep `/lyra_data/results.sqlite3` on local filesystem storage on **one host**; do **not** put it on NFS or other network filesystems where concurrent SQLite locking is unreliable.

`/lyra_data/results.sqlite3` stores durable terminal job history (final statuses, structured failures, and full JSON results), cached outputs, descriptions, and execution reports. If the API cannot read this file, `GET /ready` returns HTTP 503 (`not_ready`).

### Preserve stored results

Keep the SQLite volume across restarts and updates. Workers evaluate graphs transiently and commit validated tables, descriptions, and reports in one atomic transaction; failed jobs write nothing to SQLite and leave earlier saved results intact. Read [Commit evaluations atomically](../../concepts/caching-and-revisions/#commit-evaluations-atomically) for the exact commit contract.

Lyra keeps saved job history, results, descriptions, and reports indefinitely across queue expiry, worker restarts, and revision changes. Plan for disk growth and operate backups and scratch cleanup explicitly:

- **Online SQLite backups**: copy the live database safely with `sqlite3 /lyra_data/results.sqlite3 ".backup '/backups/results.sqlite3'"` rather than copying the file directly with `cp` while workers write to it
- **Scratch directory cleanup**: remove completed job folders under `/lyra_data/cache/jobs` (or `worker.temp_dir`) older than active jobs, because Lyra doesn’t purge old scratch files automatically
- **Automatic cache reuse**: Lyra reuses cached values automatically based on each node’s computation granularity and versioned origins rather than TOML settings; coordinate `code_revision` and `Origin.revision` updates using the two-row table in [Keep cached results current](../../concepts/caching-and-revisions/#keep-cached-results-current)

Callers can read saved results by `job_id` through the HTTP API or open the SQLite file locally with `ResultStore` (no plugins or provider connections required); see [Read, download, and export results](../../use/results/#reopen-a-local-result).

### Plan storage for saved location inputs

Completed jobs save the provider records, operation pairs, and selection metadata needed to serve location-input downloads as Arrow IPC streams. Lyra stores each unique provider record batch once per qualified identity, references shared memberships across partitions, and joins correspondence pairs to saved target records on read without storing pre-rendered Arrow files.

Storage still grows with dense correspondence pairs, updated revisions, and distinct selections. Reading saved location inputs allocates memory proportional to the requested selection, while `describe()` reads metadata without decoding geometries. Review the [benchmark guide](../../contribute/benchmarks/) to measure storage and memory behavior for your workload.

## Apply a change

Edit `lyra.toml`, validate it offline with `uv run lyra-admin config validate ./lyra.toml`, and follow [Update a deployment safely](../updates/).

When verifying live settings with `uv run lyra-admin config-summary`, remember that `/admin/config-summary` reports only the API process’s subset (`api_host`, `api_port`, `queue`, `worker.concurrency`, `worker.temp_dir`, and `rq_retention_seconds`). It omits `worker.max_parallel_metrics`, `worker.session_cache_bytes`, and plugin resource secrets.

Follow [Install plugins in Docker](../plugins/) to add or enable plugin distributions. To validate configuration files or resource blocks programmatically from Python (`LyraConfig`, `IOConfig`, `ResourceConfig`, `SecretReference`), see the [Python API overview](../../reference/python/).
