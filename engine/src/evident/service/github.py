"""The GitHub App's side of GitHub (ADR-0012): app JWT, installation tokens, webhook signatures,
and the few REST calls the App makes. Tokens live in memory for one job and are never logged."""

from __future__ import annotations

import hashlib
import hmac
import logging
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import httpx

from evident.service.notes import Inline

API = "https://api.github.com"
TIMEOUT_S = 20
MARKER = "<!-- evident:pr-comment -->"  # finds our sticky comment again
INLINE_MARKER = "<!-- evident:inline -->"  # finds our notes on changed lines again
MAX_NOTES = 5  # a few notes help a reviewer; more would bury their own
# What a job's token may do, whatever the installation allows (ADR-0012).
JOB_PERMISSIONS = {"contents": "read", "checks": "write", "pull_requests": "write"}
CHECK_NAME = "Evident"

JSON = dict[str, Any]
log = logging.getLogger(__name__)


def verify_signature(secret: str, body: bytes, header: str | None) -> bool:
    """`X-Hub-Signature-256`, compared in constant time."""
    if not secret or not header or not header.startswith("sha256="):
        return False
    want = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(want, header.removeprefix("sha256="))


def app_jwt(app_id: str, private_key: str, now: int | None = None) -> str:
    """A ten-minute app token, backdated a minute for clock drift (GitHub's own advice)."""
    import jwt

    at = int(now if now is not None else time.time())
    payload = {"iat": at - 60, "exp": at + 540, "iss": app_id}
    return str(jwt.encode(payload, private_key, algorithm="RS256"))


@dataclass
class GitHub:
    """REST calls with one token. `client` is injectable for tests."""

    token: str
    client: httpx.Client | None = None

    def _http(self) -> httpx.Client:
        if self.client is None:
            self.client = httpx.Client(base_url=API, timeout=TIMEOUT_S)
        return self.client

    def _call(self, method: str, path: str, body: JSON | None = None) -> Any:
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "evident-app",
        }
        res = self._http().request(method, path, json=body, headers=headers)
        if res.status_code >= 400:
            # The body may echo request details; the status and path are enough to act on.
            raise GitHubError(f"GitHub {method} {path.split('?')[0]}: {res.status_code}")
        return res.json() if res.content else None

    # --- as the app --------------------------------------------------------------------------

    def installation_token(self, installation_id: int, repo: str) -> str:
        """A token for one repository with the job's permissions only."""
        out = self._call(
            "POST",
            f"/app/installations/{installation_id}/access_tokens",
            {"repositories": [repo], "permissions": JOB_PERMISSIONS},
        )
        return str(out["token"])

    # --- as the installation -----------------------------------------------------------------

    def tree_bytes(self, owner: str, repo: str, commit: str) -> int:
        """The size of a commit's files, without history. Very large trees come back cut short,
        so then it's a lower bound; the file limit answers for those."""
        out = self._call("GET", f"/repos/{owner}/{repo}/git/trees/{commit}?recursive=1")
        return sum(int(e.get("size", 0)) for e in out["tree"] if e["type"] == "blob")

    def merge_base(self, owner: str, repo: str, base: str, head: str) -> str:
        """What the PR's diff is taken against: GitHub shows base...head."""
        out = self._call("GET", f"/repos/{owner}/{repo}/compare/{base}...{head}?per_page=1")
        return str(out["merge_base_commit"]["sha"])

    def start_check(self, owner: str, repo: str, head: str) -> int:
        out = self._call(
            "POST",
            f"/repos/{owner}/{repo}/check-runs",
            {"name": CHECK_NAME, "head_sha": head, "status": "in_progress"},
        )
        return int(out["id"])

    def finish_check(
        self, owner: str, repo: str, check_id: int, conclusion: str, title: str, summary: str
    ) -> None:
        if conclusion not in ("success", "neutral"):  # never blocks a merge (ADR-0012)
            raise ValueError(conclusion)
        self._call(
            "PATCH",
            f"/repos/{owner}/{repo}/check-runs/{check_id}",
            {
                "status": "completed",
                "conclusion": conclusion,
                "output": {"title": title[:250], "summary": summary[:60000]},
            },
        )

    def our_comment(self, owner: str, repo: str, number: int) -> int | None:
        """The sticky comment's id, if one was posted. Bot comments come early, so 100 is plenty
        for most PRs; later pages are read too."""
        for page in range(1, 11):
            batch = self._call(
                "GET",
                f"/repos/{owner}/{repo}/issues/{number}/comments?per_page=100&page={page}",
            )
            for c in batch or []:
                if MARKER in str(c.get("body", "")) and c.get("performed_via_github_app"):
                    return int(c["id"])
            if len(batch or []) < 100:
                return None
        return None

    def put_comment(self, owner: str, repo: str, number: int, body: str) -> None:
        """Create the sticky comment, or edit it in place."""
        text = f"{MARKER}\n{body}"
        found = self.our_comment(owner, repo, number)
        if found is None:
            self._call("POST", f"/repos/{owner}/{repo}/issues/{number}/comments", {"body": text})
        else:
            self._call("PATCH", f"/repos/{owner}/{repo}/issues/comments/{found}", {"body": text})

    def _review_comments(self, owner: str, repo: str, number: int) -> list[JSON]:
        out: list[JSON] = []
        for page in range(1, 11):
            batch = self._call(
                "GET", f"/repos/{owner}/{repo}/pulls/{number}/comments?per_page=100&page={page}"
            )
            out.extend(batch or [])
            if len(batch or []) < 100:
                break
        return out

    def put_review(
        self, owner: str, repo: str, number: int, head: str, notes: Sequence[Inline]
    ) -> None:
        """Replace Evident's earlier notes with these, as one review that only comments: it never
        approves or requests changes. A note someone replied to stays, with its conversation."""
        fresh = [
            {"path": n.path, "line": n.line, "side": "RIGHT", "body": f"{INLINE_MARKER}\n{n.body}"}
            for n in notes
        ][:MAX_NOTES]
        wanted = {(f["path"], f["line"], f["body"]) for f in fresh}
        old = self._review_comments(owner, repo, number)
        replied = {c.get("in_reply_to_id") for c in old if c.get("in_reply_to_id")}
        kept: set[tuple[str, int, str]] = set()
        for c in old:
            ours = c.get("performed_via_github_app") or (c.get("user") or {}).get("type") == "Bot"
            if not (ours and INLINE_MARKER in str(c.get("body", ""))):
                continue
            key = (str(c.get("path")), int(c.get("line") or 0), str(c.get("body")))
            if c["id"] in replied or key in wanted:  # unchanged notes stay: no new notification
                kept.add(key)
            else:
                self._call("DELETE", f"/repos/{owner}/{repo}/pulls/comments/{c['id']}")
        fresh = [f for f in fresh if (f["path"], f["line"], f["body"]) not in kept]
        if not fresh:
            return
        n = len(fresh)
        summary = (
            f"Evident left {n} note{'' if n == 1 else 's'} on the changed lines. "
            "The comment on this pull request has the full analysis."
        )
        try:
            self._call(
                "POST",
                f"/repos/{owner}/{repo}/pulls/{number}/reviews",
                {
                    "commit_id": head,
                    "event": "COMMENT",  # never APPROVE or REQUEST_CHANGES
                    "body": f"{INLINE_MARKER}\n{summary}",
                    "comments": fresh,
                },
            )
        except GitHubError as exc:  # e.g. 422: a line isn't in the diff
            log.warning("inline notes dropped: %s", exc)


class GitHubError(RuntimeError):
    pass
