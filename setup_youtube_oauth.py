#!/usr/bin/env python3
"""Generate YOUTUBE_TOKEN_JSON locally with Google's official OAuth flow.

Run: python setup_youtube_oauth.py --client-secrets client_secret.json
"""
import argparse
import json
import os
import sys
from pathlib import Path

from google.auth.transport.requests import Request
from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]


def main():
    parser = argparse.ArgumentParser(description="Create YouTube upload credentials for GitHub Actions.")
    parser.add_argument("--client-secrets", default="client_secret.json",
                        help="Google Cloud OAuth Desktop client JSON (default: client_secret.json)")
    parser.add_argument("--output", default="youtube_token.json",
                        help="Output file (default: youtube_token.json)")
    args = parser.parse_args()

    client_file = Path(args.client_secrets).expanduser().resolve()
    output_file = Path(args.output).expanduser().resolve()
    if not client_file.is_file():
        print(f"OAuth client file not found: {client_file}", file=sys.stderr)
        return 1

    try:
        client_data = json.loads(client_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"Cannot read OAuth client JSON: {exc}", file=sys.stderr)
        return 1
    if "installed" not in client_data:
        print("This must be the Google OAuth Desktop app JSON (with an 'installed' section).", file=sys.stderr)
        return 1

    if output_file.exists():
        if input(f"{output_file} exists. Replace it? Type YES: ").strip() != "YES":
            print("Cancelled.")
            return 1

    try:
        flow = InstalledAppFlow.from_client_secrets_file(str(client_file), SCOPES)
        credentials = flow.run_local_server(
            host="localhost",
            port=0,
            open_browser=True,
            authorization_prompt_message="Open this Google authorization URL: {url}",
            success_message="YouTube authorization complete. Return to the terminal.",
            access_type="offline",
            prompt="consent",
        )
        if not credentials.refresh_token:
            print("Google did not return a refresh token. Revoke this app's access in your Google Account and try again.", file=sys.stderr)
            return 1
        if not credentials.valid:
            credentials.refresh(Request())

        # credentials.to_json() produces the authorized-user fields expected
        # by clipper.py: token, refresh_token, token_uri, client_id, client_secret.
        payload = json.loads(credentials.to_json())
        payload["scopes"] = SCOPES
        required = ("token", "refresh_token", "token_uri", "client_id", "client_secret")
        missing = [key for key in required if not payload.get(key)]
        if missing:
            print("Generated credentials are missing: " + ", ".join(missing), file=sys.stderr)
            return 1

        output_file.parent.mkdir(parents=True, exist_ok=True)
        output_file.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        try:
            os.chmod(output_file, 0o600)
        except OSError:
            pass

        print("\nSUCCESS — created your YouTube upload JSON locally:")
        print(output_file)
        print("\nNext: copy the COMPLETE file contents into GitHub repository secret YOUTUBE_TOKEN_JSON.")
        print("Never commit this file, upload it to an online converter, or send it to anyone.")
        return 0
    except Exception as exc:
        print(f"OAuth setup failed: {exc}", file=sys.stderr)
        print("Check that YouTube Data API v3 is enabled and that this is a Desktop OAuth client.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
