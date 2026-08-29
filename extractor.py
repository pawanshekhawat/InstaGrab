import asyncio
import json
import re
import urllib.parse
from typing import Dict, Any, List, Optional
from playwright.async_api import async_playwright, Browser, Playwright

class InstagramExtractor:
    def __init__(self):
        self._playwright: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self._lock = asyncio.Lock()

    async def get_browser(self) -> Browser:
        async with self._lock:
            if not self._playwright:
                self._playwright = await async_playwright().start()
            if not self._browser or not self._browser.is_connected():
                launch_args = [
                    "--no-sandbox",
                    "--disable-setuid-sandbox",
                    "--disable-dev-shm-usage",
                    "--disable-accelerated-2d-canvas",
                    "--no-first-run",
                    "--no-zygote",
                    "--disable-gpu",
                ]
                try:
                    self._browser = await self._playwright.chromium.launch(
                        headless=True,
                        args=launch_args
                    )
                except Exception as launch_err:
                    err_str = str(launch_err)
                    if "Executable doesn't exist" in err_str or "playwright install" in err_str:
                        import subprocess, sys, platform
                        print("Playwright browser missing. Auto-installing Chromium...")
                        cmd = [sys.executable, "-m", "playwright", "install", "chromium"]
                        if platform.system() == "Linux":
                            try:
                                subprocess.run([sys.executable, "-m", "playwright", "install", "--with-deps", "chromium"], check=True)
                            except Exception:
                                subprocess.run(cmd, check=True)
                        else:
                            subprocess.run(cmd, check=True)
                        # Retry launch
                        self._browser = await self._playwright.chromium.launch(
                            headless=True,
                            args=launch_args
                        )
                    else:
                        raise launch_err
            return self._browser

    @staticmethod
    def parse_instagram_url(url: str) -> Optional[Dict[str, str]]:
        """Extract post type and shortcode from Instagram URL"""
        clean_url = url.strip()
        pattern = r'(?:https?://)?(?:www\.)?instagram\.com/(reel|p|tv)/([A-Za-z0-9_-]+)'
        match = re.search(pattern, clean_url, re.IGNORECASE)
        if match:
            post_type = match.group(1).lower()
            shortcode = match.group(2)
            normalized_url = f"https://www.instagram.com/{post_type}/{shortcode}/"
            return {
                "post_type": post_type,
                "shortcode": shortcode,
                "normalized_url": normalized_url
            }
        return None

    @staticmethod
    def clean_caption_and_author(raw_text: str) -> tuple[str, str]:
        """Extract clean author and exact caption from meta description as fallback"""
        if not raw_text:
            return "", ""

        clean_text = raw_text.strip()
        author = ""
        caption = clean_text

        # Pattern: "X likes, Y comments - author on Date: "caption""
        match = re.search(r'-\s*([a-zA-Z0-9_.]+)\s+on\s+[^:]+:\s*"(.*)"\s*\.?$', clean_text, re.DOTALL)
        if match:
            author = match.group(1).strip()
            caption = match.group(2).strip()
        else:
            match2 = re.search(r'^([a-zA-Z0-9_.]+)\s+on\s+[^:]+:\s*"(.*)"\s*\.?$', clean_text, re.DOTALL)
            if match2:
                author = match2.group(1).strip()
                caption = match2.group(2).strip()
            else:
                match3 = re.search(r':\s*"(.*)"\s*\.?$', clean_text, re.DOTALL)
                if match3:
                    caption = match3.group(1).strip()

        if caption.endswith('"'):
            caption = caption[:-1].strip()
        if caption.endswith('".'):
            caption = caption[:-2].strip()

        return author, caption

    @staticmethod
    def extract_hashtags(caption: str) -> List[str]:
        if not caption:
            return []
        tags = re.findall(r'#(\w+)', caption)
        return [f"#{t}" for t in tags]

    @staticmethod
    def _find_polaris_or_shortcode_media(obj: Any, target_shortcode: str) -> Optional[Dict[str, Any]]:
        """Recursively search parsed JSON for the post media matching the target shortcode"""
        if isinstance(obj, dict):
            # Check for xig_polaris_media
            if "xig_polaris_media" in obj:
                pm = obj["xig_polaris_media"]
                if isinstance(pm, dict):
                    media = pm.get("if_not_gated_logged_out")
                    if isinstance(media, dict) and media.get("code") == target_shortcode:
                        return media
                    # Check direct code
                    if pm.get("code") == target_shortcode:
                        return pm

            # Check for xdt_shortcode_media or shortcode_media
            for key in ["xdt_shortcode_media", "shortcode_media"]:
                if key in obj and isinstance(obj[key], dict):
                    sm = obj[key]
                    if sm.get("shortcode") == target_shortcode or sm.get("code") == target_shortcode:
                        return sm

            # Check if this dict itself is the target media item
            if (obj.get("code") == target_shortcode or obj.get("shortcode") == target_shortcode) and ("video_versions" in obj or "carousel_media" in obj or "image_versions2" in obj):
                return obj

            for k, v in obj.items():
                res = InstagramExtractor._find_polaris_or_shortcode_media(v, target_shortcode)
                if res:
                    return res
        elif isinstance(obj, list):
            for item in obj:
                res = InstagramExtractor._find_polaris_or_shortcode_media(item, target_shortcode)
                if res:
                    return res
        return None

    async def extract(self, instagram_url: str) -> Dict[str, Any]:
        """Scrape Instagram media and caption using accurate post data parsing"""
        url_info = self.parse_instagram_url(instagram_url)
        if not url_info:
            raise ValueError("Invalid Instagram URL. Please provide a valid Reel, Post, or Carousel link.")

        target_url = url_info["normalized_url"]
        shortcode = url_info["shortcode"]
        requested_type = url_info["post_type"]

        browser = await self.get_browser()
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
            viewport={"width": 1280, "height": 800},
            locale="en-US"
        )
        page = await context.new_page()

        try:
            await page.goto(target_url, wait_until="domcontentloaded", timeout=25000)
            await page.wait_for_timeout(3200)

            page_title = await page.title()
            if "Post isn't available" in page_title or "Page Not Found" in page_title:
                raise ValueError("This Instagram post is private, deleted, or unavailable.")

            html = await page.content()

            # 1. Search for embedded JSON scripts containing the exact shortcode media
            scripts = re.findall(r'<script[^>]*>(.*?)</script>', html, re.DOTALL)
            matched_media_obj = None

            for s in scripts:
                if shortcode in s and ("xig_polaris_media" in s or "video_versions" in s or "carousel_media" in s or "xdt_shortcode_media" in s):
                    try:
                        data = json.loads(s)
                        found = self._find_polaris_or_shortcode_media(data, shortcode)
                        if found:
                            matched_media_obj = found
                            break
                    except Exception:
                        pass

            # Also check meta tags for fallbacks
            meta_desc_elements = await page.locator('meta[name="description"], meta[property="og:description"]').all()
            raw_meta_desc = ""
            for el in meta_desc_elements:
                c = await el.get_attribute("content")
                if c and len(c) > len(raw_meta_desc):
                    raw_meta_desc = c
            fallback_author, fallback_caption = self.clean_caption_and_author(raw_meta_desc)

            og_img_el = await page.locator('meta[property="og:image"]').first.all()
            fallback_thumbnail = (await og_img_el[0].get_attribute("content")) if og_img_el else ""

            og_vid_el = await page.locator('meta[property="og:video"]').first.all()
            fallback_video_url = (await og_vid_el[0].get_attribute("content")) if og_vid_el else ""

            media_items: List[Dict[str, Any]] = []
            author = ""
            caption = ""
            post_type = "reel" if requested_type == "reel" else "post"
            thumbnail = fallback_thumbnail

            if matched_media_obj:
                # Extract author
                user_obj = matched_media_obj.get("user") or {}
                author = user_obj.get("username") or fallback_author

                # Extract exact caption
                cap_obj = matched_media_obj.get("caption")
                if isinstance(cap_obj, dict):
                    caption = cap_obj.get("text", "")
                elif isinstance(cap_obj, str):
                    caption = cap_obj
                if not caption:
                    caption = fallback_caption

                # Extract thumbnail
                img_v = matched_media_obj.get("image_versions2", {}).get("candidates", [])
                if img_v and img_v[0].get("url"):
                    thumbnail = img_v[0]["url"]
                elif matched_media_obj.get("display_uri"):
                    thumbnail = matched_media_obj["display_uri"]

                # Case A: CAROUSEL POST
                carousel_media = matched_media_obj.get("carousel_media") or []
                if carousel_media and len(carousel_media) > 1:
                    post_type = "carousel"
                    for idx, slide in enumerate(carousel_media):
                        is_vid = bool(slide.get("video_versions"))
                        slide_thumb = ""
                        cand = slide.get("image_versions2", {}).get("candidates", [])
                        if cand and cand[0].get("url"):
                            slide_thumb = cand[0]["url"]
                        elif slide.get("display_uri"):
                            slide_thumb = slide["display_uri"]

                        if is_vid:
                            # Pick best video url
                            v_url = slide["video_versions"][0].get("url")
                            media_items.append({
                                "index": idx + 1,
                                "type": "video",
                                "url": v_url,
                                "thumbnail": slide_thumb or thumbnail,
                                "resolution": "HD",
                                "filename": f"instagram_{shortcode}_{idx+1}.mp4"
                            })
                        else:
                            # Image slide
                            i_url = slide_thumb or (cand[0].get("url") if cand else "")
                            media_items.append({
                                "index": idx + 1,
                                "type": "image",
                                "url": i_url,
                                "thumbnail": i_url,
                                "resolution": "High Res",
                                "filename": f"instagram_{shortcode}_{idx+1}.jpg"
                            })

                # Case B: SINGLE REEL / VIDEO
                elif matched_media_obj.get("video_versions"):
                    post_type = "reel" if (requested_type == "reel" or matched_media_obj.get("product_type") == "clips") else "video"
                    best_video = matched_media_obj["video_versions"][0].get("url")
                    media_items.append({
                        "index": 1,
                        "type": "video",
                        "url": best_video,
                        "thumbnail": thumbnail,
                        "resolution": "HD 1080p",
                        "filename": f"instagram_{shortcode}.mp4"
                    })

                # Case C: SINGLE PHOTO POST
                elif img_v:
                    post_type = "photo"
                    best_img = img_v[0].get("url")
                    media_items.append({
                        "index": 1,
                        "type": "image",
                        "url": best_img,
                        "thumbnail": best_img,
                        "resolution": "High Res",
                        "filename": f"instagram_{shortcode}.jpg"
                    })

            # Fallback if matched_media_obj didn't construct items
            if not media_items:
                author = author or fallback_author or "Instagram User"
                caption = caption or fallback_caption
                thumbnail = thumbnail or fallback_thumbnail

                if fallback_video_url:
                    post_type = "reel" if requested_type == "reel" else "video"
                    media_items.append({
                        "index": 1,
                        "type": "video",
                        "url": fallback_video_url,
                        "thumbnail": thumbnail,
                        "resolution": "HD",
                        "filename": f"instagram_{shortcode}.mp4"
                    })
                elif fallback_thumbnail:
                    post_type = "photo"
                    media_items.append({
                        "index": 1,
                        "type": "image",
                        "url": fallback_thumbnail,
                        "thumbnail": fallback_thumbnail,
                        "resolution": "High Res",
                        "filename": f"instagram_{shortcode}.jpg"
                    })

            if not media_items:
                raise ValueError("Could not extract media file for this post. It may be restricted.")

            # Construct direct proxy download URL for first item
            primary_media = media_items[0]
            encoded_url = urllib.parse.quote(primary_media["url"])
            encoded_fn = urllib.parse.quote(primary_media["filename"])
            auto_download_url = f"/api/download?url={encoded_url}&filename={encoded_fn}"

            hashtags = self.extract_hashtags(caption)

            return {
                "success": True,
                "shortcode": shortcode,
                "post_type": post_type,
                "author": author or "instagram",
                "caption": caption or "(No caption provided on this post)",
                "hashtags": hashtags,
                "thumbnail": thumbnail,
                "media_count": len(media_items),
                "media": media_items,
                "auto_download_url": auto_download_url
            }

        finally:
            await page.close()
            await context.close()

    async def close(self):
        if self._browser:
            await self._browser.close()
            self._browser = None
        if self._playwright:
            await self._playwright.stop()
            self._playwright = None

# Global extractor instance
extractor = InstagramExtractor()
