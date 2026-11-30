# FlagPole — Feature Flag Service

FlagPole is a full-stack feature flag server and demo storefront built with FastAPI, SQLite, Bootstrap 5.3, and vanilla JavaScript. Release managers can toggle features on/off, adjust percentage rollouts, and manage per-user overrides on the Flag Board, while open ShopDemo tabs pick up changes in under 1 second without reloading.

## Quick Start

1. Create a virtual environment and install dependencies:

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS / Linux: source .venv/bin/activate
pip install -r requirements.txt
```

2. Check your `.env` file (or copy from `.env.example`):

```bash
cp .env.example .env
```

3. Start the server:

```bash
uvicorn app.main:app --reload
```

4. Open the app in your browser:
   - Flag Board: `http://127.0.0.1:8000/board.html`
   - ShopDemo: `http://127.0.0.1:8000/shop.html`
   - Change Log: `http://127.0.0.1:8000/changes.html`
   - How It Works: `http://127.0.0.1:8000/about.html`
   - FastAPI Swagger docs: `http://127.0.0.1:8000/docs`

To edit flags on the Flag Board, click **Settings** in the top bar and paste the `ADMIN_KEY` from `.env` (stored only in `sessionStorage` for the current browser tab).

To reset the SQLite database back to `data/sample-data.json`:

```bash
python -m app.db --reset
```

## How Flags, Buckets, and Evaluation Work

### Stable Hash Bucketing

Each `(flag_key, user_id)` pair is mapped to an integer from `0` to `99`:

```python
digest = hashlib.md5(f"{flag_key}:{user_id}".encode("utf-8")).hexdigest()
bucket = int(digest[:8], 16) % 100
```

Because the hash is deterministic, a user never flips on refresh, and raising `rollout_pct` from `30% -> 50% -> 70%` only adds users without removing anyone already in.

| User | `md5[:8]` (`new_checkout`) | Bucket | 30% | 50% | 70% | 100% |
| --- | --- | --- | --- | --- | --- | --- |
| asha | `e1c6562d` | 89 | off | off | off | on |
| ben | `c4bdf38c` | 88 | off | off | off | on |
| chen | `9f3a6422` | 66 | off | off | on | on |
| dev | `458b473c` | 44 | off | on | on | on |
| ela | `a2252e92` | 46 | off | on | on | on |
| farah | `a8c7d77d` | 17 | on | on | on | on |
| gopi | `dcb73548` | 48 | off | on | on | on |
| hina | `d2018b43` | 47 | off | on | on | on |
| isha | `3e7548d1` | 45 | off | on | on | on |
| jay | `78865f59` | 53 | off | off | on | on |

You can verify any flag and percentage from the command line:

```bash
python scripts/bucket_cli.py new_checkout 50 --distribution
```

### Evaluation Order

First matching rule wins:

1. Flag unknown or archived -> `false` (`"unknown flag"`)
2. `enabled == 0` -> `false` (`"off"`) — kill switch beats overrides
3. Per-user override exists -> override value (`"override"`)
4. `bucket < rollout_pct` -> `true` (`"rollout: bucket B < P"`)
5. Otherwise -> `false` (`"rollout: bucket B >= P"`)

## Data Model

SQLite stores all state on the server so every browser sees the same flags and audit history:

- `flags`: `key`, `description`, `enabled`, `rollout_pct`, `rev`, `archived`, `created_at`, `updated_at`
- `overrides`: `(flag_key, user_id)` primary key, `value`, `created_at`
- `changes`: `version` (autoincrement), `ts` (UTC ms), `flag_key`, `field`, `old_value`, `new_value`, `actor`, `note`
- `demo_users`: 10 seeded users (`asha` through `jay`)

Every flag mutation updates the flag and inserts its change-log row in one `BEGIN IMMEDIATE` transaction so version numbers never have gaps.

ShopDemo saves the last valid evaluation per user in `localStorage` under `flagpole:snapshot:<user>` as a last-known-good fallback when the server is slow or offline.

## API Endpoints

| Method & Path | Auth | Purpose |
| --- | --- | --- |
| `GET /health` | Open | Health check, active flag count, head version |
| `GET /api/flags` | Client / Admin | List flags (`?include_archived=true` optional) |
| `GET /api/flags/{key}` | Client / Admin | Flag details, overrides, buckets, last 50 changes |
| `POST /api/flags` | Admin | Create flag (starts off, rollout 100, rev 1) |
| `PATCH /api/flags/{key}` | Admin | Toggle on/off or update rollout % (requires `rev`) |
| `POST /api/flags/{key}/archive` | Admin | Archive flag (keeps history, evaluates as off) |
| `PUT /api/flags/{key}/overrides/{user}` | Admin | Add or update per-user override |
| `DELETE /api/flags/{key}/overrides/{user}` | Admin | Remove per-user override |
| `GET /api/evaluate?user=<id>` | Client / Admin | Evaluate all active flags and reasons for a user |
| `GET /api/changes?since=<v>&limit=500` | Client / Admin | Return contiguous changes after version `v` |
| `GET /api/users` | Client / Admin | List seeded demo users |
| `POST /api/admin/reset` | Admin | Reset DB from `data/sample-data.json` |

### Roles and Public Client Key

`CLIENT_KEY` is read-only and intentionally included in ShopDemo's JavaScript so any browser tab can evaluate flags and poll `/api/changes`. It is rejected with `403 forbidden` on every mutating route. `ADMIN_KEY` lives only in `.env` (which is git-ignored) and is never placed in any HTML or JS file.

## Using `static/js/flags.js`

```html
<div data-flag="promo_banner" hidden>Diwali Sale Banner</div>
<div data-flag-off="new_checkout">Old Checkout</div>
<div data-flag="new_checkout" hidden>New Checkout</div>

<script src="/js/flags.js"></script>
<script>
  const client = FlagPole.createClient({
    user: "farah",
    clientKey: "fp_client_demo_2026",
    onUpdate: (info) => console.log("v" + info.version, info.flags),
    onStatus: (s) => console.log(s.online ? "online" : "offline"),
  });
  client.start();
</script>
```

## Tests & Propagation Measurement

Run the pytest suite:

```bash
pytest -v
```

With the server running (`uvicorn app.main:app`), run the 100-client propagation test at 500 ms and 2000 ms polling:

```bash
python scripts/propagation_test.py --poll-ms 500
python scripts/propagation_test.py --poll-ms 2000
```

At 500 ms polling (`100 / 0.5s = 200 req/s`), worst-case latency is roughly one poll interval plus request time (~515 ms), which stays comfortably under the 1,000 ms target with zero missed events. At 2,000 ms polling (`50 req/s`), server load drops by 4x, but changes made right after a poll wait up to 2 seconds to be picked up, so max latency exceeds 1,000 ms.

## Optional Export/Import Script

```bash
python scripts/flags_io.py export flags.json
python scripts/flags_io.py import flags.json
```
