# Unstable SMP AI Clipper

A GitHub Actions-powered tool that finds highlight moments in Unstable SMP Minecraft videos, transcribes them, selects moments with Gemini, and renders vertical 9:16 clips with captions.

## Setup
1. In **Settings → Secrets and variables → Actions**, add:
   - `GEMINI_API_KEY`: Google AI Studio API key.
   - `UNSTABLE_CHANNEL_IDS`: comma-separated YouTube channel IDs (usually start with UC). Used by hourly automatic discovery.
   - `YOUTUBE_COOKIES`: optional Netscape cookies file content for videos that require authentication. Treat as a password.
2. In **Settings → Pages**, select **Deploy from a branch**, branch `main`, folder `/docs`, then Save.
3. Open **Actions → Unstable SMP AI Clipper → Run workflow**. Optionally enter a public YouTube URL to process one video manually.
4. Generated MP4/SRT files are published as GitHub Release assets.

## Dashboard
Once Pages is enabled:
https://himaloyzazabar-oss.github.io/owkeokwkeowkeowkey6ytyt6yt6yt6y/

The dashboard lists releases. To dispatch a workflow from the dashboard, use a fine-grained GitHub token restricted to this repository with **Actions: Read and write** and **Contents: Read**. The token is stored only in that browser's local storage. Never paste tokens into chat or commit them.

## How it works
- Hourly workflow checks channel RSS feeds for new uploads whose title contains “Unstable”.
- yt-dlp downloads the source; faster-whisper transcribes it on CPU.
- Gemini 2.5 Flash selects distinct 30–58 second moments.
- FFmpeg renders 1080×1920 clips with blurred background, centered gameplay, and burned-in subtitles.
- Processed video IDs are stored in `seen.json`; clips are attached to a numbered GitHub Release.

## Notes
- Process only videos you own or have permission to download and edit; respect platform terms and creators' rights.
- GitHub-hosted runners have finite runtime and disk space. Long videos may exceed them.
- First run downloads the Whisper model and can take longer.
- Review generated clips before publishing. Automated highlight selection can make mistakes.
- Secrets are not included in this repository.
