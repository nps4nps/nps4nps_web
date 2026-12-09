NPs4NPs Web
===========

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.23509989.svg)](https://doi.org/10.5281/zenodo.23509989)

Contents
--------
- [Overview](#overview)
- [Local Development Setup](#local-development-setup)
- [Syncing & Debugging Nanopublications](#syncing--debugging-nanopublications)
- [Running the Web App Locally](#running-the-web-app-locally)
- [Running Offline Unit Tests](#running-offline-unit-tests)
- [Docker & Production Deployment](#docker--production-deployment)
- [Attribution](#attribution)

## Overview

This repository contains the source code for the **Nanopublications for Natural Products (NPs4NPs)** web application (`nps4nps_web`).

The platform provides:
- A **Nanopub-only SPARQL & SQLite data layer** (`sparql/*.rq` + `app/services/sync_service.py`) that populates all views strictly from valid, non-retracted, non-superseded NPs4NPs nanopublications.
- A **SPARQL-restricted Sampling Map** (`/sampling/default`) with server-side filters (biome/ecosystem, year range, contributor ORCID, and downstream linkage) and direct links to Trusty Nanopub URIs.
- A **Declared Sampling Campaigns** feed (`/intentionSample/default`).
- A **Use-Case & Dereplicated Natural Products Explorer** (`/use-cases` and `/use-cases/entity?uri=...`) connecting sampling campaigns, samples, microbial isolates, extracts, and dereplicated compounds.

## Local Development Setup

*Prerequisite: `uv` (`>=0.11`) and Python `>=3.12`.*

```bash
git clone https://github.com/nps4nps/nps4nps_web.git
cd nps4nps_web
uv sync --locked --extra dev
```

## Syncing & Debugging Nanopublications

All SPARQL queries live as standalone `.rq` files in [`sparql/`](sparql/) (`sampling_intentions.rq`, `samples.rq`, `microorganisms.rq`, `extracts.rq`, `dereplications.rq`).

Populate the local SQLite cache (`.local_data/nanopubs.sqlite3` outside Docker, or `/data/nanopubs.sqlite3` inside Docker) strictly from the Nanopublication SPARQL endpoint:

```bash
# Sync all 5 templates from https://query.nanopub.univie.ac.at/repo/full
uv run sync-nanopubs --verbose

# Inspect rendered SPARQL queries without hitting the network
uv run sync-nanopubs --print-query --limit 10

# Dry-run live SPARQL queries without writing to SQLite
uv run sync-nanopubs --dry-run --verbose

# Query a specific template or alternative endpoint with safe CLI filters
uv run debug-sparql samples --orcid 0000-0003-3384-5328 --year-min 2022 --limit 5
uv run debug-sparql dereplications --endpoint https://query.knowledgepixels.com/repo/full --print-query
```

## Running the Web App Locally

After running `uv run sync-nanopubs`, start the FastAPI server locally without needing Redis or Docker:

```bash
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Open:
- Home: `http://127.0.0.1:8000/`
- Sampling map: `http://127.0.0.1:8000/sampling/default`
- Sampling campaigns: `http://127.0.0.1:8000/intentionSample/default`
- Use-case & dereplicated NPs explorer: `http://127.0.0.1:8000/use-cases`

## Running Offline Unit Tests

Unit tests run 100% offline (live HTTP/SPARQL requests are blocked automatically unless `--network` is explicitly passed) using deterministic fixtures in `tests/fixtures/sparql/`:

```bash
uv run pytest -v
uv run ruff check .
uv run ruff format --check .
```

## Docker & Production Deployment

### Quickstart with Docker

```bash
docker run -p 8000:8000 ghcr.io/nps4nps/nps4nps_web:latest
```

*This default image does not set a production `SECRET` key and must not be used directly in production.*

### Development Docker Compose (FastAPI + Celery Worker + Beat + Redis)

```bash
docker compose -f dev-compose.yml build
docker compose -f dev-compose.yml up --watch
```

The Celery worker initializes and refreshes the SQLite Nanopub store (`app/tasks/sampling.py`) every 30 minutes (`settings.time_update_defaults`).

### Production (`lisc.univie.ac.at`)

- Download the content of [`production/lisc`](production/lisc).
- Configure reverse-proxy routing in `/etc/nginx/` on the VM.
- Set `SECRET` (and optionally `GEONAMES_USERNAME`) in `.env` (see [`template.env`](template.env)).
- Pull and start:

```bash
docker compose -f compose.yml pull
docker compose -f compose.yml up -d
```

## Attribution

### License

This app is an open source tool licensed under the MIT license (see [LICENSE](LICENSE)).

### Publications

TBA

### Acknowledgements

TBA
