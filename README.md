# Cineby Downloader

A tool to download movies and TV shows directly from Cineby ([cineby.rocks](https://cineby.rocks)).

## Features
- Extracts movie title, year, and metadata directly from Cineby URLs.
- Automatically resolves stream sources with failover across streaming cluster servers (`orion`, `callisto`, `fastva`, `vega`, etc.).
- Multi-threaded fragment downloading via `yt-dlp` with automatic fallback to `ffmpeg`.
- Supports quality selection (`1080`, `720`, `480`, `best`).
- Supports both Movies and TV series (seasons & episodes).

## Requirements
- Python 3.8+
- [yt-dlp](https://github.com/yt-dlp/yt-dlp) (already installed in your environment)
- [ffmpeg](https://ffmpeg.org/) (already installed in your environment)

## Usage

### 🚀 Desktop GUI App (Recommended)
You can launch the modern desktop interface in two ways:

1. **Double-click** [`run_gui.bat`](file:///d:/Notepad++/tools/Cineby-Downloader/run_gui.bat)
2. Or run via terminal:
   ```powershell
   python cineby_gui.py
   ```

**Features in Desktop App:**
- 🎬 Dark-mode UI with live download progress bar and speed display.
- 🔍 Automatic movie/series inspection with title & year preview.
- 📁 Visual folder browser to select your download directory.
- ⚙️ Resolution quality selector (`best`, `1080p`, `720p`, `480p`).
- 📺 TV Show Season & Episode spin selectors.
- ⏹️ Real-time log and Cancel button.

---

### ⚡ Interactive Batch Script
If you prefer a lightweight command-line prompt:
- **Double-click** [`download_interactive.bat`](file:///d:/Notepad++/tools/Cineby-Downloader/download_interactive.bat)
- Paste your Cineby URL and select your preferred quality option (1-4).

---

### 💻 CLI Usage

#### 1. Download a Movie
```powershell
python cineby_downloader.py "https://cineby.rocks/watch/movie/969681"
```

#### 2. Specify Output File or Folder
```powershell
python cineby_downloader.py "https://cineby.rocks/watch/movie/969681" -o "Spider-Man.mp4"
```

#### 3. Specify Quality
```powershell
python cineby_downloader.py "https://cineby.rocks/watch/movie/969681" -q 1080
```

#### 4. Download a TV Episode
```powershell
python cineby_downloader.py "https://cineby.rocks/watch/tv/1399" -s 1 -e 1
```

#### 5. Inspect Stream Link Only (Without Downloading)
```powershell
python cineby_downloader.py "https://cineby.rocks/watch/movie/969681" --info-only
```
