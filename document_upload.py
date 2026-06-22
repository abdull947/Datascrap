#!/usr/bin/env python3
"""
document_upload.py
====================
Handles user-uploaded documents (PDF, Word, or plain text) at runtime:
extracts text, chunks it the same way build_vectorstore.py does, and adds
it into the existing Chroma collection so the chatbot can answer questions
about it alongside the scraped NetSol Tech site content.
"""

from io import BytesIO
from pathlib import Path

from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader
from docx import Document as DocxDocument

# Keep these in sync with build_vectorstore.py so chunking stays consistent
# across the originally-scraped content and anything uploaded later.
CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md"}


def extract_text(filename: str, file_bytes: bytes) -> str:
    """Extract plain text from an uploaded file's raw bytes based on its
    extension. Raises ValueError for unsupported file types."""
    ext = Path(filename).suffix.lower()

    if ext == ".pdf":
        reader = PdfReader(BytesIO(file_bytes))
        pages = [page.extract_text() or "" for page in reader.pages]
        return "\n\n".join(pages)

    if ext == ".docx":
        doc = DocxDocument(BytesIO(file_bytes))
        paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
        return "\n".join(paragraphs)

    if ext in (".txt", ".md"):
        return file_bytes.decode("utf-8", errors="ignore")

    raise ValueError(
        f"Unsupported file type '{ext}'. Supported: "
        f"{', '.join(sorted(SUPPORTED_EXTENSIONS))}"
    )


def chunk_text(text: str, filename: str) -> list[Document]:
    """Split extracted text into overlapping chunks, tagging each chunk
    with metadata so retrieved answers can cite the uploaded file by name."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        separators=["\n\n", "\n", ". ", " ", ""],
    )
    doc = Document(
        page_content=text,
        metadata={
            "source_url": f"uploaded:{filename}",
            "title": filename,
            "crawl_level": -1,
        },
    )
    return splitter.split_documents([doc])


def add_document_to_vectorstore(
    vectorstore: Chroma, filename: str, file_bytes: bytes
) -> int:
    """Full pipeline: extract -> chunk -> embed -> store. Returns the number
    of chunks that were added, so the caller can report it back to the user."""
    text = extract_text(filename, file_bytes)

    if not text.strip():
        raise ValueError(
            "No readable text could be extracted from this file. "
            "If it's a scanned PDF (images only), text extraction won't work."
        )

    chunks = chunk_text(text, filename)
    vectorstore.add_documents(chunks)
    return len(chunks)