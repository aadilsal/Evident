# The GitHub App

How the App is registered and switched on. Decisions: [ADR-0012](../adr/0012-github-app-first.md) (App, permissions, output) and [ADR-0013](../adr/0013-private-repos-on-the-single-server.md) (private code on the one server). Threat: [security.md T13](../security.md).

## What it does

1. GitHub sends `pull_request` (opened, synchronize, reopened, ready for review) to `POST /api/github/webhook`. Drafts and closed PRs are skipped.
2. The API checks the signature and queues one job per PR commit. Redeliveries of the same commit are dropped. One installation can queue at most `EVIDENT_PR_LIMIT_PER_HOUR` jobs an hour (default 60); past that, the webhook is answered and nothing is queued, and the API logs the installation ID.
3. The worker mints a token for that one repository, starts a check run, fetches the merge base and the head, and runs `evident diff` in a child process (LLM off, `EVIDENT_PR_TIMEOUT_S`, default 300 s).
4. The check run gets the finding as its title and the comment as its summary: `success` when the risk is LOW, otherwise `neutral`. Never `failure`.
5. A comment is posted, or the earlier one edited, only when there's something beyond the diff, an unknown or a review pointer. If an earlier comment's finding has gone, it's edited to say so.
6. With the comment, up to 5 short notes go on changed lines (none when everything the change reaches is already in the diff), in one review with event `COMMENT`: it never approves or requests changes. Earlier notes nobody replied to are deleted first; answered ones stay. If GitHub refuses the review (a line outside the diff), the notes are dropped and the check run and comment stand.

If it can't analyse the PR, the check run is `neutral` and its title says why, with the limit that was hit and its value. No comment or notes are posted.

Nothing is stored per installation, so uninstalling leaves nothing to delete.

## Register it

On GitHub: Settings → Developer settings → GitHub Apps → New GitHub App.

| Field | Value |
| --- | --- |
| Webhook URL | `https://api.<domain>/api/github/webhook` |
| Webhook secret | A long random string, also put in `.env` |
| Repository permissions | Contents: read · Pull requests: read and write · Checks: read and write · Metadata: read |
| Events | Pull request |
| Where it can be installed | Any account (public since 2026-12-31; at most `EVIDENT_PR_LIMIT_PER_HOUR` queued commits per installation) |

Then generate a private key (a `.pem` download).

## Switch it on

Secrets live in SSM Parameter Store (ap-southeast-2), like the others, as SecureString:

| Parameter | Value |
| --- | --- |
| `/evident/EVIDENT_GITHUB_APP_ID` | The App ID |
| `/evident/EVIDENT_GITHUB_WEBHOOK_SECRET` | The webhook secret |
| `/evident/GITHUB_APP_PEM` | The whole `.pem` file |

`deploy.sh` writes the first two into `.env`, and the key to `secrets/github-app.pem` (gitignored, owned by the worker's user, mode 400), mounted read-only into the worker at `/run/secrets`. Then redeploy ([deployment.md](deployment.md)), install the App on **this repository only**, open a PR, and check the delivery under the App's Advanced tab. Log every PR in the beta log (internal).

## Rotate or revoke

- **Key:** generate a new one, put it in `/evident/GITHUB_APP_PEM`, redeploy, then delete the old key on GitHub. The worker reads the file per job.
- **Secret:** change it on GitHub and in `.env`, then restart the API.
- **Off:** empty `EVIDENT_GITHUB_WEBHOOK_SECRET`. The route answers 404 and no job runs.
