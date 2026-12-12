# The GitHub App

How the App is registered and switched on. Decisions: [ADR-0012](../adr/0012-github-app-first.md) (App, permissions, output) and [ADR-0013](../adr/0013-private-repos-on-the-single-server.md) (private code on the one server). Threat: [security.md T13](../security.md).

## What it does

1. GitHub sends `pull_request` (opened, synchronize, reopened, ready for review) to `POST /api/github/webhook`. Drafts and closed PRs are skipped.
2. The API checks the signature and queues one job per PR commit. Redeliveries of the same commit are dropped.
3. The worker mints a token for that one repository, starts a check run, fetches the merge base and the head, and runs `evident diff` in a child process (LLM off, `EVIDENT_PR_TIMEOUT_S`, default 300 s).
4. The check run gets the finding as its title and the comment as its summary: `success` when the risk is LOW, otherwise `neutral`. Never `failure`.
5. A comment is posted, or the earlier one edited, only when there's something beyond the diff, an unknown or a review pointer. If an earlier comment's finding has gone, it's edited to say so.

Nothing is stored per installation, so uninstalling leaves nothing to delete.

## Register it

On GitHub: Settings → Developer settings → GitHub Apps → New GitHub App.

| Field | Value |
| --- | --- |
| Webhook URL | `https://api.<domain>/api/github/webhook` |
| Webhook secret | A long random string, also put in `.env` |
| Repository permissions | Contents: read · Pull requests: read and write · Checks: read and write · Metadata: read |
| Events | Pull request |
| Where it can be installed | Only on this account, for the private beta |

Then generate a private key (a `.pem` download).

## Switch it on

On the server:

1. Put the key at `secrets/github-app.pem` in the checkout, readable by the deploy user only (`chmod 600`). It's gitignored.
2. Mount it into the worker with a compose override:
   ```yaml
   services:
     worker:
       volumes: ['../secrets/github-app.pem:/run/secrets/github-app.pem:ro']
   ```
3. In `.env`: `EVIDENT_GITHUB_APP_ID`, `EVIDENT_GITHUB_WEBHOOK_SECRET`, and `EVIDENT_GITHUB_KEY_FILE=/run/secrets/github-app.pem`.
4. Redeploy ([deployment.md](deployment.md)), install the App on one of our repositories, open a PR, and check the delivery under the App's Advanced tab.

## Rotate or revoke

- **Key:** generate a new one, replace the file, delete the old key on GitHub. The worker reads it per job, so no restart.
- **Secret:** change it on GitHub and in `.env`, then restart the API.
- **Off:** empty `EVIDENT_GITHUB_WEBHOOK_SECRET`. The route answers 404 and no job runs.
