# ⚡ InstaGrab — Instagram Reel, Post & Carousel Downloader

A modern, mobile-responsive web application to download Instagram Reels, Posts, and Carousels with high-definition media previews, exact captions (emojis, line breaks, tags), and direct phone saving.

---

## 🌟 Key Features

- **Reels & Single Videos**: Downloads full high-definition video files with direct browser streaming.
- **Carousels & Multi-Slide Posts**: Extracts all individual slides (videos & photos) of a post with interactive slide navigation and batch/individual download buttons.
- **Exact Caption & 1-Click Copy**: Retrieves the complete original post caption with emojis (`🔥`, `✨`), hashtags, and mentions, with a one-tap copy button.
- **Smart Link Detection & Clipboard Paste**: Paste links instantly or automatically detect Instagram URLs on focus/visibility change.
- **Direct Phone Download**: Streams media through a proxy attachment endpoint that forces mobile browsers (iOS Safari, Android Chrome) to prompt system downloads directly to gallery/downloads.
- **Ultra-Responsive Design**: Tailored for all viewports from 320px (iPhone SE) up to 4K desktop screens with zero horizontal overflow.

---

## 🚀 Quick Start

### 1. Prerequisites
- Python 3.10+
- Playwright Chromium browser installed

### 2. Installation

```bash
# Clone the repository
git clone https://github.com/pawanshekhawat/InstaGrab.git
cd InstaGrab

# Create and activate virtual environment
python -m venv .venv
# On Windows:
.venv\Scripts\activate
# On Linux/macOS:
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Install Playwright browser
playwright install chromium
```

### 3. Run the Application

```bash
python start.py
```

The web app will be live at `http://localhost:8000`.

---

## 🛠️ Tech Stack

- **Backend**: FastAPI, Uvicorn, Playwright (Async), HTTPX
- **Frontend**: Vanilla HTML5, Modern CSS3 (Dark Theme, Glassmorphism), Vanilla JavaScript (No heavy frameworks)
- **API**: RESTful streaming proxy endpoints for direct file attachments

---

## 📄 License

MIT License. Open source and free to use.
