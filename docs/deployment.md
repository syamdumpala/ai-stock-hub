# Production deployment

The production stack runs on one Ubuntu server with Docker Compose:

- Caddy is the only public container and serves HTTPS on ports 80 and 443.
- Next.js, FastAPI, Celery worker, and Celery beat run on the private Compose network.
- PostgreSQL and Redis persist to Docker volumes and are not exposed publicly.
- Alembic migrations complete before the API, worker, or scheduler starts.

This is the simplest production topology for the current application. For higher
availability, replace the database and Redis containers with managed services and run
the application services on a multi-instance platform.

## 1. Provision the server and domain

Create an Ubuntu 24.04 LTS server with at least 2 vCPU, 4 GB RAM, and 40 GB storage.
Use an SSH key, create a non-root sudo user, and allow inbound TCP 22, 80, and 443 plus
UDP 443. Do not expose ports 3000, 5432, 6379, or 8000.

Create an `A` DNS record for the production hostname pointing to the server's public
IPv4 address. Add an `AAAA` record only if IPv6 is configured on the server.

For a no-cost demo, an Oracle Cloud Always Free Ampere A1 VM currently provides enough
capacity for this complete stack. If no domain is available, a hostname containing the
public IP, such as `203-0-113-10.sslip.io`, resolves to that IP without registration.
Use the generated hostname as `STOCKHUB_DOMAIN`. A domain you control is preferable for
a long-lived deployment.

## 2. Install Docker

Install Docker Engine and the Compose plugin from Docker's official Ubuntu repository:

<https://docs.docker.com/engine/install/ubuntu/>

Verify the installation:

```bash
sudo docker run --rm hello-world
sudo docker compose version
```

## 3. Clone and configure StockHub

```bash
git clone https://github.com/syamdumpala/ai-stock-hub.git
cd ai-stock-hub
cp .env.production.example .env.production
chmod 600 .env.production
nano .env.production
```

Set at least:

- `STOCKHUB_DOMAIN` to the DNS hostname, without `https://`
- `ACME_EMAIL` to the certificate-administration email
- `POSTGRES_PASSWORD` to a unique URL-safe password
- `STOCKHUB_JWT_SECRET` to at least 32 random characters
- every `STOCKHUB_SEED_*` value to a unique demo credential
- `STOCKHUB_OPENAI_API_KEY` if OpenAI-backed features should be enabled

Generate secrets on the server:

```bash
openssl rand -hex 32
```

Never commit `.env.production`.

## 4. Validate and initialize the full stack

```bash
sudo docker compose \
  --env-file .env.production \
  -f compose.production.yaml \
  config --quiet

sudo docker compose \
  --env-file .env.production \
  -f compose.production.yaml \
  --profile bootstrap \
  run --rm bootstrap

sudo docker compose \
  --env-file .env.production \
  -f compose.production.yaml \
  up -d --build
```

Caddy obtains and renews the TLS certificate automatically after DNS points to the
server and ports 80/443 are reachable.

Check the deployment:

```bash
sudo docker compose \
  --env-file .env.production \
  -f compose.production.yaml \
  ps

sudo docker compose \
  --env-file .env.production \
  -f compose.production.yaml \
  logs --tail=100 migrate api web edge

curl -fsS "https://YOUR_DOMAIN/health/ready"

python scripts/verify_integrations.py \
  --require-public \
  --require-email \
  --require-openai
```

The application is then available at `https://YOUR_DOMAIN`.
Omit `--require-openai` only when deterministic/verified assistant mode is intentional.
The integration verifier authenticates to SMTP without sending a message and checks that
the configured OpenAI API key can access the selected model.

## 5. Initial data and request delivery

The `bootstrap` profile is an explicit one-time demo initializer. Its isolated container
uses staging mode because the seed intentionally refuses to run in production. The API,
worker, scheduler, and frontend continue to run with production validation enabled.
The seed is tenant-idempotent and will not overwrite an existing `stockhub` workspace.

Do not enable the bootstrap profile during normal `up` operations. Do not weaken the
production check or put seed passwords in Git.

Product requests are committed by the API immediately. Celery worker and beat must both
remain online so queued email notifications, low-stock sweeps, and the transactional
outbox are processed. The API also wakes the notification tasks immediately after product
requests, completed sales, and qualifying inventory changes; Celery beat remains the
scheduled retry and low-stock backup. The outbox publishes authorized Redis events to the
WebSocket endpoint, allowing the manager and administrator screens to refresh without
waiting for a manual reload.

For always-on approval and low-stock emails, configure SMTP in `.env.production` before
sharing the production URL:

- `STOCKHUB_NOTIFICATION_EMAIL_ENABLED=true`
- `STOCKHUB_NOTIFICATION_APPROVAL_EMAIL` set to the administrator mailbox
- `STOCKHUB_SMTP_HOST`, `STOCKHUB_SMTP_PORT`, `STOCKHUB_SMTP_USERNAME`,
  `STOCKHUB_SMTP_PASSWORD`, and `STOCKHUB_SMTP_FROM_EMAIL`

`compose.production.yaml` derives `STOCKHUB_PUBLIC_WEB_URL=https://YOUR_DOMAIN` from
`STOCKHUB_DOMAIN`, so approval links use the public HTTPS URL automatically.

Use a provider app password or SMTP-specific credential, not an ordinary mailbox
password. After deployment, confirm the queue processes with:

```bash
sudo docker compose \
  --env-file .env.production \
  -f compose.production.yaml \
  logs --tail=100 worker beat
```

## Updating

```bash
git pull --ff-only
sudo docker compose \
  --env-file .env.production \
  -f compose.production.yaml \
  up -d --build
```

The migration container applies new Alembic migrations before dependent services start.

## Backups and operations

- Take encrypted daily PostgreSQL backups and regularly test a restore.
- Back up the Caddy and PostgreSQL volumes or use provider volume snapshots.
- Monitor disk space, container health, and `/health/ready`.
- Review `docker compose logs` after every deployment.
- Apply operating-system and Docker security updates regularly.
