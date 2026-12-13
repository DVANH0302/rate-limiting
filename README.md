# Rate limiter

A per-API-key rate limiter (Python 3.12, FastAPI, SQLite). Server processes on one machine share the limits through one SQLite file. Requirements are in [SPEC.md](SPEC.md).

## Quick start

```
uv run fastapi dev app/main.py     # API docs at http://127.0.0.1:8000/docs
uv run pytest -q

curl -i -H "X-API-Key: demo-token-bucket" http://127.0.0.1:8000/ping    # PowerShell: curl.exe
```

| API key | Algorithm | Limit |
|---|---|---|
| `demo-token-bucket` | token bucket | 10 requests per second |
| `demo-sliding-log` | sliding window log | 10 requests per second |

## API

`GET /ping` with the header `X-API-Key: <key>`

| Status | When |
|---|---|
| 200 | Within the limit |
| 401 | Missing or unknown key |
| 429 | Over the limit; `Retry-After` gives the seconds to wait |
| 503 | Database still locked after 5s |

# Low-level design

Calls go one way: [main.py](app/main.py) (routes) → [service.py](app/service.py) (algorithms) → [repository.py](app/repository.py) (SQL) → SQLite.

## Data model

| Table | Columns |
|---|---|
| `users` | `user_id` (the API key), `algorithm`, `max_limit`, `quota`, `last_used` |
| `request_logs` | `log_id`, `user_id`, `time` |

`quota` and `last_used` are for the token bucket. `request_logs` is for the sliding window log.

## Core flow

```
GET /ping
   |
lock the database        -- timeout -----> 503
   |
find the user            -- not found ---> 401
   |
run the user's algorithm
   |
save and unlock          -- allowed -----> 200
                         -- rejected ----> 429
```

## Token bucket

A bucket holds up to `max_limit` tokens and refills at `max_limit` tokens per second. A request costs one token. The refill is calculated when a request arrives, so there is no timer.

```
quota = min(max_limit, quota + (now - last_used) * max_limit)

if quota >= 1:  save(quota - 1, now), allow
else:           save(quota, now), reject with Retry-After = max(1, ceil((1 - quota) / max_limit))
```

## Sliding window log

Each allowed request is logged with its time. Only the last second counts.

```
count = logs with time > now - 1

if count < max_limit:  add log(now), allow
else:                  reject with Retry-After = 1
```

## Trade-off

| | Token bucket | Sliding window log |
|---|---|---|
| Storage per key | 2 numbers | 1 row per allowed request |
| Allowed in any 1s span | Almost 2 x `max_limit` | `max_limit` |

## Concurrency

Two requests must not both take the last token. Each check starts with `BEGIN IMMEDIATE`, which takes SQLite's write lock before the first read, across threads and processes.

## Known gaps

- One machine only: all processes must share the SQLite file.
- All keys wait on one database lock, so it slows down under heavy load.
- A clock change (e.g. time sync) can briefly affect limits.
