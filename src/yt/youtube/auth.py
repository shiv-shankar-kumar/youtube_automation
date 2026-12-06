"""OAuth for the channel owner (desktop flow). Read-only scope only in M3."""
from pathlib import Path

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

from yt.config import Settings

# Read-only. The captions scope (youtube.force-ssl) is added in M4, not before.
SCOPES = ["https://www.googleapis.com/auth/youtube.readonly"]
REAUTH_MSG = "YouTube login expired or revoked. Run: yt auth youtube"
MANUAL_REDIRECT = "http://localhost:8080/"


class AuthError(Exception):
    """Raised when we cannot get valid credentials; message is safe to print."""


def _save(creds: Credentials, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(creds.to_json())
    path.chmod(0o600)  # token is a secret: owner-only


def login(s: Settings, manual: bool = False) -> None:
    """Run the sign-in flow and save the token file (git-ignored)."""
    client_file = Path(s.google_oauth_client_file)
    if not client_file.is_file():
        raise AuthError(f"OAuth client file not found: {client_file}")
    flow = InstalledAppFlow.from_client_secrets_file(str(client_file), SCOPES)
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


def get_credentials(s: Settings) -> Credentials:
    """Load the saved token, refresh it if needed, or raise AuthError with next steps."""
    path = Path(s.oauth_token_file)
    if not path.is_file():
        raise AuthError(f"No token file. {REAUTH_MSG}")
    creds = Credentials.from_authorized_user_file(str(path), SCOPES)
    if not creds.valid:
        if not creds.refresh_token:
            raise AuthError(REAUTH_MSG)
        try:
            creds.refresh(Request())
        except RefreshError as exc:
            raise AuthError(REAUTH_MSG) from exc
        _save(creds, path)
    return creds
