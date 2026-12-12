#!/bin/bash
# Deploy or update Evident on the API server (run as root, e.g. through SSM Run Command):
#   bash /opt/evident/deploy/deploy.sh [git-ref]        default ref: main
# Secrets come from SSM Parameter Store (/evident/*) into a root-only .env; never from the repo.
set -euo pipefail

REF="${1:-main}"
APP=/opt/evident
REPO=https://github.com/aadilsal/Evident.git
export AWS_DEFAULT_REGION="${AWS_DEFAULT_REGION:-ap-southeast-2}"
COMPOSE=(docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.prod.yml)

[ -d "$APP/.git" ] || git clone --quiet "$REPO" "$APP"
cd "$APP"
git fetch --quiet --tags origin
git checkout --quiet --force "$REF"
git reset --quiet --hard "origin/$REF" 2>/dev/null || true  # branches track origin; tags stay put
# Run the script as just checked out, not the copy bash started reading before the update.
[ -n "${EVIDENT_DEPLOY_REEXEC:-}" ] || EVIDENT_DEPLOY_REEXEC=1 exec bash "$APP/deploy/deploy.sh" "$REF"
echo "deploying $(git rev-parse --short HEAD) ($REF)"

umask 077
# The GitHub App key is several lines: it goes to a file below, never into .env.
aws ssm get-parameters-by-path --path /evident/ --with-decryption \
  --query "Parameters[?Name!='/evident/GITHUB_APP_PEM'].[Name,Value]" --output text |
  while IFS=$'\t' read -r name value; do printf '%s=%s\n' "${name##*/}" "$value"; done > .env.new
grep -q '^GROQ_API_KEY=' .env.new || echo 'EVIDENT_LLM=off' >> .env.new
mv .env.new .env

# GitHub App key (ADR-0012, docs/runbook/github-app.md): readable by the worker's user only.
mkdir -p secrets && chmod 711 secrets
if aws ssm get-parameter --name /evident/GITHUB_APP_PEM --with-decryption \
     --query Parameter.Value --output text > secrets/github-app.pem.new 2>/dev/null; then
  chown 10001 secrets/github-app.pem.new && chmod 400 secrets/github-app.pem.new
  mv secrets/github-app.pem.new secrets/github-app.pem
  echo 'EVIDENT_GITHUB_KEY_FILE=/run/secrets/github-app.pem' >> .env
else
  rm -f secrets/github-app.pem.new  # not registered yet: the App stays off
fi

"${COMPOSE[@]}" up -d --build --remove-orphans
docker image prune -f >/dev/null

# Nightly pg_dump to S3 (bucket evident-backups-<account>, 30-day expiry).
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
cat > /usr/local/bin/evident-backup <<EOF
#!/bin/bash
set -euo pipefail
cd $APP
${COMPOSE[*]} exec -T postgres pg_dump -U evident -Fc evident \
  | aws s3 cp - "s3://evident-backups-$ACCOUNT/pg/\$(date -u +%F).dump" --region $AWS_DEFAULT_REGION
EOF
chmod 700 /usr/local/bin/evident-backup
cat > /etc/systemd/system/evident-backup.service <<'EOF'
[Unit]
Description=Evident Postgres backup to S3
[Service]
Type=oneshot
ExecStart=/usr/local/bin/evident-backup
EOF
cat > /etc/systemd/system/evident-backup.timer <<'EOF'
[Unit]
Description=Nightly Evident backup
[Timer]
OnCalendar=*-*-* 03:15:00 UTC
Persistent=true
[Install]
WantedBy=timers.target
EOF
systemctl daemon-reload
systemctl enable --now evident-backup.timer >/dev/null

"${COMPOSE[@]}" ps --format 'table {{.Service}}\t{{.Status}}'
