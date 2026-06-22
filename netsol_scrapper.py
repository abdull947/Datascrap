#!/usr/bin/env python3
"""
NetSol Tech Website Scraper
============================
Crawls https://netsoltech.com from the homepage (Level 0) outward using
Breadth-First Search, respecting robots.txt, and extracts structured page
data useful for building a knowledge base (e.g. for a LangGraph RAG chatbot).

Usage:
    pip install requests beautifulsoup4 lxml
    python3 netsol_scraper.py
"""

import csv
import json
import logging
import re
import sys
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from urllib import robotparser
from urllib.parse import urldefrag, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

# ----------------------------------------------------------------------------
# CONFIG
# ----------------------------------------------------------------------------
BASE_URL = "https://netsoltech.com"
DOMAIN = "netsoltech.com"
OUTPUT_DIR = Path("netsol_scraped_data")
PAGES_DIR = OUTPUT_DIR / "pages"

MAX_PAGES = 500          # hard ceiling — script will pause and ask before exceeding
DELAY_SECONDS = 1.2      # polite delay between requests
MAX_RETRIES = 3
TIMEOUT = 15

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

SKIP_EXTENSIONS = {
    ".pdf", ".jpg", ".jpeg", ".png", ".svg", ".gif", ".webp", ".ico",
    ".css", ".js", ".zip", ".mp4", ".mov", ".avi", ".woff", ".woff2", ".ttf",
    ".eot", ".rar", ".7z", ".exe", ".doc", ".docx", ".xls", ".xlsx",
}

HEADERS = {"User-Agent": USER_AGENT}


# ----------------------------------------------------------------------------
# LOGGING
# ----------------------------------------------------------------------------
def setup_logging():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    log_path = OUTPUT_DIR / "scraper.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[
            logging.FileHandler(log_path, encoding="utf-8"),
            logging.StreamHandler(sys.stdout),
        ],
    )


