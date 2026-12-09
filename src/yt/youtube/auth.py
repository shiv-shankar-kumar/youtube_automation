"""OAuth for the channel owner (desktop flow). Read-only scope only in M3."""
import json
from pathlib import Path

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

from yt.config import Settings

READONLY = "https://www.googleapis.com/auth/youtube.readonly"
# Only for captions.list / captions.download (see youtube/captions.py). Nothing else uses it.
FORCE_SSL = "https://www.googleapis.com/auth/youtube.force-ssl"
ANALYTICS = "https://www.googleapis.com/auth/yt-analytics.readonly"  # non-monetary reports
SCOPES = [READONLY]
CAPTION_SCOPES = [READONLY, FORCE_SSL]
EXIT_AUTH = 2  # exit code meaning "login expired": Airflow shows a re-authorise message
REAUTH_MSG = "YouTube login expired or revoked. Run: yt auth youtube"
ANALYTICS_MSG = "Token lacks the analytics scope. Run: yt auth youtube --analytics"
CAPTIONS_MSG = "Token lacks the captions scope. Run: yt auth youtube --captions"
MANUAL_REDIRECT = "http://localhost:8080/"


class AuthError(Exception):
    """Raised when we cannot get valid credentials; message is safe to print."""


def _save(creds: Credentials, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(creds.to_json())
    path.chmod(0o600)  # token is a secret: owner-only


def save_refreshed(creds: Credentials, path: Path) -> None:
    """After a refresh, update only the access token and expiry in the saved file.
    Rewriting the whole file would replace the granted scopes with the subset this job
    asked for (a readonly job would silently drop the analytics scope)."""
    data = json.loads(path.read_text())
    data["token"] = creds.token
    data["expiry"] = creds.expiry.isoformat() + "Z" if creds.expiry else None
    path.write_text(json.dumps(data))
    path.chmod(0o600)


def _granted_scopes(path: Path) -> set[str]:
    """Scopes in the saved token file (empty if there is no file yet)."""
    return set(json.loads(path.read_text()).get("scopes") or []) if path.is_file() else set()


def login(s: Settings, manual: bool = False, captions: bool = False,
          analytics: bool = False) -> None:
    """Run the sign-in flow and save the token file (git-ignored)."""
    client_file = Path(s.google_oauth_client_file)
    if not client_file.is_file():
        raise AuthError(f"OAuth client file not found: {client_file}")
    # Scopes only ever grow: keep what an earlier sign-in granted, add what was asked for now.
    wanted = set(SCOPES) | _granted_scopes(Path(s.oauth_token_file))
    if captions:
        wanted.add(FORCE_SSL)
    if analytics:
        wanted.add(ANALYTICS)
    flow = InstalledAppFlow.from_client_secrets_file(str(client_file), sorted(wanted))
    if manual:
        # WSL may not forward the redirect: user pastes the final URL from the browser bar.
        flow.redirect_uri = MANUAL_REDIRECT
        url, _ = flow.authorization_url(access_type="offline", prompt="consent")
        print(f"Open this URL in your browser and sign in:\n\n{url}\n")
        print("After approving, the browser shows a page that fails to load. That is expected.")
        reply = input("Paste the full URL from the browser address bar: ").strip()
        flow.fetch_token(authorization_response=reply)
    else:
        # Prints the URL itself; open_browser=False because WSL often cannot open one.
        flow.run_local_server(port=8080, open_browser=False, prompt="consent",
                              access_type="offline")
    _save(flow.credentials, Path(s.oauth_token_file))


def get_credentials(s: Settings, captions: bool = False, analytics: bool = False) -> Credentials:
    """Load the saved token, refresh it if needed, or raise AuthError with next steps."""
    path = Path(s.oauth_token_file)
    if not path.is_file():
        raise AuthError(f"No token file. {REAUTH_MSG}")
    granted = _granted_scopes(path)
    if captions and FORCE_SSL not in granted:
        raise AuthError(CAPTIONS_MSG)
    if analytics and ANALYTICS not in granted:
        raise AuthError(ANALYTICS_MSG)
    # Ask only for what this job needs (a subset of what was granted is fine).
    needed = SCOPES + ([FORCE_SSL] if captions else []) + ([ANALYTICS] if analytics else [])
    creds = Credentials.from_authorized_user_file(str(path), needed)
    if not creds.valid:
        if not creds.refresh_token:
            raise AuthError(REAUTH_MSG)
        try:
            creds.refresh(Request())
        except RefreshError as exc:
            raise AuthError(REAUTH_MSG) from exc
        save_refreshed(creds, path)
    return creds
