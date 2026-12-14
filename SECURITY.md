# Security Policy

## Reporting a vulnerability

Please report it privately: open the repository's **Security** tab and choose **Report a vulnerability**
(https://github.com/lucas-saldanha-werneck/sync-curated-content/security/advisories/new). Please do not open a public
issue for a security problem.

## Supported versions

Only the latest release is supported. Fixes go into a new release.

## What sync-curated-content accesses

- **The skill** (on your computer) runs `ssh` to the host in `~/.config/sync-curated-content/remote.env` and, there,
  `docker exec` / `docker compose` on the service's container. It refuses arguments with characters other than
  letters, digits and `._:-`. It reads no secrets.
- **The service** (on your server) reads its secrets from `$SCC_HOME/.env` (mounted read-only). It calls Raindrop
  (read items, set its own state tags and a note suffix), Dropbox through rclone (read the vault, write under
  `raw/curated/` and to wiki pages with a revision check), Groq (audio transcription), Claude Code (distillation) and,
  if you set them, Apify, Jina, Firecrawl and UptimeRobot.
- Fetching third-party pages runs as a separate user that gets only the key it needs; Claude runs as another user
  that only sees a copy of the pages it may change and treats the saved content as data, not instructions. The
  container drops all capabilities except the user switch, is read-only, and `host/docker-user-egress.sh` blocks
  its traffic to private, link-local and CGNAT addresses and to the host itself.
- `deploy.sh` runs as root on the server: it installs a cron line, firewall rules for the container's subnet and the
  container itself. Read it before you run it.
