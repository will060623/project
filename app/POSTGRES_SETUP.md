# App PostgreSQL Setup

## 1) One-command bootstrap (recommended)

From project root:

```bash
make db-bootstrap-seed
```

This does:
- start/create Docker container `attack-sim-postgres`
- initialize schema from `app/sql/init_postgres.sql`
- seed `mitre_techniques` from `app/llm/linux_attack_lookup.json`

Default DB connection (matches `app/config.py`):
- host: `localhost`
- port: `5432`
- db: `attack_simulator`
- user: `simulator`
- password: `simulator123`

## 2) Run API

```bash
make run-app
```

## 3) Verify

```bash
curl -s http://127.0.0.1:8000/health
# {"status":"ok"}
```

Then call scenario API:

```bash
curl -s http://127.0.0.1:8000/api/scenarios
```

## 4) Useful commands

- Schema only:
  ```bash
  make db-bootstrap
  ```
- Re-seed MITRE techniques only:
  ```bash
  make db-seed-mitre
  ```
