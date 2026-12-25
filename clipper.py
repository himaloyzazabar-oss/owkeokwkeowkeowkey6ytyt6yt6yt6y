#!/usr/bin/env python3
"""Discover Unstable SMP videos, find highlights with Gemini, and render vertical clips."""
import json, logging, os, re, subprocess, sys
from pathlib import Path
import feedparser
import yt_dlp
from faster_whisper import WhisperModel
from google import genai
from google.genai import types
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "clips"
SEEN = ROOT / "seen.json"
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("clipper")

def cmd(args):
    log.info("Running: %s", " ".join(map(str, args[:7])))
    subprocess.run(list(map(str, args)), check=True)

def seen_ids():
    return set(json.loads(SEEN.read_text())) if SEEN.exists() else set()

# Official Unstable SMP creator channels. Channel IDs are permanent; handles can change.
KNOWN_CHANNEL_IDS = [
    "UCPLMPHT-d8GZOqL_AHJFdQQ",  # ParrotX2
    "UCvYPobTo42NM36X7VC4dLhA",  # FlameFrags
    "UCkzzNLnuM-VsATWC53ehwOQ",  # Wemmbu
]
SPOKE_CHANNEL_URL = "https://www.youtube.com/@Spokeishere/videos"

def resolve_channel_id(url):
    """Resolve a public YouTube handle to its permanent UC channel ID."""
    try:
        opts = {"quiet": True, "no_warnings": True, "extract_flat": True, "skip_download": True}
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
        channel_id = info.get("channel_id") or info.get("id")
        if channel_id and str(channel_id).startswith("UC"):
            return str(channel_id)
    except Exception as exc:
        log.warning("Could not resolve creator channel %s: %s", url, exc)
    return None

def candidates(seen):
    manual = os.getenv("MANUAL_URL", "").strip()
    if manual:
        return [{"id": "manual-" + str(abs(hash(manual))), "title": "Manual video", "url": manual}]

    # Use the verified IDs by default, then resolve Spoke's official handle at runtime.
    ids = list(KNOWN_CHANNEL_IDS)
    spoke_id = resolve_channel_id(SPOKE_CHANNEL_URL)
    if spoke_id:
        ids.append(spoke_id)
    # Optional extra channel IDs can be supplied through a repository secret.
    ids.extend(x.strip() for x in os.getenv("UNSTABLE_CHANNEL_IDS", "").split(",") if x.strip())
    ids = list(dict.fromkeys(ids))

    found = {}
    for channel in ids:
        feed = feedparser.parse("https://www.youtube.com/feeds/videos.xml?channel_id=" + channel)
        for entry in feed.entries[:15]:
            vid = str(entry.get("yt_videoid", ""))
            title = str(entry.get("title", ""))
            link = str(entry.get("link", ""))
            if vid and vid not in seen and link and "unstable" in title.casefold():
                found.setdefault(vid, {"id": vid, "title": title, "url": link})
    return list(found.values())

def download(url, folder):
    folder.mkdir(parents=True, exist_ok=True)
    args = [sys.executable, "-m", "yt_dlp", "--no-playlist", "-f",
            "bv*[height<=1080]+ba/b[height<=1080]/b", "--merge-output-format", "mp4",
            "-o", str(folder / "%(id)s.%(ext)s"), "--no-warnings"]
    cookies = os.getenv("YOUTUBE_COOKIES", "").strip()
    if cookies:
        cookie_path = ROOT / "cookies.txt"
        cookie_path.write_text(cookies + "\n")
        cookie_path.chmod(0o600)
        args += ["--cookies", str(cookie_path)]
    cmd(args + [url])
    files = [p for p in folder.iterdir() if p.suffix.lower() in (".mp4", ".mkv", ".webm", ".mov")]
    if not files:
        raise RuntimeError("yt-dlp produced no video")
    return max(files, key=lambda p: p.stat().st_mtime)

def duration(video):
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=noprint_wrappers=1:nokey=1", str(video)],
                       capture_output=True, text=True, check=True)
    return float(p.stdout.strip())

