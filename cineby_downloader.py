#!/usr/bin/env python3
"""
Cineby Downloader Tool
Downloads movies and TV episodes directly from Cineby (https://cineby.rocks).
"""

import sys
import os
import re
import html
import json
import argparse
import subprocess
import urllib.request
import urllib.error

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36',
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
    'Accept-Language': 'en-US,en;q=0.9',
}

def sanitize_filename(name: str) -> str:
    return re.sub(r'[\\/*?:"<>|]', "", name).strip()

def fetch_page(url: str) -> str:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=15) as resp:
        return resp.read().decode('utf-8', errors='ignore')

def extract_metadata_and_context(page_url: str):
    """Extracts media title, type, TMDB ID, and context from Cineby URL."""
    html_content = fetch_page(page_url)
    
    # 1. Parse player context
    ctx_match = re.search(r'data-player-context=[\'"]([^\'"]+)[\'"]', html_content)
    if not ctx_match:
        raise ValueError("Could not find player context on Cineby page.")
    
    context = json.loads(html.unescape(ctx_match.group(1)))
    media_id = context.get('id')
    media_type = context.get('type', 'movie')  # 'movie' or 'tv'
    season = context.get('season', 1)
    episode = context.get('episode', 1)

    # 2. Extract title / year
    title = f"{media_type.capitalize()}_{media_id}"
    ld_match = re.search(r'<script type=["\']application/ld\+json["\']>([\s\S]*?)</script>', html_content)
    if ld_match:
        try:
            ld_json = json.loads(ld_match.group(1))
            raw_name = ld_json.get('name')
            date_pub = ld_json.get('datePublished', '')
            year = date_pub[:4] if len(date_pub) >= 4 else ''
            if raw_name:
                title = f"{raw_name} ({year})" if year else raw_name
        except Exception:
            pass

    return {
        'id': media_id,
        'type': media_type,
        'season': season,
        'episode': episode,
        'title': sanitize_filename(title)
    }

def resolve_stream(media_type: str, media_id: int, season: int = 1, episode: int = 1):
    """Resolves stream sources via Cineby backend streaming providers."""
    # Attempt Vidbolt provider
    params = f"type={media_type}&id={media_id}"
    if media_type == 'tv':
        params += f"&season={season}&episode={episode}"
    
    servers = ["orion", "callisto", "fastva", "vega", "quantum", "tampa"]
    
    for srv in servers:
        resolve_url = f"https://vidbolt.xyz/api/resolve?{params}&prefer={srv}"
        req = urllib.request.Request(
            resolve_url,
            headers={
                'User-Agent': HEADERS['User-Agent'],
                'Referer': f"https://vidbolt.xyz/{media_type}/{media_id}"
            }
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode('utf-8'))
                stream = data.get('stream')
                if stream and stream.get('sources'):
                    m3u8_url = stream['sources'][0]['url']
                    return m3u8_url, "https://vidbolt.xyz/"
        except Exception:
            continue

    raise RuntimeError(f"Unable to resolve stream for {media_type} {media_id}. The video may not be available yet.")

def download_stream(m3u8_url: str, referer: str, output_path: str, quality: str = "best"):
    """Downloads the HLS stream using yt-dlp with ffmpeg fallback."""
    print(f"\n[*] Stream source URL: {m3u8_url}")
    print(f"[*] Saving output to: {output_path}")

    # Check if yt-dlp is available
    ytdlp_cmd = [
        "yt-dlp",
        "--referer", referer,
        "--user-agent", HEADERS['User-Agent'],
        m3u8_url,
        "-o", output_path,
        "--no-part",
        "--concurrent-fragments", "5"
    ]

    if quality == "best":
        ytdlp_cmd.extend(["-f", "bestvideo+bestaudio/best"])
    else:
        ytdlp_cmd.extend(["-f", f"bv*[height<={quality}]+ba/b[height<={quality}]/best"])

    print("[*] Running yt-dlp...")
    try:
        res = subprocess.run(ytdlp_cmd)
        if res.returncode == 0:
            print(f"\n[+] Download completed successfully: {output_path}")
            return True
    except FileNotFoundError:
        print("[!] yt-dlp not found in PATH, falling back to ffmpeg...")

    # Fallback to ffmpeg directly
    ffmpeg_cmd = [
        "ffmpeg",
        "-headers", f"Referer: {referer}\r\nUser-Agent: {HEADERS['User-Agent']}\r\n",
        "-i", m3u8_url,
        "-c", "copy",
        output_path,
        "-y"
    ]
    print("[*] Running ffmpeg direct copy...")
    res = subprocess.run(ffmpeg_cmd)
    if res.returncode == 0:
        print(f"\n[+] Download completed successfully: {output_path}")
        return True
    else:
        print("\n[-] Download failed.")
        return False

def main():
    parser = argparse.ArgumentParser(description="Download movies & TV episodes from Cineby")
    parser.add_argument("url", help="Cineby watch URL (e.g., https://cineby.rocks/watch/movie/969681)")
    parser.add_argument("-o", "--output", help="Custom output filename or directory", default=None)
    parser.add_argument("-q", "--quality", help="Max video quality (e.g. 1080, 720, 480, or best)", default="best")
    parser.add_argument("-s", "--season", type=int, help="Season number (for TV shows)", default=None)
    parser.add_argument("-e", "--episode", type=int, help="Episode number (for TV shows)", default=None)
    parser.add_argument("--info-only", action="store_true", help="Print media information and stream URL only")

    args = parser.parse_args()

    print(f"[*] Extracting Cineby media info: {args.url}")
    info = extract_metadata_and_context(args.url)
    print(f"[+] Title: {info['title']}")
    print(f"[+] Type:  {info['type'].upper()}")
    
    season = args.season or info['season']
    episode = args.episode or info['episode']

    if info['type'] == 'tv':
        print(f"[+] Season: {season}, Episode: {episode}")

    print("[*] Resolving direct media stream...")
    stream_url, referer = resolve_stream(info['type'], info['id'], season, episode)

    if args.info_only:
        print(f"\n[+] Stream URL:\n{stream_url}")
        print(f"[+] Referer:\n{referer}")
        return

    # Determine filename
    if args.output:
        if os.path.isdir(args.output):
            filename = f"{info['title']}.mp4"
            if info['type'] == 'tv':
                filename = f"{info['title']} - S{season:02d}E{episode:02d}.mp4"
            output_file = os.path.join(args.output, filename)
        else:
            output_file = args.output
    else:
        filename = f"{info['title']}.mp4"
        if info['type'] == 'tv':
            filename = f"{info['title']} - S{season:02d}E{episode:02d}.mp4"
        output_file = filename

    download_stream(stream_url, referer, output_file, args.quality)

if __name__ == "__main__":
    main()
