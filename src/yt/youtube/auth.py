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
SCOPES = [READONLY]
CAPTION_SCOPES = [READONLY, FORCE_SSL]
REAUTH_MSG = "YouTube login expired or revoked. Run: yt auth youtube"
CAPTIONS_MSG = "Token lacks the captions scope. Run: yt auth youtube --captions"
MANUAL_REDIRECT = "http://localhost:8080/"


class AuthError(Exception):
    """Raised when we cannot get valid credentials; message is safe to print."""


def _save(creds: Credentials, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(creds.to_json())
    path.chmod(0o600)  # token is a secret: owner-only


def login(s: Settings, manual: bool = False, captions: bool = False) -> None:
    """Run the sign-in flow and save the token file (git-ignored)."""
    client_file = Path(s.google_oauth_client_file)
    if not client_file.is_file():
        raise AuthError(f"OAuth client file not found: {client_file}")
    flow = InstalledAppFlow.from_client_secrets_file(
        str(client_file), CAPTION_SCOPES if captions else SCOPES)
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


def get_credentials(s: Settings, captions: bool = False) -> Credentials:
    """Load the saved token, refresh it if needed, or raise AuthError with next steps."""
    path = Path(s.oauth_token_file)
    if not path.is_file():
        raise AuthError(f"No token file. {REAUTH_MSG}")
    granted = set(json.loads(path.read_text()).get("scopes") or [])
    if captions and FORCE_SSL not in granted:
        raise AuthError(CAPTIONS_MSG)
    creds = Credentials.from_authorized_user_file(str(path), CAPTION_SCOPES if captions else SCOPES)
    if not creds.valid:
        if not creds.refresh_token:
            raise AuthError(REAUTH_MSG)
        try:
            creds.refresh(Request())
        except RefreshError as exc:
            raise AuthError(REAUTH_MSG) from exc
        _save(creds, path)
    return creds
