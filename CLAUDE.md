# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What This Project Does

**gtfsdb** is a Python library that loads GTFS (General Transit Feed Specification) ZIP data into relational databases (PostgreSQL/PostGIS, SQLite, Oracle, MySQL) and provides SQLAlchemy ORM models for querying transit data. It also computes derived/enhanced tables (RouteStop, Pattern, Block, UniversalCalendar) from the raw GTFS data.

## Build and Run

**Install via buildout:**
```bash
pip install zc.buildout
buildout install prod             # SQLite support only
buildout install prod postgresql  # Include PostgreSQL driver
buildout install testrunner       # Add test runner
```

**CLI usage:**
```bash
bin/gtfsdb-load --database_url sqlite:///gtfs.db path/to/gtfs.zip
bin/gtfsdb-load --database_url postgresql://localhost/transit --is_geospatial http://example.com/gtfs.zip
bin/gtfsdb-current-load --database_url sqlite:///gtfs.db   # load derived tables only
```

**Python API:**
```python
from gtfsdb.api import database_load
db = database_load('gtfs.zip', url='sqlite:///gtfs.db', current_tables=True, is_geospatial=False)
```

**Docker:**
```bash
docker build -t gtfsdb .
docker run gtfsdb --database_url <db_url> <gtfs_file_or_url>
```

**Run tests:**
```bash
bin/test                              # all tests
bin/test gtfsdb.tests.test_load       # single file
bin/test gtfsdb.tests.test_model.TestRoute  # single class
```

## Architecture

### Data Flow
```text
GTFS ZIP (URL or local)
  → GTFS.load()         [model/gtfs.py]   — downloads + unzips to temp dir
  → Database.load_tables()  [model/db.py] — iterates ORM classes in dependency order
  → Base.load()         [model/base.py]   — reads CSV, batch-inserts rows (default 10k)
  → Database.postprocess_tables()         — computes derived tables, calculates geometry
```

### Key Modules

| File | Role |
|------|------|
| `api.py` | `database_load()` — main public entry point |
| `scripts.py` | CLI entry points (`gtfsdb-load`, `gtfsdb-current-load`, etc.) |
| `config.py` | Constants: `DEFAULT_BATCH_SIZE`, `DEFAULT_DATABASE_URL`, `SRID`, datasource flags |
| `model/db.py` | `Database` class — engine/session management, table creation, load orchestration |
| `model/gtfs.py` | `GTFS` class — ZIP retrieval, unzip, delegates to Database |
| `model/base.py` | `Base` / `_Base` — SQLAlchemy declarative base + CSV loading, schema management, geometry support |
| `model/route_base.py` | `RouteBase` mixin — query helpers (active routes, route lists) |
| `model/stop_base.py` | `StopBase` mixin — stop query helpers |
| `model/route_stop_base.py` | `RouteStopBase` mixin — route-stop relationship queries |

### Standard GTFS Tables (loaded from feed CSV files)
`agency`, `route`, `stop`, `trip`, `stop_time`, `calendar`, `calendar_date`, `shape`, `fare`, `transfer`, `frequency`, `feed_info`, `translation`, `stop_feature`

### Derived Tables (computed during `post_process`)
- `UniversalCalendar` — merges `calendar.txt` + `calendar_dates.txt` into per-date rows
- `RouteStop` — denormalized route↔stop pairs with active date ranges
- `Pattern` — unique route geometry patterns from shape sequences
- `Block` — vehicle block sequences ordered by departure time

### Table Loading Order
Defined in `SORTED_CLASS_NAMES` in `__init__.py` to satisfy foreign key constraints: lookup tables → Agency/Feed → Calendar → Route/Stop → Shape/Pattern → Trip/StopTime → Derived tables.

## Configuration

Key CLI flags (also `database_load()` kwargs):

| Flag | Default | Description |
|------|---------|-------------|
| `--database_url` / `-d` | `sqlite://` | SQLAlchemy connection URL |
| `--schema` / `-s` | None | Optional DB schema name |
| `--batch_size` / `-b` | 10000 | Rows per insert batch |
| `--is_geospatial` / `-g` | False | Enable PostGIS geometry columns |
| `--current_tables` / `-ct` | False | Load derived tables after GTFS |
| `--ignore_postprocess` | False | Skip all post-processing |
| `--ignore_blocks` | False | Skip Block table computation |

## Local GTFS Data

`gtfs_kent/` and `gtfs_essex/` contain unpacked GTFS feeds for local development. `gtfs_kent.zip` and `shaped_gtfs.zip` are packaged versions.

## Tests

Tests use a bundled sample feed (`gtfsdb/tests/large-sample-feed.zip`) and load into a temporary SQLite database. PostgreSQL tests use `load_pgsql()` from `tests/base.py` and require a running Postgres instance.
