import os
import urllib.parse
from contextlib import asynccontextmanager
import httpx
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from extractor import extractor

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: preload browser
    try:
        await extractor.get_browser()
        print("Playwright browser instance ready!")
    except Exception as e:
        print(f"Warning during browser pre-warming: {e}")
    yield
    # Shutdown: cleanup browser
    await extractor.close()
    print("Browser instance closed.")

app = FastAPI(
    title="InstaGrab - Instagram Reel, Post & Carousel Downloader",
    description="High-speed Instagram Reel and Post downloader with auto-clipboard detection and caption extraction",
    version="1.0.0",
    lifespan=lifespan
)

# Enable CORS for open browser interaction
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class ExtractRequest(BaseModel):
    url: str

@app.post("/api/extract")
async def extract_media(req: ExtractRequest):
    """Extract media files, caption, and metadata from Instagram link"""
    if not req.url or not req.url.strip():
        raise HTTPException(status_code=400, detail="Instagram URL is required.")
    
    try:
        result = await extractor.extract(req.url.strip())
        return JSONResponse(content=result)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        print(f"Extraction error: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"Failed to process Instagram link: {str(e)}"
        )

@app.get("/api/download")
async def download_proxy(
    url: str = Query(..., description="Target media CDN URL"),
    filename: str = Query("instagram_media.mp4", description="Output filename for download")
):
    """
    Stream media from Instagram CDN and return as an attachment download.
    Forces mobile browsers to trigger the download prompt rather than inline streaming.
    """
    decoded_url = urllib.parse.unquote(url)
    
    # Basic validation for security
    allowed_domains = ["cdninstagram.com", "fbcdn.net", "instagram.com"]
    parsed_netloc = urllib.parse.urlparse(decoded_url).netloc
    if not any(domain in parsed_netloc for domain in allowed_domains):
        raise HTTPException(status_code=400, detail="Forbidden media host domain.")

    # Determine content type from filename
    content_type = "application/octet-stream"
    clean_fn = "".join(c for c in filename if c.isalnum() or c in "._-")
    if clean_fn.lower().endswith(".mp4"):
        content_type = "video/mp4"
    elif clean_fn.lower().endswith((".jpg", ".jpeg")):
        content_type = "image/jpeg"
    elif clean_fn.lower().endswith(".webp"):
        content_type = "image/webp"

    async def stream_media():
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
            "Referer": "https://www.instagram.com/",
        }
        async with httpx.AsyncClient(follow_redirects=True, timeout=60.0) as client:
            async with client.stream("GET", decoded_url, headers=headers) as response:
                if response.status_code != 200:
                    yield b""
                    return
                async for chunk in response.aiter_bytes(chunk_size=65536):
                    yield chunk

    response_headers = {
        "Content-Disposition": f'attachment; filename="{clean_fn}"',
        "Content-Type": content_type,
        "Cache-Control": "public, max-age=3600",
        "Access-Control-Expose-Headers": "Content-Disposition",
    }

    return StreamingResponse(stream_media(), headers=response_headers)

@app.get("/api/health")
async def health():
    return {"status": "ok", "app": "InstaGrab", "version": "1.0.0"}

# Ensure public directory exists and mount static files
public_dir = os.path.join(os.path.dirname(__file__), "public")
os.makedirs(public_dir, exist_ok=True)

app.mount("/", StaticFiles(directory=public_dir, html=True), name="static")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("server:app", host="0.0.0.0", port=8000, reload=True)
