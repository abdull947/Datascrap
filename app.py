#!/usr/bin/env python3
from typing import List, Optional, Dict, Any

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

import database
from chatbot_graph import ask, build_graph, get_vectorstore
from document_upload import SUPPORTED_EXTENSIONS, add_document_to_vectorstore

app = FastAPI(title="NetSol Tech Chatbot API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

print("Loading vector store and model... (one-time startup cost)")
graph = build_graph()
vectorstore = get_vectorstore()
database.init_db()
print("Backend ready — listening for requests.")


class ChatMessage(BaseModel):
    role: str
    content: str

class ChatRequest(BaseModel):
    message: str
    history: List[ChatMessage] = []
    conversation_id: Optional[int] = None

class ChatResponse(BaseModel):
    answer: str
    sources: List[str]
    conversation_id: int
    shop_context: Dict[str, Any] = {}   # <-- naya field

class UploadResponse(BaseModel):
    filename: str
    chunks_added: int
    message: str

class ConversationSummary(BaseModel):
    id: int
    title: str
    created_at: str

class ConversationDetail(BaseModel):
    id: int
    messages: List[ChatMessage]


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
    history = [{"role": m.role, "content": m.content} for m in req.history]
    answer, docs, shop_ctx = ask(graph, req.message, history)   # <-- 3 values

    sources = sorted({
        d.metadata.get("source_url", "")
        for d in docs
        if d.metadata.get("source_url")
    })

    conversation_id = req.conversation_id
    if conversation_id is None:
        conversation_id = database.create_conversation(req.message)

    database.add_message(conversation_id, "user", req.message)
    database.add_message(conversation_id, "assistant", answer)

    return ChatResponse(
        answer=answer,
        sources=sources,
        conversation_id=conversation_id,
        shop_context=shop_ctx,          # <-- frontend ko bhejo
    )


@app.get("/api/conversations", response_model=List[ConversationSummary])
def get_conversations():
    return database.list_conversations()


@app.get("/api/conversations/{conversation_id}", response_model=ConversationDetail)
def get_conversation(conversation_id: int):
    messages = database.get_messages(conversation_id)
    if not messages:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return ConversationDetail(
        id=conversation_id,
        messages=[{"role": m["role"], "content": m["content"]} for m in messages],
    )


@app.delete("/api/conversations/{conversation_id}")
def remove_conversation(conversation_id: int):
    database.delete_conversation(conversation_id)
    return {"status": "deleted"}


@app.post("/api/upload", response_model=UploadResponse)
async def upload_document(file: UploadFile = File(...)):
    ext = "." + file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{ext}'. Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}",
        )
    file_bytes = await file.read()
    try:
        chunks_added = add_document_to_vectorstore(vectorstore, file.filename, file_bytes)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return UploadResponse(
        filename=file.filename,
        chunks_added=chunks_added,
        message=f"'{file.filename}' was added to the knowledge base ({chunks_added} chunks). You can now ask questions about it.",
    )