#!/usr/bin/env python3
"""
Bloomberg Email Summarizer
Fetches Bloomberg articles from Gmail over the past 24 hours and summarizes them
using Claude. Designed to run daily via cron at 10pm.

Setup:
  1. pip install -r requirements.txt
  2. Place credentials.json from Google Cloud Console in this directory
  3. Set ANTHROPIC_API_KEY in .env or as an environment variable
  4. Run once manually to complete Gmail OAuth flow: python bloomberg_summarizer.py
  5. Install the cron job: bash setup_cron.sh
"""

import os
import base64
from datetime import datetime, timedelta
from pathlib import Path

from dotenv import load_dotenv
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from bs4 import BeautifulSoup
import anthropic

load_dotenv()

# Only read — no sending or modifying emails
SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]

CREDENTIALS_FILE = Path(__file__).parent / "credentials.json"
TOKEN_FILE = Path(__file__).parent / "token.json"
SUMMARIES_DIR = Path(__file__).parent / "summaries"
LOGS_DIR = Path(__file__).parent / "logs"


def authenticate_gmail():
    """Authenticate with Gmail API.

    Two modes:
    - GitHub Actions / headless: reads GMAIL_CLIENT_ID, GMAIL_CLIENT_SECRET,
      and GMAIL_REFRESH_TOKEN from environment variables.
    - Local first-run: uses credentials.json + token.json file flow.
      Run generate_gmail_token.py once to get the three env-var values above.
    """
    # --- Headless / CI mode (GitHub Actions) ---
    refresh_token = os.getenv("GMAIL_REFRESH_TOKEN")
    client_id = os.getenv("GMAIL_CLIENT_ID")
    client_secret = os.getenv("GMAIL_CLIENT_SECRET")

    if refresh_token and client_id and client_secret:
        creds = Credentials(
            token=None,
            refresh_token=refresh_token,
            token_uri="https://oauth2.googleapis.com/token",
            client_id=client_id,
            client_secret=client_secret,
            scopes=SCOPES,
        )
        creds.refresh(Request())
        return build("gmail", "v1", credentials=creds)

    # --- Local file-based mode ---
    creds = None
    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not CREDENTIALS_FILE.exists():
                raise FileNotFoundError(
                    "No Gmail credentials found.\n"
                    "Option A (recommended): run generate_gmail_token.py to get\n"
                    "  GMAIL_CLIENT_ID / GMAIL_CLIENT_SECRET / GMAIL_REFRESH_TOKEN\n"
                    "  and set them as environment variables or GitHub Secrets.\n"
                    "Option B: download credentials.json from Google Cloud Console\n"
                    "  and place it in this directory for the interactive OAuth flow."
                )
            flow = InstalledAppFlow.from_client_secrets_file(
                str(CREDENTIALS_FILE), SCOPES
            )
            creds = flow.run_local_server(port=0)

        TOKEN_FILE.write_text(creds.to_json())

    return build("gmail", "v1", credentials=creds)


def search_bloomberg_emails(service):
    """Search Gmail for Bloomberg emails from the past 24 hours."""
    query = "from:bloomberg newer_than:1d"
    results = (
        service.users()
        .messages()
        .list(userId="me", q=query, maxResults=50)
        .execute()
    )
    return results.get("messages", [])


def decode_body(data: str) -> str:
    """Decode base64url-encoded email body data."""
    return base64.urlsafe_b64decode(data + "==").decode("utf-8", errors="replace")


def extract_text_from_part(part: dict) -> str:
    """Recursively extract readable text from an email MIME part."""
    mime_type = part.get("mimeType", "")
    body_data = part.get("body", {}).get("data", "")
    sub_parts = part.get("parts", [])

    if mime_type == "text/plain" and body_data:
        return decode_body(body_data)

    if mime_type == "text/html" and body_data:
        html = decode_body(body_data)
        soup = BeautifulSoup(html, "html.parser")
        for tag in soup(["script", "style", "img", "a"]):
            tag.decompose()
        return soup.get_text(separator="\n", strip=True)

    # Prefer plain text from multipart, fall back to HTML
    plain, html_fallback = "", ""
    for sub in sub_parts:
        result = extract_text_from_part(sub)
        if sub.get("mimeType") == "text/plain" and result:
            plain = result
        elif sub.get("mimeType") == "text/html" and result:
            html_fallback = result
        elif result:
            plain = plain or result

    return plain or html_fallback


