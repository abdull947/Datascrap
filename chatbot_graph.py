#!/usr/bin/env python3
"""
chatbot_graph.py
==================
Defines the LangGraph RAG (retrieve -> generate) flow for the NetSol Tech
chatbot. Uses the Chroma vector store built by build_vectorstore.py and
Google Gemini for both embeddings (query side) and answer generation.
"""

from typing import List, TypedDict

from dotenv import load_dotenv
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings
from langgraph.graph import END, START, StateGraph

load_dotenv()

# ----------------------------------------------------------------------------
# CONFIG
# ----------------------------------------------------------------------------
PERSIST_DIR = "chroma_db"
COLLECTION_NAME = "netsol_site"
EMBEDDING_MODEL = "gemini-embedding-001"
CHAT_MODEL = "gemini-2.5-flash"   # fast + cheap; swap for "gemini-3-pro-preview" for stronger answers
TOP_K = 8

SYSTEM_PROMPT = """You are a helpful assistant answering questions about NetSol \
Technologies, using ONLY the context provided below (scraped from the \
official NetSol Tech website, https://netsoltech.com).

Rules:
- Only use information found in the context. Never invent facts.
- If the answer isn't in the context, say you don't have that information \
and suggest the user check the official NetSol Tech website directly.
- Reply in the same language/style the user used (English or Roman Urdu).
- Be concise and clear."""


class ChatState(TypedDict):
    question: str
    history: List[dict]          # list of {"role": "user"/"assistant", "content": str}
    context_docs: List[Document]
    answer: str


# ----------------------------------------------------------------------------
# COMPONENTS
# ----------------------------------------------------------------------------
def get_vectorstore() -> Chroma:
    embeddings = GoogleGenerativeAIEmbeddings(model=EMBEDDING_MODEL)
    return Chroma(
        collection_name=COLLECTION_NAME,
        embedding_function=embeddings,
        persist_directory=PERSIST_DIR,
    )


def make_retrieve_node(vectorstore: Chroma):
    def retrieve_node(state: ChatState) -> ChatState:
        # Combine the last couple of turns with the current question so that
        # follow-up questions ("what about its founder?") still retrieve
        # relevant chunks, not just based on the short new question alone.
        recent_turns = state.get("history", [])[-4:]
        recent_text = " ".join(turn["content"] for turn in recent_turns)
        search_query = f"{recent_text} {state['question']}".strip()

        docs = vectorstore.similarity_search(search_query, k=TOP_K)
        return {**state, "context_docs": docs}
    return retrieve_node


def make_generate_node(llm: ChatGoogleGenerativeAI):
    def generate_node(state: ChatState) -> ChatState:
        context_text = "\n\n---\n\n".join(
            f"Source: {d.metadata.get('source_url', 'unknown')}\n{d.page_content}"
            for d in state["context_docs"]
        )

        # Include the last few turns so the model can resolve references
        # like "it", "their CEO", "that product", etc.
        recent_turns = state.get("history", [])[-6:]
        history_text = "\n".join(
            f"{turn['role'].capitalize()}: {turn['content']}" for turn in recent_turns
        )

        prompt = (
            f"{SYSTEM_PROMPT}\n\n"
            f"Conversation so far:\n{history_text if history_text else '(none yet)'}\n\n"
            f"Context:\n{context_text}\n\n"
            f"Question: {state['question']}\n\n"
            f"Answer:"
        )
        response = llm.invoke(prompt)
        return {**state, "answer": response.content}
    return generate_node


def build_graph():
    vectorstore = get_vectorstore()
    llm = ChatGoogleGenerativeAI(model=CHAT_MODEL, temperature=0.2)

    graph = StateGraph(ChatState)
    graph.add_node("retrieve", make_retrieve_node(vectorstore))
    graph.add_node("generate", make_generate_node(llm))
    graph.add_edge(START, "retrieve")
    graph.add_edge("retrieve", "generate")
    graph.add_edge("generate", END)

    return graph.compile()


def ask(graph, question: str, history: List[dict] | None = None):
    """Run one question through the graph. Returns (answer, source_docs)."""
    result = graph.invoke({
        "question": question,
        "history": history or [],
        "context_docs": [],
        "answer": "",
    })
    return result["answer"], result["context_docs"]
