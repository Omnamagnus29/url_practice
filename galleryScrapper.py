"""
Generic Image Gallery Scraper
==============================
Scrapes images from paginated gallery websites with smart filtering
to skip icons, thumbnails, and other junk.

Requirements:
    pip install requests beautifulsoup4 Pillow

Usage:
    python gallery_scraper.py "https://example.com/gallery"
    python gallery_scraper.py "https://example.com/gallery" --pages 10 --min-width 800
    python gallery_scraper.py --help

Or use as a Python module:
    from gallery_scraper import GalleryScraper
    scraper = GalleryScraper(min_width=800, min_height=600)
    scraper.scrape("https://example.com/gallery", max_pages=5)
"""

import os
import re
import io
import time
import hashlib
import logging
import argparse
import mimetypes
import requests
from pathlib import Path
from urllib.parse import urljoin, urlparse, parse_qs, urlencode, urlunparse
from bs4 import BeautifulSoup
from PIL import Image

# ─────────────────────────────────────────────
# LOGGING
# ─────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)

# ─────────────────────────────────────────────
# DEFAULT CONFIG
# ─────────────────────────────────────────────
DEFAULTS = {
    "output_dir": "/Users/OmnaMagnus/Desktop/gallery_downloads",
    "min_width": 400,
    "min_height": 400,
    "min_file_size_kb": 20,          # skip files smaller than this
    "max_pages": 10,
    "delay_between_pages": 1.5,      # seconds
    "delay_between_images": 0.3,     # seconds
    "timeout": 20,
    "organize_by_domain": True,
    "skip_duplicates": True,
    "allowed_extensions": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tiff"},
}

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
    "Sec-Ch-Ua": '"Not_A Brand";v="8", "Chromium";v="131", "Google Chrome";v="131"',
    "Sec-Ch-Ua-Mobile": "?0",
    "Sec-Ch-Ua-Platform": '"macOS"',
    "Cache-Control": "max-age=0",
}

# Words commonly found in icon/thumbnail/UI image URLs
SKIP_PATTERNS = [
    "favicon", "logo", "icon", "sprite", "avatar", "badge",
    "button", "banner-ad", "tracking", "pixel", "spacer",
    "emoji", "emoticon", "widget", "loading", "spinner",
    "arrow", "caret", "chevron",
]


