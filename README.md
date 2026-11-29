# Flight Pricer

A personal flight-price tracker for round trips from New York (JFK and Newark) and Boston.

- A scheduled GitHub Action scrapes Google Flights once a day.
- Results are committed as JSON, so the history stays in the repo.
- GitHub Pages serves the public dashboard.
- Invite-only accounts, personal route pages, and the owner-only scrape queue run on a FastAPI app hosted on Vercel. Accounts and personal fares live in hosted Postgres (Neon). Resend sends the mail. The scrapers stay on GitHub Actions.

The public dashboard is read-only. Booking stays manual. The dashboard links to Google Flights and to [Capital One Travel](https://travel.capitalone.com/). It does not log in or book anything.

Dates and prices in this repo are public, because GitHub Pages on a free account needs a public repo. The scraper still commits `site/data/queue.json`, so that file stays in the public git repo. The Pages upload deletes it before publishing, and the account app answers 404 for `/data/queue.json`. The queue page itself is only available to the owner account.

## What the dashboard does

- One row per route, with the cheapest saved fare, the dates of that fare, and when it was fetched.
- Opening a row shows the date chart and the saved fares.
- Each saved date shows when a price last came back successfully.
- Each row has the change since the previous saved price, the best price seen, and links out.
- When the account app is reachable, the header offers **Sign in** and **Request access**. A signed-in user gets **My routes**. The owner also gets **Admin**.

Route windows live in `config.yaml`. After a hand edit, run `python -m scraper.export_config` and commit `site/data/config.json` so the dashboard matches. The next scheduled scrape uses that committed file.

Boston, JFK, and Newark each have their own chain and start at different times of day. Each airport pair is its own job, and the next job in that chain starts as soon as the previous one finishes. A failed route does not stop the chain. There is no extra wait between routes. Inside a pair, date fetches use two workers and a wider backoff jitter. Dates that failed are tried once more after `cooldown_minutes` (`config.yaml`, or the workflow input). The job merges that pair into the saved data and pushes. If main moved, it merges the pair again instead of rebasing the data commit. Other airports, and this airport’s other cities, stay as they were. A second run for the same airport waits, and does not block the other airports.

## One-time GitHub setup

1. Settings → Pages → Source: **GitHub Actions**.
2. Settings → Actions → General → Workflow permissions: **Read and write**.
3. Actions → **scrape** → **Run workflow** for the first full pass.
4. Open `https://simonrisman.github.io/flightpricer/`.

The clocks are UTC times locked to Eastern Standard Time, so daylight time shifts them an hour later on the Eastern clock. Boston runs at 13:00 UTC (8:00am EST, 9:00am EDT). JFK runs at 19:00 UTC (2:00pm EST, 3:00pm EDT). Newark runs at 03:00 UTC (10:00pm EST, 11:00pm EDT). Each pair job is allowed 2 hours. **Run workflow** takes `mode`, an origin of `BOS`, `JFK`, `EWR`, or `all`, and an optional route id. A keepalive step re-enables the workflow on every run so GitHub does not disable it after 60 days of inactivity.

## Routes

All of these are round trips from JFK, EWR, and BOS. Edit the windows in `config.yaml`.

| Route | Window | Days | Nights |
| --- | --- | --- | --- |
| Bogotá | 2027-03-01 – 2027-03-21 | Every day | 7–15 |
| Medellín | 2027-03-01 – 2027-03-21 | Every day | 7–15 |
| Buenos Aires | 2027-04-01 – 2027-05-15 | Every day | 7–15 |
| Paris | 2027-05-17 – 2027-06-25 | Every day | 7–15 |
| Madrid | 2027-04-12 – 2027-05-31 | Every day | 7–15 |
| Barcelona | 2027-05-17 – 2027-06-20 | Every day | 7–15 |
| Tbilisi | 2027-08-01 – 2027-09-30 | Every day | 14–17 |
| Ponta Delgada | 2027-06-01 – 2027-07-10 | Every day | 7–15 |
| Funchal | 2027-04-12 – 2027-06-10 | Every day | 7–15 |

## Local use

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
pytest
python -m scraper.main --dry-run
python -m scraper.main --limit 3
python -m scraper.main --price-pass --dry-run --only-route bog --only-origin JFK --only-dest BOG
python -m scraper.export_config
python -m http.server -d site 8000
```

`python -m http.server -d site 8000` serves the public dashboard only. Accounts need the app, which also serves that same dashboard. Copy `.env.example` to `.env`, fill the values on your machine, and do not commit `.env`:

```bash
cp .env.example .env
set -a && source .env && set +a
uvicorn server.app:create_app --factory --host 127.0.0.1 --port 8000
```

Locally, leave `DATABASE_URL` empty to use a gitignored SQLite file, and set `EMAIL_BACKEND` to `console` so mail prints on this machine. Production never uses that console mailer.

`--dry-run` prints every search and does not touch the network. After a hand edit to `config.yaml`, run `python -m scraper.export_config` and commit `site/data/config.json` so the dashboard matches.

Google Flights access is isolated in `scraper/source_google.py` (`fast-flights` 3.1.0). `settings.source: playwright` is only a stub.

Each scheduled run is one origin. The workflow lists every airport pair as its own job, in config order, and each job `needs` the previous one. `if: !cancelled()` keeps the chain going when a route fails, and stops it when the run is cancelled. The next route starts as soon as the runner finishes the previous job. A configurable cooldown (default 3 minutes) waits once before the retry of dates that failed, and does not sit between routes. A job uses `--price-pass` for that pair: a fli (PyPI `flights`) date sweep over the expanded date pairs, grouped by trip length and capped at 93 departure dates per call, then a full itinerary with fast-flights for the 3 cheapest dates. The job merges that pair into `latest.json`, history, `status.json`, and `queue.json`, then pushes. If the push is rejected it merges the pair onto latest main and tries again. Other origins and the origin’s other cities are left untouched. An ad-hoc one-date job stays on fast-flights. No SearchAPI key is required. Optional `FLIGHTS_MAX_WORKERS` (default 2, max 10) caps how many Google Flights pages fli fetches at once. Throttle errors (HTTP 429 and similar) retry with exponential backoff and a full extra base of jitter, up to five attempts. Each route job is limited to 2 hours, under GitHub’s 6-hour job limit. A full origin chain is about 90 minutes at the recent pace.

## Accounts

GitHub Pages cannot run sign-in, so accounts live in the Vercel app (`app.py` loads `server.app`). The scrapers stay on GitHub Actions. The public dashboard at `https://simonrisman.github.io/flightpricer/` keeps reading the published JSON. `site/account.json` stays `{"url": ""}` until step 8 below.

Someone who wants an account submits a name, email, and optional note at `/request`. The app emails that request to the owner. There is no public sign-up. The email link opens a confirm page; Approve or Deny is a POST, so opening the link does not decide the request. Approval emails a one-time link to set a password. Forgot-password emails a one-time link that expires in one hour. Passwords are hashed with argon2. The session cookie is HttpOnly and SameSite=Lax. Login, access requests, and password resets are rate-limited.

A personal page is one origin airport and up to five destinations. Each destination has its own departure window of at most 31 days, checked on the server. Prices use the same card layout as the main dashboard. If that origin, destination, and departure date already fall inside a main route window, the page shows the saved main fare and does not scrape those dates again. Dates outside the main window become one scrape job stored in Postgres. Two people with the same uncovered window share one job. `.github/workflows/scrape-personal.yml` claims every pending personal job, whatever the origin, and runs the same `scraper.main --price-pass` path, including the delay, throttle backoff, and failed-date cooldown. Finished jobs are claimed again after 20 hours. The clocks are 06:17, 09:17, 16:17, and 22:17 UTC, so a new watch does not wait on a single airport slot and a finished watch refreshes about once a day. The workflow uses its own concurrency group, `scrape-personal`, and does not join `scrape-BOS`, `scrape-JFK`, or `scrape-EWR`, so a personal run cannot hold up the main chains. The workflow posts fares back to the app. It does not commit them, upload them as artifacts, or print the window or the prices. The Actions log only says whether a job started, how many fares were saved, or that it failed.

### Where user data lives

The user database is a Neon Postgres database. Supabase Postgres is the same shape if you prefer it. The connection string is the Vercel environment variable `DATABASE_URL` and nowhere else. Production refuses to start with SQLite, so a database file cannot be baked into the deployment.

Nothing user-related is stored in this repo, in GitHub Actions artifacts, or on the Pages site. That includes accounts, password hashes, emails, access requests, session and email tokens, personal route settings, and personal scrape fares. Those rows are readable only through the signed-in app. The public repo still contains the main dashboard fares, `config.yaml`, and `site/data/queue.json` (progress for the public routes). Pages deletes `queue.json` before upload, and the app returns 404 for it. The queue page is served only to the owner account.

Email links contain a one-time token in the URL. Vercel's private function logs can therefore include that path. The token is stored only as a hash, expires, and works once. It is not written to GitHub.

### Setup, in order

Do not merge until these steps are done. Generate random values on your machine and paste them into the host. Do not put them in the repo, in a commit, or in an Actions log.

1. **Neon.** Sign up at Neon and create a project. Copy the pooled connection string (the host contains `-pooler`, and TLS is required). You will paste it into Vercel as `DATABASE_URL`. A Supabase project works too: use its pooled Postgres URI the same way.
2. **Resend.** Sign up at Resend, add and verify a domain you control, and create an API key. The free tier can mail a requester only after the domain is verified. `EMAIL_FROM` must be an address on that domain. The API key is `RESEND_API_KEY`.
3. **Two random strings.** On your machine, generate a long random string for `SESSION_SECRET` and a different one for `SCRAPER_TOKEN`. Do not save them in this repo.
4. **Vercel.** Sign up at Vercel, import this GitHub repository, and leave the framework as FastAPI (`app.py`). Before the first production deploy, open Project → Settings → Environment Variables and set the variables in the table below for Production. Set `FLIGHTPRICER_ENV` to `production`. Deploy.
5. **App URL.** Copy the deployment origin (no trailing slash) into `APP_BASE_URL` on Vercel, then redeploy so email links use it. Also put that same origin and the same `SCRAPER_TOKEN` in GitHub: Settings → Secrets and variables → Actions → Actions secrets.
6. **Owner login.** On the first boot, set `ADMIN_EMAIL` to simon.risman@gmail.com and `ADMIN_PASSWORD` to a password you choose (at least 10 characters). The app hashes it and creates the admin account. Sign in at `/login`. An admin lands on `/admin`. Then delete `ADMIN_PASSWORD` from Vercel so later deploys do not keep offering it. The hash stays in Neon. To replace it later, set `ADMIN_PASSWORD` and set `ADMIN_PASSWORD_RESET` to `1`, redeploy once, sign in, then delete both. A normal deploy does not overwrite a password that is already set. Forgot password works once Resend is configured. `ADMIN_NAME` is optional and defaults to Simon Risman. Access requests go to `OWNER_EMAIL`, which defaults to simon.risman@gmail.com.
7. **Confirm.** Open `/api/health` and sign in. Submit an access request and approve it from the email link. The personal scrape workflow skips when `APP_BASE_URL` or `SCRAPER_TOKEN` is missing.
8. **Pages link.** Set `site/account.json` to the Vercel origin and commit it so the GitHub Pages dashboard can show Sign in. The origin is public. The file looks like `{"url": "https://your-deployment-origin"}` with your real origin and no trailing slash. When the Vercel app itself serves the site, `/api/session` works on that origin without this file.

### Secret names and where they go

`.env.example` lists these names with empty values. `.env` is gitignored. Do not commit values.

| Name | Where |
| --- | --- |
| `DATABASE_URL` | Vercel only. Pooled Neon (or Supabase) Postgres URL. |
| `SESSION_SECRET` | Vercel only. Random string. Signs session and email tokens. |
| `RESEND_API_KEY` | Vercel only. |
| `EMAIL_FROM` | Vercel only. Sender on the verified Resend domain. |
| `APP_BASE_URL` | Vercel and GitHub Actions secrets. Public origin, no trailing slash. |
| `SCRAPER_TOKEN` | Vercel and GitHub Actions secrets. Same random string in both places. |
| `ADMIN_EMAIL` | Vercel. simon.risman@gmail.com for the owner account. |
| `ADMIN_PASSWORD` | Vercel for the first boot only, then delete it. |
| `ADMIN_PASSWORD_RESET` | Vercel. Set to `1` for one redeploy only when replacing the admin password. |
| `FLIGHTPRICER_ENV` | Vercel. Set to `production`. |
| `ADMIN_NAME` | Vercel, optional. |
| `OWNER_EMAIL` | Vercel, optional. Defaults to simon.risman@gmail.com. |
| `PUBLIC_DATA_URL` | Vercel, optional. Defaults to the GitHub Pages origin. |
| `QUEUE_SOURCE_URL` | Vercel, optional. Defaults to the raw public `queue.json` on `main`. The admin page reads it after the server checks the session. |
| `COOKIE_SECURE` | Vercel, optional. Defaults to on when `APP_BASE_URL` is https. |
| `TRUST_PROXY` | Vercel, optional. Defaults to on in production. |
| `GITHUB_REPO` | Vercel, optional. Defaults to `simonrisman/flightpricer`. |

GitHub Actions secrets are only `APP_BASE_URL` and `SCRAPER_TOKEN`. Do not add `DATABASE_URL`, `SESSION_SECRET`, `RESEND_API_KEY`, or `ADMIN_PASSWORD` to GitHub. The personal workflow never prints those values.
