# BookTrend Agent (BookTok + YA/New Adult)

BookTrend is a trend-monitoring agent and web app for tracking fast-rising YA and New Adult books from social/web signals.

## Features

- Mention collection from TikTok (seed/apify), Reddit, and Google News RSS
- Book extraction + canonicalization with Google Books fallback logic
- Trend scoring using volume, engagement, cross-platform spread, and velocity
- Local website dashboard (no login required by default)
- Personal watchlists (segment + keyword + minimum score)
- Alert channels:
  - Slack incoming webhooks
  - Email via SMTP
- Alert history tracking per account
- Hourly auto-scan worker (configurable interval)
- Markdown report download

## Quick start (local)

1. Create environment and install optional dependency:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

2. Configure env:

```bash
cp .env.example .env
```

3. Start the app:

```bash
python3 -m booktrend_agent.cli serve --host 127.0.0.1 --port 8000
```

4. Open in browser:

`http://127.0.0.1:8000`

5. Add watchlists/channels, then click **Run Scan Now**.

Auto-scan runs every hour by default and dispatches alerts automatically.

## CLI commands

```bash
python3 -m booktrend_agent.cli run-once --lookback-hours 24 --limit-per-source 80
python3 -m booktrend_agent.cli run-once --notify
python3 -m booktrend_agent.cli notify
python3 -m booktrend_agent.cli report --top 20
python3 -m booktrend_agent.cli serve --host 127.0.0.1 --port 8000
```

## Deploy (Render)

This repo includes `Dockerfile` and `render.yaml`.

1. Push repo to GitHub.
2. In Render: New + Blueprint -> select repo.
3. Set env vars:
- `PUBLIC_BASE_URL` to your deployed URL
- `APP_SECRET` (Render can auto-generate)
- TikTok/SMTP vars as needed
4. Deploy.

`render.yaml` mounts `/data` and stores SQLite at `/data/booktrend.sqlite3`.

## Deploy (Render Free Mode)

This repo also includes `render-free.yaml` for free-tier deployment.

1. In Render: New + Blueprint -> select repo.
2. Set Blueprint path to `render-free.yaml`.
3. Deploy.

Free mode notes:
- Uses `/tmp/booktrend.sqlite3` (ephemeral storage).
- Data can reset on restart/redeploy.
- Auto-scan is disabled by default in free mode (free services can sleep when idle).
- Use the dashboard "Run Scan Now" button to refresh results.

## Deploy (Railway)

This repo includes `Dockerfile` and `railway.json`.

1. Create a new Railway project from GitHub repo.
2. Railway will build using Dockerfile.
3. Set env vars:
- `PORT` (Railway sets this automatically)
- `PUBLIC_BASE_URL`
- `APP_SECRET`
- any TikTok/SMTP vars
4. Add a persistent volume and set `BOOKTREND_DB_PATH` to that mount, for example `/data/booktrend.sqlite3`.

## Key environment variables

- `BOOKTREND_DB_PATH`
- `PUBLIC_BASE_URL`
- `APP_SECRET`
- `SESSION_DAYS`
- `AUTO_SCAN_ENABLED`
- `AUTO_SCAN_INTERVAL_MINUTES`
- `AUTO_SCAN_LOOKBACK_HOURS`
- `AUTO_SCAN_LIMIT_PER_SOURCE`
- `AUTO_SCAN_RUN_ON_START`
- `AUTH_ENABLED`
- `TIKTOK_PROVIDER` (`file` or `apify`)
- `TIKTOK_APIFY_TOKEN`
- `TIKTOK_APIFY_ACTOR_ID`
- `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`
- `SMTP_USE_TLS`, `SMTP_USE_SSL`

## Compliance note

Use only approved data-access paths and follow each platform's terms and legal requirements, especially for TikTok and other social networks.

If you want login enabled later, set `AUTH_ENABLED=true` and restart the app.