# ----------------------------------------------------------------------------
# SCRAPER
# ----------------------------------------------------------------------------
class NetSolScraper:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update(HEADERS)

        self.visited = set()
        self.queue = deque()
        self.level_map = {}

        self.pages = []          # full parsed data per page
        self.errors = []         # failed URLs with reason
        self.link_graph = {}     # url -> [linked urls]
        self.all_images = []     # (page_url, image dict)
        self.all_urls_seen = set()

        self.robots = robotparser.RobotFileParser()
        self.robots_loaded = False
        self.crawl_delay = DELAY_SECONDS

    # ---- Phase 1: analysis -------------------------------------------------
    def load_robots(self):
        robots_url = urljoin(BASE_URL, "/robots.txt")
        try:
            resp = self.session.get(robots_url, timeout=TIMEOUT)
            if resp.status_code == 200:
                self.robots.parse(resp.text.splitlines())
                self.robots_loaded = True
                logging.info("robots.txt loaded successfully.")
            else:
                # 403 / 404 / other -> proceed politely, assume allowed
                logging.warning(
                    f"robots.txt returned HTTP {resp.status_code}; "
                    "continuing crawl assuming all paths allowed."
                )
        except requests.RequestException as e:
            logging.warning(f"Could not fetch robots.txt ({e}); continuing anyway.")

        try:
            delay = self.robots.crawl_delay(USER_AGENT)
            if delay:
                self.crawl_delay = max(DELAY_SECONDS, float(delay))
        except Exception:
            pass

    def can_fetch(self, url):
        if not self.robots_loaded:
            return True
        try:
            return self.robots.can_fetch(USER_AGENT, url)
        except Exception:
            return True

    def fetch_sitemap_urls(self):
        """Fetch sitemap.xml (handles sitemap-index files too)."""
        seeds = set()
        sitemap_url = urljoin(BASE_URL, "/sitemap.xml")
        seeds |= self._fetch_one_sitemap(sitemap_url)
        logging.info(f"Collected {len(seeds)} URL(s) from sitemap.xml.")
        return seeds

    def _fetch_one_sitemap(self, url, depth=0):
        found = set()
        if depth > 3:
            return found
        try:
            resp = self.session.get(url, timeout=TIMEOUT)
            if resp.status_code != 200:
                return found
            soup = BeautifulSoup(resp.content, "xml")
            nested = soup.find_all("sitemap")
            if nested:
                for s in nested:
                    loc = s.find("loc")
                    if loc and loc.text:
                        found |= self._fetch_one_sitemap(loc.text.strip(), depth + 1)
            else:
                for loc in soup.find_all("loc"):
                    if loc.text:
                        found.add(loc.text.strip())
        except requests.RequestException as e:
            logging.warning(f"Sitemap fetch failed for {url}: {e}")
        return found

    def inspect_homepage(self):
        """Quick structural look at the homepage before full crawl."""
        try:
            resp = self.session.get(BASE_URL, timeout=TIMEOUT)
            soup = BeautifulSoup(resp.text, "lxml")
            nav_links = len(soup.select("nav a, header a"))
            scripts = [s.get("src", "") for s in soup.find_all("script") if s.get("src")]
            js_framework = "unknown"
            for hint, name in [
                ("react", "React"), ("next", "Next.js"), ("vue", "Vue"),
                ("angular", "Angular"), ("wp-content", "WordPress"),
            ]:
                if any(hint in s.lower() for s in scripts) or hint in resp.text.lower():
                    js_framework = name
                    break
            logging.info(
                f"Homepage inspected: {nav_links} nav links found, "
                f"likely stack hint: {js_framework}."
            )
        except requests.RequestException as e:
            logging.warning(f"Homepage inspection failed: {e}")

    # ---- helpers -------------------------------------------------------
    @staticmethod
    def normalize_url(url):
        url, _ = urldefrag(url)
        parsed = urlparse(url)
        path = parsed.path.rstrip("/") or "/"
        normalized = parsed._replace(path=path, query=parsed.query).geturl()
        return normalized

    @staticmethod
    def is_internal(url):
        netloc = urlparse(url).netloc.lower()
        return netloc in (DOMAIN, f"www.{DOMAIN}", "")

    @staticmethod
    def is_skippable_asset(url):
        path = urlparse(url).path.lower()
        return any(path.endswith(ext) for ext in SKIP_EXTENSIONS)

    def fetch_with_retry(self, url):
        delay = 1.0
        last_exc = None
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                resp = self.session.get(url, timeout=TIMEOUT, allow_redirects=True)
                return resp
            except requests.RequestException as e:
                last_exc = e
                logging.warning(
                    f"Attempt {attempt}/{MAX_RETRIES} failed for {url}: {e}"
                )
                if attempt < MAX_RETRIES:
                    time.sleep(delay)
                    delay *= 2
        raise last_exc

    # ---- page parsing ----------------------------------------------------
    def parse_page(self, url, html, level):
        soup = BeautifulSoup(html, "lxml")

        data = {
            "url": url,
            "canonical": None,
            "crawl_level": level,
            "scraped_at": datetime.now(timezone.utc).isoformat(),
            "title": None,
            "meta_description": None,
            "meta_keywords": None,
            "og_tags": {},
            "twitter_tags": {},
            "headings": {f"h{i}": [] for i in range(1, 7)},
            "nav_links": [],
            "body_text": [],
            "anchors": [],
            "images": [],
            "json_ld": [],
            "word_count": 0,
            "image_count": 0,
            "link_count": 0,
        }

        if soup.title and soup.title.string:
            data["title"] = soup.title.string.strip()

        canon = soup.find("link", rel="canonical")
        if canon and canon.get("href"):
            data["canonical"] = urljoin(url, canon["href"])

        desc = soup.find("meta", attrs={"name": "description"})
        if desc and desc.get("content"):
            data["meta_description"] = desc["content"].strip()

        kw = soup.find("meta", attrs={"name": "keywords"})
        if kw and kw.get("content"):
            data["meta_keywords"] = kw["content"].strip()

        for meta in soup.find_all("meta"):
            prop = (meta.get("property") or "").lower()
            name = (meta.get("name") or "").lower()
            content = meta.get("content")
            if not content:
                continue
            if prop.startswith("og:"):
                data["og_tags"][prop] = content.strip()
            elif name.startswith("twitter:"):
                data["twitter_tags"][name] = content.strip()

        for i in range(1, 7):
            tag_name = f"h{i}"
            for h in soup.find_all(tag_name):
                text = h.get_text(strip=True)
                if text:
                    data["headings"][tag_name].append(text)

        seen_nav = set()
        for region in soup.find_all(["nav", "header"]):
            for a in region.find_all("a", href=True):
                href = urljoin(url, a["href"])
                text = a.get_text(strip=True)
                key = (text, href)
                if key not in seen_nav:
                    seen_nav.add(key)
                    data["nav_links"].append({"text": text, "href": href})

        seen_text = set()
        for tag in soup.find_all(["p", "li", "td", "th"]):
            text = tag.get_text(strip=True)
            if text and text not in seen_text:
                seen_text.add(text)
                data["body_text"].append(text)

        seen_anchor = set()
        for a in soup.find_all("a", href=True):
            href = urljoin(url, a["href"])
            href, _ = urldefrag(href)
            text = a.get_text(strip=True)
            key = (text, href)
            if key not in seen_anchor:
                seen_anchor.add(key)
                data["anchors"].append({"text": text, "href": href})

        for img in soup.find_all("img"):
            src = img.get("src") or img.get("data-src")
            if not src:
                continue
            data["images"].append({
                "src": urljoin(url, src),
                "alt": img.get("alt", ""),
                "width": img.get("width", ""),
                "height": img.get("height", ""),
            })

        for script in soup.find_all("script", type="application/ld+json"):
            if not script.string:
                continue
            try:
                data["json_ld"].append(json.loads(script.string))
            except (json.JSONDecodeError, TypeError):
                pass

        full_text = " ".join(data["body_text"])
        data["word_count"] = len(full_text.split())
        data["image_count"] = len(data["images"])
        data["link_count"] = len(data["anchors"])

        return data, soup

    # ---- crawl loop --------------------------------------------------------
    def crawl(self):
        self.load_robots()
        sitemap_seeds = self.fetch_sitemap_urls()
        self.inspect_homepage()

        seeds = [self.normalize_url(BASE_URL)]
        for u in sitemap_seeds:
            if self.is_internal(u) and not self.is_skippable_asset(u):
                seeds.append(self.normalize_url(u))

        for s in seeds:
            if s not in self.level_map:
                self.level_map[s] = 0
                self.queue.append((s, 0))

        confirmed_over_limit = False

        while self.queue:
            url, level = self.queue.popleft()
            if url in self.visited:
                continue
            self.visited.add(url)

            if len(self.visited) > MAX_PAGES and not confirmed_over_limit:
                logging.warning(
                    f"Reached the {MAX_PAGES}-page limit. "
                    "Pausing crawl to confirm with the user before continuing."
                )
                answer = input(
                    f"\n>>> {MAX_PAGES} pages crawled. Continue crawling beyond "
                    f"this limit? (y/n): "
                ).strip().lower()
                if answer != "y":
                    logging.info("User declined to exceed page limit. Stopping crawl.")
                    break
                confirmed_over_limit = True

            if not self.can_fetch(url):
                logging.info(f"Skipping (robots.txt disallow): {url}")
                self.errors.append({"url": url, "reason": "disallowed_by_robots_txt"})
                continue

            logging.info(f"[L{level}] Fetching: {url}")
            try:
                resp = self.fetch_with_retry(url)
            except requests.RequestException as e:
                logging.error(f"Failed permanently: {url} ({e})")
                self.errors.append({"url": url, "reason": str(e)})
                time.sleep(self.crawl_delay)
                continue

            if resp.status_code == 403:
                logging.warning(f"403 Forbidden for {url}; skipping and continuing crawl.")
                self.errors.append({"url": url, "reason": "HTTP 403"})
                time.sleep(self.crawl_delay)
                continue

            if resp.status_code != 200:
                logging.warning(f"HTTP {resp.status_code} for {url}; skipping.")
                self.errors.append({"url": url, "reason": f"HTTP {resp.status_code}"})
                time.sleep(self.crawl_delay)
                continue

            content_type = resp.headers.get("Content-Type", "")
            if "text/html" not in content_type:
                logging.info(f"Skipping non-HTML content ({content_type}): {url}")
                time.sleep(self.crawl_delay)
                continue

            data, soup = self.parse_page(url, resp.text, level)
            self.pages.append(data)

            linked = []
            for a in soup.find_all("a", href=True):
                href = urljoin(url, a["href"])
                href = self.normalize_url(href)
                if not self.is_internal(href) or self.is_skippable_asset(href):
                    continue
                linked.append(href)
                self.all_urls_seen.add(href)
                if href not in self.level_map:
                    self.level_map[href] = level + 1
                    self.queue.append((href, level + 1))

            self.link_graph[url] = sorted(set(linked))

            for img in data["images"]:
                self.all_images.append({"page_url": url, **img})

            time.sleep(self.crawl_delay)

        logging.info(
            f"Crawl finished. Pages scraped: {len(self.pages)}, "
            f"errors: {len(self.errors)}."
        )

    # ---- output writers -----------------------------------------------
    @staticmethod
    def slugify(url):
        parsed = urlparse(url)
        path = parsed.path.strip("/") or "home"
        slug = re.sub(r"[^a-zA-Z0-9/_-]", "_", path).replace("/", "__")
        return slug[:150] or "home"

    def save_all(self):
        PAGES_DIR.mkdir(parents=True, exist_ok=True)

        # 1. Per-page JSON
        for page in self.pages:
            fname = f"{self.slugify(page['url'])}.json"
            with open(PAGES_DIR / fname, "w", encoding="utf-8") as f:
                json.dump(page, f, ensure_ascii=False, indent=2)

        # 2. Summary JSON
        summary = [
            {
                "url": p["url"],
                "title": p["title"],
                "crawl_level": p["crawl_level"],
                "word_count": p["word_count"],
                "image_count": p["image_count"],
                "link_count": p["link_count"],
                "scraped_at": p["scraped_at"],
            }
            for p in self.pages
        ]
        with open(OUTPUT_DIR / "all_pages_summary.json", "w", encoding="utf-8") as f:
            json.dump(summary, f, ensure_ascii=False, indent=2)

        # 3. CSV index
        with open(OUTPUT_DIR / "all_pages.csv", "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                "url", "title", "crawl_level", "meta_description",
                "word_count", "image_count", "link_count", "scraped_at"
            ])
            for p in self.pages:
                writer.writerow([
                    p["url"], p["title"], p["crawl_level"],
                    p["meta_description"], p["word_count"],
                    p["image_count"], p["link_count"], p["scraped_at"],
                ])

        # 4. Link graph
        with open(OUTPUT_DIR / "link_graph.json", "w", encoding="utf-8") as f:
            json.dump(self.link_graph, f, ensure_ascii=False, indent=2)

        # 5. Images CSV
        with open(OUTPUT_DIR / "images.csv", "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["page_url", "src", "alt", "width", "height"])
            for img in self.all_images:
                writer.writerow([
                    img["page_url"], img["src"], img.get("alt", ""),
                    img.get("width", ""), img.get("height", ""),
                ])

        # 6. All URLs found
        with open(OUTPUT_DIR / "all_urls_found.txt", "w", encoding="utf-8") as f:
            for u in sorted(self.all_urls_seen | self.visited):
                f.write(u + "\n")

        # 7. Errors
        with open(OUTPUT_DIR / "errors.json", "w", encoding="utf-8") as f:
            json.dump(self.errors, f, ensure_ascii=False, indent=2)

        # 8. Human-readable report
        levels = {}
        for p in self.pages:
            levels[p["crawl_level"]] = levels.get(p["crawl_level"], 0) + 1

        report_lines = [
            "NetSol Tech Website Scrape Report",
            "=" * 40,
            f"Generated at: {datetime.now(timezone.utc).isoformat()}",
            f"Base URL: {BASE_URL}",
            "",
            f"Total pages scraped: {len(self.pages)}",
            f"Total errors/skips: {len(self.errors)}",
            f"Total unique URLs discovered: {len(self.all_urls_seen | self.visited)}",
            f"Total images found: {len(self.all_images)}",
            "",
            "Pages per crawl level:",
        ]
        for lvl in sorted(levels):
            report_lines.append(f"  Level {lvl}: {levels[lvl]} page(s)")
        report_lines += ["", "Output files generated in: " + str(OUTPUT_DIR.resolve())]

        with open(OUTPUT_DIR / "REPORT.txt", "w", encoding="utf-8") as f:
            f.write("\n".join(report_lines))

        logging.info(f"All output files written to: {OUTPUT_DIR.resolve()}")


def main():
    setup_logging()
    logging.info("Starting NetSol Tech scraper...")
    scraper = NetSolScraper()
    try:
        scraper.crawl()
    finally:
        scraper.save_all()
    logging.info("Done. See REPORT.txt for a summary.")


if __name__ == "__main__":
    main()