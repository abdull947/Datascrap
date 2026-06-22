#!/usr/bin/env python3
"""
app.py
=======
FastAPI backend for the NetSol Tech chatbot. Wraps the existing LangGraph
RAG pipeline (chatbot_graph.py) behind a small REST API so the React
frontend can talk to it.

Usage:
    pip install fastapi uvicorn
    uvicorn app:app --reload --port 8000
"""

from typing import List

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from chatbot_graph import ask, build_graph

app = FastAPI(title="NetSol Tech Chatbot API")

# Allow the local Vite dev server to call this API.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

print("Loading vector store and model... (one-time startup cost)")
graph = build_graph()
print("Backend ready — listening for requests.")


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    message: str
    history: List[ChatMessage] = []


class ChatResponse(BaseModel):
    answer: str
    sources: List[str]


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
    history = [{"role": m.role, "content": m.content} for m in req.history]
    answer, docs = ask(graph, req.message, history)

    sources = sorted({
        d.metadata.get("source_url", "")
        for d in docs
        if d.metadata.get("source_url")
    })

    return ChatResponse(answer=answer, sources=sources)