class GalleryScraper:
    def __init__(
        self,
        output_dir=DEFAULTS["output_dir"],
        min_width=DEFAULTS["min_width"],
        min_height=DEFAULTS["min_height"],
        min_file_size_kb=DEFAULTS["min_file_size_kb"],
        allowed_extensions=DEFAULTS["allowed_extensions"],
        organize_by_domain=DEFAULTS["organize_by_domain"],
        skip_duplicates=DEFAULTS["skip_duplicates"],
        delay_between_pages=DEFAULTS["delay_between_pages"],
        delay_between_images=DEFAULTS["delay_between_images"],
        timeout=DEFAULTS["timeout"],
    ):
        self.output_dir = output_dir
        self.min_width = min_width
        self.min_height = min_height
        self.min_file_size_kb = min_file_size_kb
        self.allowed_extensions = allowed_extensions
        self.organize_by_domain = organize_by_domain
        self.skip_duplicates = skip_duplicates
        self.delay_between_pages = delay_between_pages
        self.delay_between_images = delay_between_images
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(HEADERS)
        self.seen_urls = set()
        self.seen_hashes = set()
        self.download_count = 0

    # ─────────────────────────────────────────
    # MAIN ENTRY POINT
    # ─────────────────────────────────────────
    def scrape(self, start_url: str, max_pages: int = DEFAULTS["max_pages"]):
        """Scrape images from a gallery, following pagination."""
        domain = urlparse(start_url).netloc.replace("www.", "")
        log.info(f"Scraping: {start_url}")
        log.info(f"  Min size: {self.min_width}x{self.min_height}px")
        log.info(f"  Max pages: {max_pages}")

        current_url = start_url
        page_num = 0

        while current_url and page_num < max_pages:
            page_num += 1
            log.info(f"\n── Page {page_num}: {current_url}")

            html = self._fetch_page(current_url)
            if not html:
                break

            soup = BeautifulSoup(html, "html.parser")

            # Extract and download images
            image_urls = self._extract_image_urls(soup, current_url)
            log.info(f"  Found {len(image_urls)} candidate image(s)")

            for img_url in image_urls:
                self._download_image(img_url, domain)

            # Find the next page
            next_url = self._find_next_page(soup, current_url, page_num)
            if next_url == current_url:
                break  # Avoid infinite loops
            current_url = next_url

            if current_url:
                time.sleep(self.delay_between_pages)

        log.info(f"\n{'=' * 45}")
        log.info(f"Done! Downloaded {self.download_count} image(s).")
        log.info(f"Output: {os.path.abspath(self.output_dir)}")

    # ─────────────────────────────────────────
    # PAGE FETCHING
    # ─────────────────────────────────────────
    def _fetch_page(self, url: str) -> str | None:
        try:
            # Set referer to the site's homepage to look more natural
            parsed = urlparse(url)
            self.session.headers["Referer"] = f"{parsed.scheme}://{parsed.netloc}/"

            # First visit the homepage to pick up any required cookies
            if not self.session.cookies:
                try:
                    self.session.get(
                        f"{parsed.scheme}://{parsed.netloc}/",
                        timeout=self.timeout,
                    )
                    time.sleep(0.5)
                except Exception:
                    pass

            resp = self.session.get(url, timeout=self.timeout)
            resp.raise_for_status()
            return resp.text
        except requests.RequestException as e:
            log.error(f"  Failed to fetch page: {e}")
            return None

    # ─────────────────────────────────────────
    # IMAGE URL EXTRACTION
    # ─────────────────────────────────────────
    def _extract_image_urls(self, soup: BeautifulSoup, page_url: str) -> list:
        """Extract all potential image URLs from a page."""
        urls = []

        # 1. Standard <img> tags
        for img in soup.find_all("img"):
            # Prefer high-res versions from srcset or data attributes
            src = (
                img.get("data-src")          # lazy-loaded
                or img.get("data-original")   # lazy-loaded variant
                or img.get("data-full")       # full-size version
                or img.get("data-large")      # large version
                or self._best_srcset(img)     # responsive images
                or img.get("src")             # standard src
            )
            if src:
                urls.append(urljoin(page_url, src))

        # 2. <a> tags linking directly to images
        for a in soup.find_all("a", href=True):
            href = a["href"]
            if self._looks_like_image_url(href):
                urls.append(urljoin(page_url, href))

        # 3. Background images in inline styles
        for tag in soup.find_all(style=True):
            bg_urls = re.findall(r'url\(["\']?(.*?)["\']?\)', tag["style"])
            for bg_url in bg_urls:
                if self._looks_like_image_url(bg_url):
                    urls.append(urljoin(page_url, bg_url))

        # 4. <source> tags inside <picture> elements
        for source in soup.find_all("source"):
            srcset = source.get("srcset")
            if srcset:
                best = self._parse_srcset(srcset)
                if best:
                    urls.append(urljoin(page_url, best))

        # 5. Open Graph and meta images
        for meta in soup.find_all("meta"):
            prop = meta.get("property", "") or meta.get("name", "")
            if "image" in prop.lower() and meta.get("content"):
                urls.append(urljoin(page_url, meta["content"]))

        # Deduplicate while preserving order
        seen = set()
        unique = []
        for url in urls:
            clean = url.split("#")[0]  # Remove fragments
            if clean not in seen:
                seen.add(clean)
                unique.append(clean)

        return unique

    def _best_srcset(self, img_tag) -> str | None:
        """Get the highest-resolution URL from a srcset attribute."""
        srcset = img_tag.get("srcset")
        if not srcset:
            return None
        return self._parse_srcset(srcset)

    def _parse_srcset(self, srcset: str) -> str | None:
        """Parse a srcset string and return the highest resolution URL."""
        candidates = []
        for entry in srcset.split(","):
            parts = entry.strip().split()
            if not parts:
                continue
            url = parts[0]
            # Parse the descriptor (e.g., "2x" or "1200w")
            width = 0
            if len(parts) > 1:
                desc = parts[1].lower()
                if desc.endswith("w"):
                    try:
                        width = int(desc[:-1])
                    except ValueError:
                        width = 0
                elif desc.endswith("x"):
                    try:
                        width = int(float(desc[:-1]) * 1000)
                    except ValueError:
                        width = 0
            candidates.append((url, width))

        if candidates:
            candidates.sort(key=lambda x: x[1], reverse=True)
            return candidates[0][0]
        return None

    def _looks_like_image_url(self, url: str) -> bool:
        """Quick check if a URL likely points to an image."""
        lower = url.lower().split("?")[0]
        return any(lower.endswith(ext) for ext in self.allowed_extensions)

    # ─────────────────────────────────────────
    # IMAGE FILTERING & DOWNLOADING
    # ─────────────────────────────────────────
    def _should_skip_url(self, url: str) -> bool:
        """Check if a URL looks like an icon, tracking pixel, etc."""
        lower = url.lower()
        return any(pattern in lower for pattern in SKIP_PATTERNS)

    def _download_image(self, url: str, domain: str) -> bool:
        """Download an image if it passes all filters."""
        # Skip duplicates by URL
        if url in self.seen_urls:
            return False
        self.seen_urls.add(url)

        # Skip URLs that look like icons/junk
        if self._should_skip_url(url):
            return False

        try:
            resp = self.session.get(url, timeout=self.timeout, stream=True)
            resp.raise_for_status()

            # Check content type
            content_type = resp.headers.get("Content-Type", "")
            if not content_type.startswith("image/"):
                return False

            data = resp.content

            # Check file size
            size_kb = len(data) / 1024
            if size_kb < self.min_file_size_kb:
                return False

            # Check for duplicate content (by hash)
            if self.skip_duplicates:
                img_hash = hashlib.md5(data).hexdigest()
                if img_hash in self.seen_hashes:
                    return False
                self.seen_hashes.add(img_hash)

            # Check image dimensions
            try:
                img = Image.open(io.BytesIO(data))
                width, height = img.size
                if width < self.min_width or height < self.min_height:
                    return False
            except Exception:
                # If we can't read dimensions, skip it
                return False

            # Build output path
            filename = self._make_filename(url, content_type)
            if self.organize_by_domain:
                out_dir = os.path.join(self.output_dir, domain)
            else:
                out_dir = self.output_dir
            Path(out_dir).mkdir(parents=True, exist_ok=True)
            filepath = os.path.join(out_dir, filename)

            # Avoid overwriting
            filepath = self._unique_filepath(filepath)

            with open(filepath, "wb") as f:
                f.write(data)

            self.download_count += 1
            log.info(f"  ✓ [{width}x{height}, {size_kb:.0f}KB] {filename}")
            time.sleep(self.delay_between_images)
            return True

        except requests.RequestException:
            return False
        except Exception as e:
            log.debug(f"  Skip: {url} ({e})")
            return False

    def _make_filename(self, url: str, content_type: str) -> str:
        """Generate a clean filename from a URL."""
        parsed = urlparse(url)
        path = parsed.path.rstrip("/")
        basename = os.path.basename(path)

        # Clean up the filename
        basename = re.sub(r'[<>:"/\\|?*]', "_", basename)

        # Ensure it has an extension
        _, ext = os.path.splitext(basename)
        if not ext or ext.lower() not in self.allowed_extensions:
            # Guess from content type
            guessed = mimetypes.guess_extension(content_type)
            if guessed:
                basename += guessed
            else:
                basename += ".jpg"

        # Truncate overly long filenames
        if len(basename) > 150:
            name, ext = os.path.splitext(basename)
            basename = name[:140] + ext

        return basename or "image.jpg"

    def _unique_filepath(self, filepath: str) -> str:
        """If file exists, append a number to avoid overwriting."""
        if not os.path.exists(filepath):
            return filepath
        base, ext = os.path.splitext(filepath)
        counter = 1
        while os.path.exists(f"{base}_{counter}{ext}"):
            counter += 1
        return f"{base}_{counter}{ext}"

    # ─────────────────────────────────────────
    # PAGINATION DETECTION
    # ─────────────────────────────────────────
    def _find_next_page(self, soup: BeautifulSoup, current_url: str, current_page: int) -> str | None:
        """Try multiple strategies to find the next page URL."""

        # Strategy 1: Look for common "next" links
        next_link = self._find_next_link(soup)
        if next_link:
            return urljoin(current_url, next_link)

        # Strategy 2: Look for numbered pagination and find current + 1
        numbered = self._find_numbered_pagination(soup, current_url, current_page)
        if numbered:
            return numbered

        # Strategy 3: Try incrementing page number in URL
        incremented = self._try_increment_url(current_url)
        if incremented:
            return incremented

        return None

    def _find_next_link(self, soup: BeautifulSoup) -> str | None:
        """Find 'Next' links by text, class, rel, or aria attributes."""

        # By rel="next"
        link = soup.find("a", rel="next")
        if link and link.get("href"):
            return link["href"]
        link = soup.find("link", rel="next")
        if link and link.get("href"):
            return link["href"]

        # By common text patterns
        next_texts = ["next", "next page", "next →", "next »", "›", "»", "→", ">>"]
        for text in next_texts:
            link = soup.find("a", string=re.compile(re.escape(text), re.IGNORECASE))
            if link and link.get("href"):
                return link["href"]

        # By common class names
        next_classes = ["next", "pagination-next", "nav-next", "page-next"]
        for cls in next_classes:
            link = soup.find("a", class_=re.compile(cls, re.IGNORECASE))
            if link and link.get("href"):
                return link["href"]
            # Also check parent containers
            container = soup.find(class_=re.compile(cls, re.IGNORECASE))
            if container:
                link = container.find("a", href=True)
                if link:
                    return link["href"]

        # By aria-label
        link = soup.find("a", attrs={"aria-label": re.compile("next", re.IGNORECASE)})
        if link and link.get("href"):
            return link["href"]

        return None

    def _find_numbered_pagination(self, soup: BeautifulSoup, current_url: str, current_page: int) -> str | None:
        """Look for numbered pagination links and find the next page."""
        # Find pagination containers
        pagination = (
            soup.find(class_=re.compile(r"paginat", re.IGNORECASE))
            or soup.find("nav", attrs={"aria-label": re.compile("paginat", re.IGNORECASE)})
            or soup.find(class_=re.compile(r"page-nav|pager", re.IGNORECASE))
        )
        if not pagination:
            return None

        # Find the currently active page
        active = pagination.find(class_=re.compile(r"active|current|selected", re.IGNORECASE))
        if active:
            # Try to find the next sibling link
            next_sibling = active.find_next_sibling("a", href=True)
            if not next_sibling:
                parent = active.parent
                if parent:
                    next_sibling = parent.find_next_sibling()
                    if next_sibling:
                        link = next_sibling.find("a", href=True) if next_sibling.name != "a" else next_sibling
                        if link and link.get("href"):
                            return urljoin(current_url, link["href"])
            if next_sibling and next_sibling.get("href"):
                return urljoin(current_url, next_sibling["href"])

        return None

    def _try_increment_url(self, url: str) -> str | None:
        """Try to increment a page number in the URL query string or path."""
        parsed = urlparse(url)

        # Check query parameters for page-like params
        params = parse_qs(parsed.query, keep_blank_values=True)
        page_keys = ["page", "p", "pg", "pagenum", "offset", "start"]

        for key in page_keys:
            if key in params:
                try:
                    current = int(params[key][0])
                    params[key] = [str(current + 1)]
                    new_query = urlencode(params, doseq=True)
                    new_url = urlunparse(parsed._replace(query=new_query))
                    return new_url
                except (ValueError, IndexError):
                    continue

        # Check for page numbers in path (e.g., /gallery/page/2/)
        path = parsed.path
        match = re.search(r"(/page/)(\d+)", path)
        if match:
            new_page = int(match.group(2)) + 1
            new_path = path[: match.start(2)] + str(new_page) + path[match.end(2) :]
            return urlunparse(parsed._replace(path=new_path))

        # Check for trailing number in path (e.g., /gallery/2)
        match = re.search(r"/(\d+)/?$", path)
        if match:
            new_page = int(match.group(1)) + 1
            new_path = path[: match.start(1)] + str(new_page)
            if path.endswith("/"):
                new_path += "/"
            return urlunparse(parsed._replace(path=new_path))

        return None


