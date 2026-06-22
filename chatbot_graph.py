#!/usr/bin/env python3
"""
chatbot_graph.py  (updated)
"""

from typing import List, TypedDict
import os, json

from dotenv import load_dotenv
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings
from langgraph.graph import END, START, StateGraph
from tavily import TavilyClient

import database

load_dotenv()

# ─── CONFIG ───────────────────────────────────────────────────────────────────
PERSIST_DIR      = "chroma_db"
COLLECTION_NAME  = "netsol_site"
EMBEDDING_MODEL  = "gemini-embedding-001"
CHAT_MODEL       = "gemini-2.5-flash"
TOP_K            = 8
TOP_K_WEB        = 4

SYSTEM_PROMPT = """You are a helpful assistant for NetSol Technologies. You \
have two sources of information: (1) the NetSol Tech knowledge base \
(scraped from https://netsoltech.com and any documents the user uploaded), \
and (2) live web search results.

Rules:
- Prefer the NetSol knowledge base for anything about NetSol Technologies \
itself (products, services, history, leadership, offices, etc.).
- Use the web search results for general knowledge or current events.
- Never invent facts. If neither source answers the question, say so plainly.
- Never mention "web search" or "knowledge base" as the source of your answer.
- Answer EXACTLY what was asked — nothing more.
- Reply in the same language/style the user used (English or Roman Urdu).
- Keep answers concise but COMPLETE. Never cut off mid-sentence.
- Do not repeat the question back before answering. Get straight to the point.

SHOP DATA RULES (when shop_context is provided):
- Use the shop_context JSON to answer questions about products, weekly sales, \
profit, stock, categories, etc.
- Format numbers cleanly (e.g. "Rs. 12,450" not "12450.0").
- If user asks for a graph, respond with exactly this JSON and nothing else:
  {"graph": true, "data": <the category data array from shop_context>}
- For product-specific queries, mention product name, weekly sold, \
and weekly profit clearly.
"""


# ─── SHOP INTENT DETECTION ────────────────────────────────────────────────────
_SHOP_KEYWORDS = [
    "profit", "sell", "bikna", "bika", "weekly", "stock", "product",
    "category", "item", "daal", "chawal", "tel", "masala", "chai",
    "grocery", "kirayana", "sabse zyada", "top", "graph", "chart",
    "atta", "cheeni", "ghee", "soap", "shampoo", "achar", "namak",
    "kitna", "total", "report", "summary", "low stock", "kam stock",
]

def _is_shop_query(question: str) -> bool:
    q = question.lower()
    return any(kw in q for kw in _SHOP_KEYWORDS)


def _get_shop_context(question: str) -> dict:
    """
    Question ke hisaab se relevant shop data fetch karo
    aur ek dict mein return karo jo LLM ko diya jayega.
    """
    q = question.lower()
    ctx = {}

    # Graph request
    if any(w in q for w in ["graph", "chart", "plot"]):
        ctx["graph_data"] = database.get_all_products_for_graph()
        ctx["intent"] = "graph"
        return ctx

    # Low stock
    if any(w in q for w in ["low stock", "kam stock", "khatam", "reorder"]):
        ctx["low_stock"] = database.get_low_stock_products(10)
        ctx["intent"] = "low_stock"
        return ctx

    # Top selling / most sold
    if any(w in q for w in ["sabse zyada bika", "top selling", "most sold", "best seller"]):
        ctx["top_selling"] = database.get_top_selling_products(10)
        ctx["intent"] = "top_selling"
        return ctx

    # Top profit
    if any(w in q for w in ["sabse zyada profit", "top profit", "most profit", "highest profit"]):
        ctx["top_profit"] = database.get_top_profit_products(10)
        ctx["intent"] = "top_profit"
        return ctx

    # Category-specific query
    categories = ["anaaj", "daal", "tel", "mitha", "masala", "chai",
                  "dairy", "achar", "jam", "sauce", "safai", "shampoo", "dental"]
    for cat in categories:
        if cat in q:
            ctx["category_data"] = database.get_weekly_by_category(cat)
            ctx["intent"] = "category"
            return ctx

    # Product-specific query — extract keyword
    stop_words = {"ka", "ki", "ke", "kya", "hai", "ha", "kitna", "weekly",
                  "profit", "sell", "sold", "stock", "price", "bata", "batao"}
    words = [w for w in q.split() if w not in stop_words and len(w) > 2]
    if words:
        keyword = max(words, key=len)  # longest word likely the product name
        results = database.get_product_info(keyword)
        if results:
            ctx["product_data"] = results
            ctx["intent"] = "product"
            return ctx

    # Fallback: general summary
    ctx["summary"] = database.get_shop_summary()
    ctx["intent"] = "summary"
    return ctx