def transcribe(video):
    log.info("Loading Whisper base model on CPU")
    model = WhisperModel("base", device="cpu", compute_type="int8")
    segments, _ = model.transcribe(str(video), word_timestamps=True, vad_filter=True)
    words, transcript = [], []
    for seg in segments:
        transcript.append(f"[{seg.start:.2f}-{seg.end:.2f}] {seg.text.strip()}")
        for w in (seg.words or []):
            token = (w.word or "").strip()
            if token:
                words.append({"start": float(w.start), "end": float(w.end), "text": token})
    return words, "\n".join(transcript)

def pick(transcript, length, max_shorts=5):
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("Add GEMINI_API_KEY in repository Actions secrets")
    client = genai.Client(api_key=key)
    prompt = f"""Select up to {max_shorts} distinct exciting Minecraft SMP Shorts moments (PvP, clutch,
trap, betrayal, surprise, funny). Each must be 30-58 seconds and within the video.
Use transcript timestamps and include lead-in/payoff. Return only JSON array:
[{{"start":12.3,"end":48.2,"title":"Short title"}}]
Duration={length:.2f}s
Transcript:
{transcript[:85000]}"""
    response = client.models.generate_content(
        model="gemini-2.5-flash", contents=prompt,
        config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.3))
    data = json.loads(response.text or "[]")
    valid = []
    for item in data if isinstance(data, list) else []:
        try:
            s, e = float(item["start"]), float(item["end"])
            title = re.sub(r"[^\w -]", "", str(item.get("title", "Minecraft highlight"))).strip()
            if 0 <= s < e <= length and 30 <= e-s <= 58:
                valid.append({"start": s, "end": e, "title": title[:60] or "Minecraft highlight"})
        except (KeyError, TypeError, ValueError):
            continue
    valid.sort(key=lambda x: x["start"])
    chosen = []
    for m in valid:
        if all(m["end"] <= old["start"] or m["start"] >= old["end"] for old in chosen):
            chosen.append(m)
        if len(chosen) >= max(1, min(5, int(max_shorts))):
            break
    return chosen

def make_metadata(moment, transcript, source_title):
    """Generate YouTube-ready title, description, and tags for one clip."""
    client = genai.Client(api_key=os.getenv("GEMINI_API_KEY", "").strip())
    prompt = f"""Create YouTube Shorts metadata for this Minecraft Unstable SMP highlight.
Return ONLY JSON with keys: title (max 90 characters, compelling but accurate),
description (2-4 concise sentences, include #Shorts and relevant hashtags),
tags (array of 8-15 short search tags).
Do not invent events or claim anything not supported by the transcript.
Source video title: {source_title}
Moment title: {moment.get('title', '')}
Transcript excerpt:
{transcript[:12000]}"""
    response = client.models.generate_content(
        model="gemini-2.5-flash", contents=prompt,
        config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.4))
    data = json.loads(response.text or "{}")
    title = re.sub(r"[\r\n]+", " ", str(data.get("title") or moment.get("title") or "Minecraft Unstable SMP #Shorts")).strip()[:100]
    description = str(data.get("description") or "#Shorts #Minecraft #UnstableSMP").strip()[:4900]
    tags = [str(t).strip()[:30] for t in data.get("tags", []) if str(t).strip()][:15]
    return {"title": title, "description": description, "tags": tags, "categoryId": "20"}


def upload_to_youtube(video_path, metadata):
    """Upload privately using a pre-authorized OAuth refresh-token JSON secret."""
    if os.getenv("YOUTUBE_UPLOAD_ENABLED", "false").strip().lower() != "true":
        log.info("YouTube upload disabled for this run; keeping clip as a GitHub Release asset")
        return None
    raw = os.getenv("YOUTUBE_TOKEN_JSON", "").strip()
    if not raw:
        log.warning("YouTube upload was requested but YOUTUBE_TOKEN_JSON is not configured; keeping clip as a GitHub Release asset")
        return None
    info = json.loads(raw)
    scopes = info.get("scopes") or ["https://www.googleapis.com/auth/youtube.upload"]
    credentials = Credentials.from_authorized_user_info(info, scopes=scopes)
    youtube = build("youtube", "v3", credentials=credentials, cache_discovery=False)
    body = {
        "snippet": {
            "title": metadata["title"],
            "description": metadata["description"],
            "tags": metadata.get("tags", []),
            "categoryId": metadata.get("categoryId", "20")
        },
        "status": {
            "privacyStatus": os.getenv("YOUTUBE_PRIVACY_STATUS", "private"),
            "selfDeclaredMadeForKids": False
        }
    }
    request = youtube.videos().insert(
        part="snippet,status", body=body,
        media_body=MediaFileUpload(str(video_path), chunksize=-1, resumable=True))
    response = None
    while response is None:
        _, response = request.next_chunk()
    video_id = response.get("id")
    log.info("Uploaded YouTube video: https://www.youtube.com/watch?v=%s", video_id)
    return video_id