# ─────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────
if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Generic Image Gallery Scraper",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s "https://example.com/gallery"
  %(prog)s "https://example.com/gallery" --pages 20 --min-width 1920 --min-height 1080
  %(prog)s "https://example.com/gallery?page=1" --output ~/Wallpapers
        """,
    )
    parser.add_argument("url", help="URL of the gallery to scrape")
    parser.add_argument(
        "--pages", type=int, default=DEFAULTS["max_pages"],
        help=f"Max pages to follow (default: {DEFAULTS['max_pages']})",
    )
    parser.add_argument(
        "--min-width", type=int, default=DEFAULTS["min_width"],
        help=f"Minimum image width in pixels (default: {DEFAULTS['min_width']})",
    )
    parser.add_argument(
        "--min-height", type=int, default=DEFAULTS["min_height"],
        help=f"Minimum image height in pixels (default: {DEFAULTS['min_height']})",
    )
    parser.add_argument(
        "--min-size", type=int, default=DEFAULTS["min_file_size_kb"],
        help=f"Minimum file size in KB (default: {DEFAULTS['min_file_size_kb']})",
    )
    parser.add_argument(
        "--output", type=str, default=DEFAULTS["output_dir"],
        help=f"Download directory (default: {DEFAULTS['output_dir']})",
    )
    parser.add_argument(
        "--no-domain-folder", action="store_true",
        help="Don't create a subfolder for the domain.",
    )
    parser.add_argument(
        "--allow-duplicates", action="store_true",
        help="Don't skip duplicate images (by content hash).",
    )
    args = parser.parse_args()

    scraper = GalleryScraper(
        output_dir=args.output,
        min_width=args.min_width,
        min_height=args.min_height,
        min_file_size_kb=args.min_size,
        organize_by_domain=not args.no_domain_folder,
        skip_duplicates=not args.allow_duplicates,
    )
    scraper.scrape(args.url, max_pages=args.pages)