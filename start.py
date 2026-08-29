import sys
import subprocess
import uvicorn

if __name__ == "__main__":
    print("==================================================")
    print("  Starting InstaGrab Downloader Service...        ")
    print("  Open your browser at: http://localhost:8000     ")
    print("==================================================")
    uvicorn.run("server:app", host="0.0.0.0", port=8000, reload=False)
