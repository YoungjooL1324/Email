#!/usr/bin/env python3
"""
One-time Gmail OAuth token generator.

Run this script once (from any machine that has a browser, OR from this
cloud environment — it will print a URL for you to open). It prints the
three values you need to add as GitHub Secrets:

  GMAIL_CLIENT_ID
  GMAIL_CLIENT_SECRET
  GMAIL_REFRESH_TOKEN

Usage:
  pip install google-auth-oauthlib
  python generate_gmail_token.py

Prerequisites:
  1. Go to https://console.cloud.google.com
  2. Create a project (or pick an existing one)
  3. Enable the Gmail API:
       APIs & Services → Library → search "Gmail API" → Enable
  4. Create OAuth 2.0 credentials:
       APIs & Services → Credentials → Create Credentials → OAuth client ID
       Application type: Desktop app  →  Create
  5. Click the download icon next to your new credential
  6. Save the downloaded file as credentials.json in this directory
"""

import json
import sys
from pathlib import Path

try:
    from google_auth_oauthlib.flow import InstalledAppFlow
except ImportError:
    print("Install the dependency first:  pip install google-auth-oauthlib")
    sys.exit(1)

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]
CREDENTIALS_FILE = Path(__file__).parent / "credentials.json"


def main():
    if not CREDENTIALS_FILE.exists():
        print(
            "ERROR: credentials.json not found in this directory.\n"
            "Follow the steps in this script's docstring to download it."
        )
        sys.exit(1)

    flow = InstalledAppFlow.from_client_secrets_file(
        str(CREDENTIALS_FILE), SCOPES,
        # redirect_uri is set to OOB so this works without a local web server
        redirect_uri="urn:ietf:wg:oauth:2.0:oob",
    )

    # Generate the authorization URL manually (works headlessly)
    auth_url, _ = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",  # Forces refresh_token to be returned
    )

    print("\n" + "=" * 60)
    print("STEP 1 — Open this URL in your browser:")
    print("=" * 60)
    print(f"\n{auth_url}\n")
    print("=" * 60)
    print("STEP 2 — Sign in, grant access, then paste the code below.")
    print("=" * 60 + "\n")

    auth_code = input("Paste the authorization code here: ").strip()

    flow.fetch_token(code=auth_code)
    creds = flow.credentials

    # Read client_id and client_secret from the credentials file
    raw = json.loads(CREDENTIALS_FILE.read_text())
    client_data = raw.get("installed") or raw.get("web") or {}

    client_id = client_data.get("client_id", creds.client_id)
    client_secret = client_data.get("client_secret", creds.client_secret)
    refresh_token = creds.refresh_token

    if not refresh_token:
        print(
            "\nERROR: No refresh_token returned. "
            "Go to https://myaccount.google.com/permissions, revoke access "
            "for this app, then run this script again."
        )
        sys.exit(1)

    print("\n" + "=" * 60)
    print("SUCCESS! Add these three values as GitHub Secrets.")
    print(
        "Go to:  https://github.com/<your-repo>/settings/secrets/actions"
    )
    print("=" * 60)
    print(f"\nGMAIL_CLIENT_ID\n  {client_id}\n")
    print(f"GMAIL_CLIENT_SECRET\n  {client_secret}\n")
    print(f"GMAIL_REFRESH_TOKEN\n  {refresh_token}\n")
    print("=" * 60)
    print(
        "\nAlso add your Anthropic key as a fourth secret:\n"
        "  ANTHROPIC_API_KEY   <your key from console.anthropic.com>\n"
    )


if __name__ == "__main__":
    main()
