# Unstable SMP AI Clipper

A GitHub Actions-powered AI editor for finding highlights in Unstable SMP Minecraft videos, transcribing them, selecting moments with Gemini, and rendering vertical 9:16 clips with captions.

## Setup

1. In **Settings → Secrets and variables → Actions**, add:
   - `GEMINI_API_KEY`: Google AI Studio API key.
   - `YOUTUBE_COOKIES`: optional Netscape cookies file content for videos that require authentication. Treat this as a password.
   - `YOUTUBE_TOKEN_JSON`: optional Google OAuth authorized-user JSON with a refresh token and YouTube upload scope. Required only for automatic YouTube uploads. Keep it private.
   - `UNSTABLE_CHANNEL_IDS`: optional comma-separated extra YouTube channel IDs.
2. Open **Settings → Pages**, select **Deploy from a branch**, branch `main`, folder `/docs`, then Save.
3. Open the dashboard: https://himaloyzazabar-oss.github.io/owkeokwkeowkeowkey6ytyt6yt6yt6y/
4. To launch from the dashboard, create a fine-grained GitHub token restricted to this repository with **Actions: Read and write**. Paste it into the dashboard; it is kept in session storage for that browser session.
5. Choose 1–5 Shorts per source video and whether to upload to YouTube. Uploads default to private.

## Dashboard controls

- **Shorts per video:** choose 1–5 highlights.
- **Upload to YouTube:** enable for a manual dashboard run. Requires `YOUTUBE_TOKEN_JSON`.
- **Visibility:** private, unlisted, or public.
- **Specific video URL:** optional; leave blank to scan creator channels.

## Scheduled automation

The hourly GitHub Actions scan runs automatically. To enable automatic YouTube uploads on scheduled runs, open **Settings → Secrets and variables → Actions → Variables** and add:

| Variable | Example | Purpose |
|---|---|---|
| `AUTO_UPLOAD_TO_YOUTUBE` | `true` | Enable YouTube uploads on hourly scheduled runs |
| `SHORTS_PER_VIDEO` | `3` | Shorts per source video (1–5) |
| `YOUTUBE_PRIVACY_STATUS` | `private` | `private`, `unlisted`, or `public` |

Set `AUTO_UPLOAD_TO_YOUTUBE` to `false` or remove it to disable scheduled uploads. The dashboard's upload toggle controls only the run you launch manually.

## How it works

- Hourly workflow checks creator RSS feeds for new uploads whose title contains “Unstable”.
- yt-dlp downloads the source; faster-whisper transcribes it on CPU.
- Gemini 2.5 Flash selects distinct 30–58 second moments.
- FFmpeg renders 1080×1920 clips with blurred background, centered gameplay, and burned-in subtitles.
- Gemini creates a title, description, and tags for each clip; these are saved as JSON metadata.
- If YouTube upload is enabled and OAuth is configured, the clipper uploads using the YouTube Data API.
- Processed video IDs are stored in `seen.json`; clips are attached to a numbered GitHub Release.

## Notes

- YouTube uploads require a valid OAuth refresh-token JSON secret. Browser cookies do not authorize uploads.
- YouTube API quotas and account restrictions may apply.
- Process only videos you own or have permission to download and edit; respect platform terms and creators' rights.
- GitHub-hosted runners have finite runtime and disk space. Long videos may exceed them.
- Review generated clips before publishing. Automated highlight selection can make mistakes.
- Never paste GitHub tokens, cookies, or OAuth credentials into chat or commit them to the repository.

## Generate YouTube upload credentials locally

The repository includes `setup_youtube_oauth.py`. It uses Google's official OAuth sign-in flow and saves an authorized-user JSON compatible with the `Credentials.from_authorized_user_info` call in `clipper.py`.

1. In Google Cloud Console, enable **YouTube Data API v3** and create an OAuth Client ID with application type **Desktop app**.
2. Download the OAuth client JSON to your computer, place it in the repository folder, and name it `client_secret.json`.
3. Install the helper libraries locally:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install google-auth-oauthlib google-auth
   ```
4. Run:
   ```bash
   python setup_youtube_oauth.py
   ```
   If your downloaded JSON has another name, pass it with `--client-secrets /path/to/file.json`.
5. A browser opens Google's real sign-in page. Choose the Google account that owns your YouTube channel and approve the YouTube upload permission.
6. The script creates `youtube_token.json` locally. Copy the complete contents of that file into GitHub → repository **Settings → Secrets and variables → Actions → New repository secret**, named `YOUTUBE_TOKEN_JSON`.

The script does not upload your credentials anywhere. The downloaded client JSON and generated token JSON are excluded by `.gitignore`. Never commit either file or share their contents in chat.

**Important:** Google OAuth apps left in External / Testing mode can issue refresh tokens that expire after seven days for these scopes. Review Google's publishing-status and verification requirements before relying on unattended scheduled uploads.

Uploads also need to be enabled in the dashboard or with the scheduled-upload repository variable. Keep visibility private while testing.
