"""Read-only Gmail access: log in once, search, and fetch message bodies."""
import base64
import os
from datetime import datetime, timezone

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]  # read-only on purpose


def get_service(credentials_file="credentials.json", token_file="token.json"):
    # Imported here so the rest of the project (and tests) work without Google libraries.
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    creds = None
    if os.path.exists(token_file):
        creds = Credentials.from_authorized_user_file(token_file, SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(credentials_file, SCOPES)
            creds = flow.run_local_server(port=0)  # opens your browser once
        with open(token_file, "w") as f:
            f.write(creds.to_json())
    return build("gmail", "v1", credentials=creds)


def list_message_ids(service, query):
    """All message IDs matching a Gmail search query (handles paging)."""
    ids, token = [], None
    while True:
        resp = service.users().messages().list(
            userId="me", q=query, pageToken=token, maxResults=100).execute()
        ids += [m["id"] for m in resp.get("messages", [])]
        token = resp.get("nextPageToken")
        if not token:
            return ids


def _decode(data: str) -> str:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", "replace")


def _find_part(payload, mime):
    """Depth-first search through the MIME tree for a part of the given type."""
    if payload.get("mimeType") == mime and payload.get("body", {}).get("data"):
        return _decode(payload["body"]["data"])
    for part in payload.get("parts") or []:
        found = _find_part(part, mime)
        if found:
            return found
    return None


def get_message(service, msg_id):
    msg = service.users().messages().get(userId="me", id=msg_id, format="full").execute()
    payload = msg["payload"]
    headers = {h["name"].lower(): h["value"] for h in payload.get("headers", [])}
    received = datetime.fromtimestamp(int(msg["internalDate"]) / 1000, tz=timezone.utc)
    return {
        "id": msg_id,
        "subject": headers.get("subject", ""),
        "from": headers.get("from", ""),
        "received_at": received.isoformat(),
        "plain": _find_part(payload, "text/plain"),
        "html": _find_part(payload, "text/html"),
    }
