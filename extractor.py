import asyncio
import json
import os
import re
import urllib.parse
from typing import Dict, Any, List, Optional, Tuple
import httpx
from playwright.async_api import async_playwright, Browser, Playwright

class InstagramExtractor:
    def __init__(self):
        self._playwright: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self._lock = asyncio.Lock()

    def get_session_cookies(self) -> List[Dict[str, str]]:
        """Retrieve Instagram session cookies from environment variables if set"""
        cookies = []
        session_id = os.getenv("INSTAGRAM_SESSION_ID", "").strip()
        csrf_token = os.getenv("INSTAGRAM_CSRF_TOKEN", "").strip()
        ds_user_id = os.getenv("INSTAGRAM_DS_USER_ID", "").strip()

        if session_id:
            cookies.append({"name": "sessionid", "value": session_id, "domain": ".instagram.com", "path": "/"})
        if csrf_token:
            cookies.append({"name": "csrftoken", "value": csrf_token, "domain": ".instagram.com", "path": "/"})
        if ds_user_id:
            cookies.append({"name": "ds_user_id", "value": ds_user_id, "domain": ".instagram.com", "path": "/"})
        return cookies

    def get_cookie_header(self) -> str:
        """Construct Cookie header string for HTTP requests"""
        cookies = self.get_session_cookies()
        if not cookies:
            return ""
        return "; ".join([f"{c['name']}={c['value']}" for c in cookies])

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
                    "--disable-blink-features=AutomationControlled",
                ]
                try:
                    self._browser = await self._playwright.chromium.launch(
                        headless=True,
                        args=launch_args
                    )
                except Exception as launch_err:
                    err_str = str(launch_err)
                    if "Executable doesn't exist" in err_str or "playwright install" in err_str:
                        import subprocess, sys
                        print("Playwright browser missing. Auto-installing Chromium...")
                        subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"], check=True)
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
    def shortcode_to_media_id(shortcode: str) -> int:
        alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
        media_id = 0
        for char in shortcode:
            if char in alphabet:
                media_id = media_id * 64 + alphabet.index(char)
        return media_id

    @staticmethod
    def clean_caption_and_author(raw_text: str) -> Tuple[str, str]:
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
            if "xig_polaris_media" in obj:
                pm = obj["xig_polaris_media"]
                if isinstance(pm, dict):
                    media = pm.get("if_not_gated_logged_out")
                    if isinstance(media, dict) and media.get("code") == target_shortcode:
                        return media
                    if pm.get("code") == target_shortcode:
                        return pm

            for key in ["xdt_shortcode_media", "shortcode_media"]:
                if key in obj and isinstance(obj[key], dict):
                    sm = obj[key]
                    if sm.get("shortcode") == target_shortcode or sm.get("code") == target_shortcode:
                        return sm

            if (obj.get("code") == target_shortcode or obj.get("shortcode") == target_shortcode) and ("video_versions" in obj or "carousel_media" in obj or "image_versions2" in obj or "display_url" in obj):
                return obj

            for _, v in obj.items():
                res = InstagramExtractor._find_polaris_or_shortcode_media(v, target_shortcode)
                if res:
                    return res
        elif isinstance(obj, list):
            for item in obj:
                res = InstagramExtractor._find_polaris_or_shortcode_media(item, target_shortcode)
                if res:
                    return res
        return None

    def _build_media_response(
        self,
        shortcode: str,
        requested_type: str,
        matched_media_obj: Optional[Dict[str, Any]],
        fallback_author: str = "",
        fallback_caption: str = "",
        fallback_thumbnail: str = "",
        fallback_video_url: str = ""
    ) -> Dict[str, Any]:
        """Construct standard response payload from parsed media object or fallbacks"""
        media_items: List[Dict[str, Any]] = []
        author = fallback_author
        caption = fallback_caption
        post_type = "reel" if requested_type == "reel" else "post"
        thumbnail = fallback_thumbnail

        if matched_media_obj:
            user_obj = matched_media_obj.get("user") or matched_media_obj.get("owner") or {}
            author = user_obj.get("username") or fallback_author

            cap_obj = matched_media_obj.get("caption") or matched_media_obj.get("edge_media_to_caption")
            if isinstance(cap_obj, dict):
                edges = cap_obj.get("edges")
                if isinstance(edges, list) and edges and isinstance(edges[0], dict):
                    caption = edges[0].get("node", {}).get("text", "")
                else:
                    caption = cap_obj.get("text", "")
            elif isinstance(cap_obj, str):
                caption = cap_obj
            if not caption:
                caption = fallback_caption

            img_v = matched_media_obj.get("image_versions2", {}).get("candidates", [])
            if img_v and img_v[0].get("url"):
                thumbnail = img_v[0]["url"]
            elif matched_media_obj.get("display_uri"):
                thumbnail = matched_media_obj["display_uri"]
            elif matched_media_obj.get("display_url"):
                thumbnail = matched_media_obj["display_url"]

            # Case A: CAROUSEL POST
            carousel_media = matched_media_obj.get("carousel_media") or []
            if not carousel_media and "edge_sidecar_to_children" in matched_media_obj:
                edges = matched_media_obj.get("edge_sidecar_to_children", {}).get("edges", [])
                carousel_media = [e.get("node", {}) for e in edges if isinstance(e, dict)]

            if carousel_media and len(carousel_media) > 1:
                post_type = "carousel"
                for idx, slide in enumerate(carousel_media):
                    is_vid = bool(slide.get("video_versions") or slide.get("is_video") or slide.get("video_url"))
                    slide_thumb = ""
                    cand = slide.get("image_versions2", {}).get("candidates", [])
                    if cand and cand[0].get("url"):
                        slide_thumb = cand[0]["url"]
                    elif slide.get("display_uri"):
                        slide_thumb = slide["display_uri"]
                    elif slide.get("display_url"):
                        slide_thumb = slide["display_url"]

                    if is_vid:
                        v_url = ""
                        if slide.get("video_versions"):
                            v_url = slide["video_versions"][0].get("url")
                        elif slide.get("video_url"):
                            v_url = slide["video_url"]

                        if v_url:
                            media_items.append({
                                "index": idx + 1,
                                "type": "video",
                                "url": v_url,
                                "thumbnail": slide_thumb or thumbnail,
                                "resolution": "HD",
                                "filename": f"instagram_{shortcode}_{idx+1}.mp4"
                            })
                    else:
                        i_url = slide_thumb or (cand[0].get("url") if cand else "") or slide.get("display_url", "")
                        if i_url:
                            media_items.append({
                                "index": idx + 1,
                                "type": "image",
                                "url": i_url,
                                "thumbnail": i_url,
                                "resolution": "High Res",
                                "filename": f"instagram_{shortcode}_{idx+1}.jpg"
                            })

            # Case B: SINGLE REEL / VIDEO
            elif matched_media_obj.get("video_versions") or matched_media_obj.get("video_url"):
                post_type = "reel" if (requested_type == "reel" or matched_media_obj.get("product_type") == "clips" or matched_media_obj.get("is_video")) else "video"
                best_video = ""
                if matched_media_obj.get("video_versions"):
                    best_video = matched_media_obj["video_versions"][0].get("url")
                elif matched_media_obj.get("video_url"):
                    best_video = matched_media_obj["video_url"]

                if best_video:
                    media_items.append({
                        "index": 1,
                        "type": "video",
                        "url": best_video,
                        "thumbnail": thumbnail,
                        "resolution": "HD 1080p",
                        "filename": f"instagram_{shortcode}.mp4"
                    })

            # Case C: SINGLE PHOTO POST
            elif img_v or matched_media_obj.get("display_url"):
                post_type = "photo"
                best_img = img_v[0].get("url") if img_v else matched_media_obj.get("display_url")
                if best_img:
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
            author = author or fallback_author or "instagram_user"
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
            raise ValueError("Could not extract media file for this post. It may be restricted, deleted, or requires login.")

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

    async def _extract_via_direct_api(self, shortcode: str, requested_type: str) -> Optional[Dict[str, Any]]:
        """Tier 1: Fast direct API extraction via Instagram GraphQL / App API / Embed"""
        cookie_header = self.get_cookie_header()
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
            "X-IG-App-ID": "936619743392459",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
        }
        if cookie_header:
            headers["Cookie"] = cookie_header

        async with httpx.AsyncClient(follow_redirects=True, timeout=12.0) as client:
            # 1. Try GraphQL doc_id if cookie is present
            if cookie_header:
                try:
                    gql_url = f"https://www.instagram.com/graphql/query/?doc_id=8845758582119845&variables=" + json.dumps({"shortcode": shortcode})
                    r = await client.get(gql_url, headers=headers)
                    if r.status_code == 200:
                        data = r.json()
                        matched = self._find_polaris_or_shortcode_media(data, shortcode)
                        if matched:
                            return self._build_media_response(shortcode, requested_type, matched)
                except Exception:
                    pass

                # Try mobile API
                try:
                    media_id = self.shortcode_to_media_id(shortcode)
                    api_url = f"https://i.instagram.com/api/v1/media/{media_id}/info/"
                    r = await client.get(api_url, headers=headers)
                    if r.status_code == 200:
                        data = r.json()
                        matched = self._find_polaris_or_shortcode_media(data, shortcode)
                        if matched:
                            return self._build_media_response(shortcode, requested_type, matched)
                except Exception:
                    pass

            # 2. Try embed endpoint
            try:
                embed_url = f"https://www.instagram.com/p/{shortcode}/embed/captioned/"
                r = await client.get(embed_url, headers=headers)
                if r.status_code == 200 and len(r.text) > 1000:
                    html = r.text
                    scripts = re.findall(r'<script[^>]*>(.*?)</script>', html, re.DOTALL)
                    for s in scripts:
                        if shortcode in s and ("xig_polaris_media" in s or "video_versions" in s or "carousel_media" in s or "xdt_shortcode_media" in s):
                            try:
                                data = json.loads(s)
                                matched = self._find_polaris_or_shortcode_media(data, shortcode)
                                if matched:
                                    return self._build_media_response(shortcode, requested_type, matched)
                            except Exception:
                                pass
            except Exception:
                pass

        return None

    async def extract(self, instagram_url: str) -> Dict[str, Any]:
        """Scrape Instagram media and caption using multi-tier stealth and cookie-enabled extraction"""
        url_info = self.parse_instagram_url(instagram_url)
        if not url_info:
            raise ValueError("Invalid Instagram URL. Please provide a valid Reel, Post, or Carousel link.")

        target_url = url_info["normalized_url"]
        shortcode = url_info["shortcode"]
        requested_type = url_info["post_type"]

        # -------------------------------------------------------------
        # Tier 1: Fast direct HTTP extraction
        # -------------------------------------------------------------
        direct_result = await self._extract_via_direct_api(shortcode, requested_type)
        if direct_result:
            return direct_result

        # -------------------------------------------------------------
        # Tier 2: Stealth Playwright Headless Browser
        # -------------------------------------------------------------
        browser = await self.get_browser()
        
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
            viewport={"width": 1280, "height": 800},
            locale="en-US",
            extra_http_headers={
                "Accept-Language": "en-US,en;q=0.9",
                "Sec-Ch-Ua": '"Chromium";v="128", "Not;A=Brand";v="24", "Google Chrome";v="128"',
                "Sec-Ch-Ua-Mobile": "?0",
                "Sec-Ch-Ua-Platform": '"Windows"',
            }
        )

        # Inject session cookies if configured
        cookies = self.get_session_cookies()
        if cookies:
            await context.add_cookies(cookies)

        page = await context.new_page()

        # Stealth anti-detection scripts
        await page.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
            Object.defineProperty(navigator, 'plugins', { get: () => [1, 2, 3, 4, 5] });
            Object.defineProperty(navigator, 'languages', { get: () => ['en-US', 'en'] });
            window.chrome = { runtime: {} };
        """)

        try:
            await page.goto(target_url, wait_until="domcontentloaded", timeout=25000)
            await page.wait_for_timeout(3200)

            page_title = await page.title()
            if "Post isn't available" in page_title or "Page Not Found" in page_title:
                raise ValueError("This Instagram post is private, deleted, or unavailable.")

            html = await page.content()

            # Search for embedded JSON scripts containing the shortcode media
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

            # Meta tags fallbacks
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

            return self._build_media_response(
                shortcode=shortcode,
                requested_type=requested_type,
                matched_media_obj=matched_media_obj,
                fallback_author=fallback_author,
                fallback_caption=fallback_caption,
                fallback_thumbnail=fallback_thumbnail,
                fallback_video_url=fallback_video_url
            )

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