# ─── STATE ────────────────────────────────────────────────────────────────────
class ChatState(TypedDict):
    question:     str
    history:      List[dict]
    context_docs: List[Document]
    web_results:  List[dict]
    shop_context: dict
    answer:       str


# ─── NODES ────────────────────────────────────────────────────────────────────
def get_vectorstore() -> Chroma:
    embeddings = GoogleGenerativeAIEmbeddings(model=EMBEDDING_MODEL)
    return Chroma(
        collection_name=COLLECTION_NAME,
        embedding_function=embeddings,
        persist_directory=PERSIST_DIR,
    )


def make_retrieve_node(vectorstore: Chroma):
    def retrieve_node(state: ChatState) -> ChatState:
        recent_turns = state.get("history", [])[-4:]
        recent_text  = " ".join(t["content"] for t in recent_turns)
        query        = f"{recent_text} {state['question']}".strip()
        docs         = vectorstore.similarity_search(query, k=TOP_K)
        return {"context_docs": docs}
    return retrieve_node


def make_web_search_node(tavily_client: TavilyClient):
    def web_search_node(state: ChatState) -> ChatState:
        try:
            resp    = tavily_client.search(query=state["question"],
                                           max_results=TOP_K_WEB,
                                           include_answer=False)
            results = [{"title":   r.get("title", ""),
                        "url":     r.get("url", ""),
                        "content": r.get("content", "")}
                       for r in resp.get("results", [])]
        except Exception as e:
            print(f"[web_search_node] failed: {e}")
            results = []
        return {"web_results": results}
    return web_search_node


def make_shop_node():
    def shop_node(state: ChatState) -> ChatState:
        if _is_shop_query(state["question"]):
            ctx = _get_shop_context(state["question"])
        else:
            ctx = {}
        return {"shop_context": ctx}
    return shop_node


def make_generate_node(llm: ChatGoogleGenerativeAI):
    def generate_node(state: ChatState) -> ChatState:
        # NetSol KB context
        context_text = "\n\n---\n\n".join(
            f"Source: {d.metadata.get('source_url','unknown')}\n{d.page_content}"
            for d in state["context_docs"]
        )

        # Web results
        web_results = state.get("web_results", [])
        web_text    = "\n\n---\n\n".join(
            f"Title: {r['title']}\nURL: {r['url']}\n{r['content']}"
            for r in web_results
        ) if web_results else "(no web results)"

        # Shop context
        shop_ctx  = state.get("shop_context", {})
        shop_text = json.dumps(shop_ctx, ensure_ascii=False, indent=2) if shop_ctx else ""

        # Conversation history
        recent_turns = state.get("history", [])[-6:]
        history_text = "\n".join(
            f"{t['role'].capitalize()}: {t['content']}" for t in recent_turns
        )

        prompt = (
            f"{SYSTEM_PROMPT}\n\n"
            f"Conversation so far:\n{history_text if history_text else '(none yet)'}\n\n"
        )
        if shop_text:
            prompt += f"Shop Data (JSON):\n{shop_text}\n\n"

        prompt += (
            f"NetSol knowledge base context:\n{context_text}\n\n"
            f"Live web search results:\n{web_text}\n\n"
            f"Question: {state['question']}\n\n"
            f"Answer:"
        )

        response = llm.invoke(prompt)
        return {"answer": response.content}
    return generate_node


# ─── BUILD GRAPH ──────────────────────────────────────────────────────────────
def build_graph():
    vectorstore    = get_vectorstore()
    tavily_client  = TavilyClient(api_key=os.getenv("TAVILY_API_KEY"))
    llm            = ChatGoogleGenerativeAI(
        model=CHAT_MODEL,
        temperature=0.2,
        max_output_tokens=1024,
    )

    graph = StateGraph(ChatState)
    graph.add_node("retrieve",   make_retrieve_node(vectorstore))
    graph.add_node("web_search", make_web_search_node(tavily_client))
    graph.add_node("shop",       make_shop_node())
    graph.add_node("generate",   make_generate_node(llm))

    graph.add_edge(START,        "retrieve")
    graph.add_edge(START,        "web_search")
    graph.add_edge(START,        "shop")
    graph.add_edge("retrieve",   "generate")
    graph.add_edge("web_search", "generate")
    graph.add_edge("shop",       "generate")
    graph.add_edge("generate",   END)

    return graph.compile()


def ask(graph, question: str, history=None):
    result = graph.invoke({
        "question":     question,
        "history":      history or [],
        "context_docs": [],
        "web_results":  [],
        "shop_context": {},
        "answer":       "",
    })
    return result["answer"], result["context_docs"], result.get("shop_context", {})