#!/usr/bin/env python3
"""
build_vectorstore.py
=====================
Reads the scraped NetSol Tech page JSON files (produced by netsol_scraper.py),
turns each page into clean text, splits it into overlapping chunks, generates
OpenAI embeddings, and persists everything into a local Chroma vector store.

Run this ONCE after scraping (and again any time the scraped data changes).

Usage:
    pip install langchain langchain-openai langchain-chroma chromadb python-dotenv
    python3 build_vectorstore.py
"""

import json
import os
from pathlib import Path

from dotenv import load_dotenv
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_core.documents import Document
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langchain_chroma import Chroma

# ----------------------------------------------------------------------------
# CONFIG
# ----------------------------------------------------------------------------
load_dotenv()  # reads OPENAI_API_KEY from .env

PAGES_DIR = Path("netsol_scraped_data/pages")
PERSIST_DIR = "chroma_db"
COLLECTION_NAME = "netsol_site"

CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150
EMBEDDING_MODEL = "gemini-embedding-001"


def flatten_json_ld(data, _depth: int = 0) -> list[str]:
    """Turn a JSON-LD block (dicts/lists of org info, addresses, etc.) into
    readable 'key: value' lines so this structured data gets embedded too."""
    lines = []
    if _depth > 6:
        return lines
    if isinstance(data, dict):
        for key, value in data.items():
            if key in ("@context", "@type", "@id"):
                continue
            if isinstance(value, (dict, list)):
                lines.extend(flatten_json_ld(value, _depth + 1))
            elif value:
                lines.append(f"{key}: {value}")
    elif isinstance(data, list):
        for item in data:
            lines.extend(flatten_json_ld(item, _depth + 1))
    return lines


def page_to_text(page: dict) -> str:
    """Combine the useful fields of a scraped page into one clean text block.
    Pulls from every form of scraped data: visible text, meta tags, social
    card tags, image descriptions, and structured (JSON-LD) data."""
    parts = []

    if page.get("title"):
        parts.append(f"Title: {page['title']}")

    if page.get("meta_description"):
        parts.append(f"Description: {page['meta_description']}")

    if page.get("meta_keywords"):
        parts.append(f"Keywords: {page['meta_keywords']}")

    og_tags = page.get("og_tags", {})
    if og_tags:
        og_text = "; ".join(f"{k}: {v}" for k, v in og_tags.items())
        parts.append(f"Open Graph info: {og_text}")

    twitter_tags = page.get("twitter_tags", {})
    if twitter_tags:
        tw_text = "; ".join(f"{k}: {v}" for k, v in twitter_tags.items())
        parts.append(f"Twitter card info: {tw_text}")

    headings = page.get("headings", {})
    for level in ["h1", "h2", "h3", "h4", "h5", "h6"]:
        for h in headings.get(level, []):
            parts.append(h)

    body_text = page.get("body_text", [])
    parts.extend(body_text)

    # Image alt text often describes visual content (offices, team photos,
    # products, diagrams) that never appears anywhere in the visible text.
    image_alts = [
        img.get("alt", "").strip()
        for img in page.get("images", [])
        if img.get("alt", "").strip()
    ]
    if image_alts:
        parts.append("Image descriptions on this page: " + "; ".join(image_alts))

    # Structured data (JSON-LD) often holds facts that never appear in the
    # visible body text, e.g. organization name, address, phone, founder.
    for block in page.get("json_ld", []):
        ld_lines = flatten_json_ld(block)
        if ld_lines:
            parts.append("Company/organization details: " + "; ".join(ld_lines))

    return "\n".join(p for p in parts if p)


def load_documents() -> list[Document]:
    if not PAGES_DIR.exists():
        raise FileNotFoundError(
            f"Couldn't find {PAGES_DIR}. Copy the scraper's 'pages' folder "
            f"into data/netsol_scraped_data/pages first."
        )

    documents = []
    json_files = sorted(PAGES_DIR.glob("*.json"))
    print(f"Found {len(json_files)} scraped page file(s).")

    for path in json_files:
        with open(path, "r", encoding="utf-8") as f:
            page = json.load(f)

        text = page_to_text(page)
        if not text.strip():
            continue

        documents.append(
            Document(
                page_content=text,
                metadata={
                    "source_url": page.get("url", ""),
                    "title": page.get("title") or "",
                    "crawl_level": page.get("crawl_level", -1),
                },
            )
        )

    print(f"Built {len(documents)} document(s) from scraped pages.")
    return documents


def chunk_documents(documents: list[Document]) -> list[Document]:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        separators=["\n\n", "\n", ". ", " ", ""],
    )
    chunks = splitter.split_documents(documents)
    print(f"Split into {len(chunks)} chunk(s) "
          f"(chunk_size={CHUNK_SIZE}, overlap={CHUNK_OVERLAP}).")
    return chunks


def build_vectorstore(chunks: list[Document]):
    if not (os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")):
        raise EnvironmentError(
            "GOOGLE_API_KEY (or GEMINI_API_KEY) not found. Put it in a .env "
            "file in this folder:\n"
            "GOOGLE_API_KEY=AIza...\n"
        )

    embeddings = GoogleGenerativeAIEmbeddings(model=EMBEDDING_MODEL)

    print("Generating embeddings and writing to Chroma (this calls the Gemini API)...")
    vectorstore = Chroma.from_documents(
        documents=chunks,
        embedding=embeddings,
        collection_name=COLLECTION_NAME,
        persist_directory=PERSIST_DIR,
    )
    print(f"Done. Vector store saved at: {Path(PERSIST_DIR).resolve()}")
    return vectorstore


def main():
    documents = load_documents()
    if not documents:
        print("No documents found — nothing to embed. Check your data folder path.")
        return

    chunks = chunk_documents(documents)
    build_vectorstore(chunks)


if __name__ == "__main__":
    main()
