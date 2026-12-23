from urllib.parse import urlencode

import httpx

from apps.github import sync
from apps.github.client import GitHubClient

from ..errors import IntegrationError
from .base import TIMEOUT, Account, OAuthProvider, Permission, SyncStep, Tokens, register


@register
class GitHubProvider(OAuthProvider):
    key = "github"
    name = "GitHub"
    description = "Repositories, commits, pull requests, issues, stars and the contribution calendar."
    client_id_setting = "GITHUB_CLIENT_ID"
    client_secret_setting = "GITHUB_CLIENT_SECRET"  # noqa: S105 - setting name
    permissions = (
        Permission(
            "profile",
            "Public profile and activity",
            "Your profile, public repositories and contribution calendar.",
            ("read:user",),
            required=True,
        ),
        Permission(
            "private_repos",
            "Private repositories",
            "GitHub has no read-only scope for private repositories: this grants write access too. "
            "MyLife OS only reads.",
            ("repo",),
        ),
    )

    def authorize_url(self, state, challenge, permissions, account=""):
        return "https://github.com/login/oauth/authorize?" + urlencode(
            {
                "client_id": self.client_id,
                "redirect_uri": self.redirect_uri,
                "scope": " ".join(self.scopes_for(permissions)),
                "state": state,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                # Otherwise GitHub silently reuses the account that is signed in.
                **({"login": account} if account else {"prompt": "select_account"}),
            }
        )

    def exchange_code(self, code, verifier):
        try:
            response = httpx.post(
                "https://github.com/login/oauth/access_token",
                data={
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                    "code": code,
                    "redirect_uri": self.redirect_uri,
                    "code_verifier": verifier,
                },
                headers={"Accept": "application/json"},
                timeout=TIMEOUT,
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise IntegrationError("GitHub could not be reached.") from exc
        data = response.json()
        if "access_token" not in data:
            raise IntegrationError(data.get("error_description", "GitHub refused the authorization."))
        return Tokens(data["access_token"], scopes=[s for s in data.get("scope", "").split(",") if s])

    def client(self, connection) -> GitHubClient:
        return GitHubClient(self.access_token(connection))

    def fetch_account(self, connection):
        profile = self.client(connection).get("/user")
        return Account(str(profile["id"]), profile["login"], profile["html_url"])

    def granted_permissions(self, connection):
        # "user" implies "read:user", and GitHub may report either.
        granted = super().granted_permissions(connection)
        return granted if "profile" in granted else ["profile", *granted]

    def steps(self, connection):
        client = self.client(connection)
        return [
            SyncStep("profile", lambda c: sync.sync_profile(c, client)),
            SyncStep("repositories", lambda c: sync.sync_repositories(c, client)),
            SyncStep("contributions", lambda c: sync.sync_contributions(c, client)),
            SyncStep("commits", lambda c: sync.sync_commits(c, client)),
            SyncStep("pull_requests", lambda c: sync.sync_work_items(c, client, "pull_request")),
            SyncStep("issues", lambda c: sync.sync_work_items(c, client, "issue")),
            SyncStep("stars", lambda c: sync.sync_stars(c, client)),
        ]

    def revoke(self, connection):
        response = httpx.request(
            "DELETE",
            f"https://api.github.com/applications/{self.client_id}/grant",
            auth=(self.client_id, self.client_secret),
            json={"access_token": connection.access_token},
            timeout=TIMEOUT,
        )
        if response.status_code not in (204, 404, 422):
            raise IntegrationError(f"GitHub answered {response.status_code}.")

    def delete_data(self, connection):
        sync.delete_collected(connection)