def fetch_email(service, msg_id: str) -> dict | None:
    """Fetch a single email and return its subject and body text."""
    msg = (
        service.users()
        .messages()
        .get(userId="me", id=msg_id, format="full")
        .execute()
    )
    payload = msg.get("payload", {})
    headers = payload.get("headers", [])

    subject = next(
        (h["value"] for h in headers if h["name"].lower() == "subject"),
        "(no subject)",
    )
    sender = next(
        (h["value"] for h in headers if h["name"].lower() == "from"),
        "",
    )

    body = extract_text_from_part(payload)

    # Skip emails with no extractable content
    if not body.strip():
        return None

    return {
        "subject": subject,
        "sender": sender,
        # Cap each email to keep the Claude context reasonable
        "body": body[:4000],
    }


def build_prompt(emails: list[dict]) -> str:
    """Build the summarization prompt from fetched emails."""
    sections = []
    for i, email in enumerate(emails, 1):
        sections.append(
            f"--- Email {i} ---\n"
            f"From: {email['sender']}\n"
            f"Subject: {email['subject']}\n\n"
            f"{email['body']}"
        )

    combined = "\n\n".join(sections)

    return (
        "I received the following Bloomberg newsletter emails in the past 24 hours. "
        "Please read through all of them and write a single, concise paragraph "
        "summarizing the most important news stories, market developments, and "
        "key insights covered. Prioritize significant market moves, major economic "
        "events, and breaking news. Skip promotional content or repeated boilerplate.\n\n"
        f"{combined}"
    )


def summarize_with_claude(emails: list[dict]) -> str:
    """Send emails to Claude Opus and return a one-paragraph summary."""
    client = anthropic.Anthropic()
    prompt = build_prompt(emails)

    with client.messages.stream(
        model="claude-opus-4-6",
        max_tokens=1024,
        thinking={"type": "adaptive"},
        messages=[{"role": "user", "content": prompt}],
    ) as stream:
        response = stream.get_final_message()

    for block in response.content:
        if block.type == "text":
            return block.text.strip()

    return "(No summary generated.)"


def save_summary(summary: str, date_str: str) -> Path:
    """Persist the summary to a dated text file."""
    SUMMARIES_DIR.mkdir(exist_ok=True)
    out_path = SUMMARIES_DIR / f"bloomberg_{date_str}.txt"
    out_path.write_text(
        f"Bloomberg Daily Summary — {date_str}\n"
        + "=" * 60
        + f"\n\n{summary}\n"
    )
    return out_path


def main():
    now = datetime.now()
    date_str = now.strftime("%Y-%m-%d")
    LOGS_DIR.mkdir(exist_ok=True)

    separator = "=" * 60
    print(f"\n{separator}")
    print(f"Bloomberg Summarizer  |  {now.strftime('%Y-%m-%d %H:%M')}")
    print(separator)

    # Step 1: Gmail auth
    print("\n[1/4] Authenticating with Gmail...")
    service = authenticate_gmail()
    print("      OK")

    # Step 2: Search emails
    print("[2/4] Searching for Bloomberg emails from the past 24 hours...")
    messages = search_bloomberg_emails(service)
    if not messages:
        print("      No Bloomberg emails found. Nothing to summarize.")
        return
    print(f"      Found {len(messages)} message(s).")

    # Step 3: Fetch content
    print("[3/4] Fetching email content...")
    emails = []
    for msg in messages:
        content = fetch_email(service, msg["id"])
        if content:
            emails.append(content)
            print(f"      + {content['subject'][:70]}")

    if not emails:
        print("      Could not extract content from any emails.")
        return

    # Step 4: Summarize
    print(f"[4/4] Summarizing {len(emails)} email(s) with Claude Opus...")
    summary = summarize_with_claude(emails)

    # Output
    print(f"\n{separator}")
    print("DAILY BLOOMBERG SUMMARY")
    print(separator)
    print(summary)
    print(separator)

    out_path = save_summary(summary, date_str)
    print(f"\nSummary saved to: {out_path}\n")


if __name__ == "__main__":
    main()