def stamp(t):
    ms = max(0, int(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"

def subtitle_file(words, start, end, path):
    selected = [w for w in words if w["end"] > start and w["start"] < end]
    with path.open("w", encoding="utf-8") as f:
        for i in range(0, len(selected), 4):
            group = selected[i:i+4]
            if not group:
                continue
            a = max(0, group[0]["start"] - start)
            b = min(end-start, max(group[-1]["end"]-start, a+0.12))
            text = " ".join(w["text"] for w in group).upper().replace("-->", "→")
            f.write(f"{i//4+1}\n{stamp(a)} --> {stamp(b)}\n{text}\n\n")

def render(video, words, moment, name):
    OUT.mkdir(exist_ok=True)
    start, end = moment["start"], moment["end"]
    srt = OUT / (name + ".srt")
    mp4 = OUT / (name + ".mp4")
    subtitle_file(words, start, end, srt)
    # Escape the subtitle path for FFmpeg's filter parser.
    sub = str(srt.resolve()).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    graph = ("[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
             "boxblur=24:12[bg];"
             "[0:v]scale=960:540:force_original_aspect_ratio=decrease,"
             "pad=960:540:(ow-iw)/2:(oh-ih)/2:black[fg];"
             "[bg][fg]overlay=(W-w)/2:(H-h)/2,"
             f"subtitles='{sub}':force_style='FontName=Arial,FontSize=18,Bold=1,"
             "PrimaryColour=&H0000FFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=3,"
             "Shadow=1,Alignment=2,MarginV=300'[v]")
    cmd(["ffmpeg", "-y", "-ss", start, "-i", video, "-t", end-start,
         "-filter_complex", graph, "-map", "[v]", "-map", "0:a?",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
         "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", mp4])
    log.info("Created %s", mp4)

def main():
    OUT.mkdir(exist_ok=True)
    seen = seen_ids()
    items = candidates(seen)
    if not items:
        log.info("No new matching videos found")
        return
    for item in items[:2]:
        try:
            work = ROOT / "work" / item["id"]
            video = download(item["url"], work)
            words, transcript = transcribe(video)
            max_shorts = max(1, min(5, int(os.getenv("MAX_SHORTS", "3"))))
            moments = pick(transcript, duration(video), max_shorts)
            for n, moment in enumerate(moments, 1):
                slug = re.sub(r"[^a-z0-9]+", "-", moment["title"].lower()).strip("-")[:35] or "highlight"
                clip_name = f"{item['id'][:18]}-{n}-{slug}"
                render(video, words, moment, clip_name)
                metadata = make_metadata(moment, transcript, item.get("title", "Unstable SMP Minecraft"))
                metadata_path = OUT / (clip_name + ".json")
                metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                uploaded_id = upload_to_youtube(OUT / (clip_name + ".mp4"), metadata)
                if uploaded_id:
                    metadata["youtube_url"] = f"https://www.youtube.com/watch?v={uploaded_id}"
                    metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            if not item["id"].startswith("manual-"):
                seen.add(item["id"])
            # Release assets are uploaded by the workflow; avoid runner disk exhaustion.
            import shutil
            shutil.rmtree(work, ignore_errors=True)
        except Exception:
            log.exception("Failed video: %s", item.get("url"))
            if item["id"].startswith("manual-"):
                raise
    SEEN.write_text(json.dumps(sorted(seen), indent=2) + "\n")

if __name__ == "__main__":
    main()
