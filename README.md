# 🤖 NetSol Chatbot

An intelligent RAG-based chatbot for **NetSol Technologies** that answers questions grounded in [netsoltech.com](https://netsoltech.com). Built with **LangGraph**, **Google Gemini**, **Tavily**, **FastAPI**, and **React**.

---

## ✨ Features

- 🔍 **RAG Pipeline** — Retrieves relevant context from a scraped NetSol knowledge base before generating answers
- 🌐 **Live Web Search** — Uses Tavily to fetch real-time web results for questions not covered by the knowledge base
- 🛒 **Shop Analytics** — Built-in kirayana store dataset (300 products) with weekly sales & profit tracking
- 📊 **Dynamic Charts** — Ask "graph banao" and get an instant bar chart of weekly sales & profit by category
- 💬 **Conversation History** — Full chat history stored in SQLite with sidebar navigation
- 📎 **Document Upload** — Upload PDF, DOCX, or TXT files to extend the knowledge base on the fly
- 🧠 **LangGraph Flow** — Parallel retrieve + web search + shop data nodes feeding into a single generate node
- 🗂️ **Multi-turn Context** — Resolves follow-up questions using conversation history

---

## 🧱 Tech Stack

| Layer | Technology |
|---|---|
| **LLM** | Google Gemini 2.5 Flash |
| **Embeddings** | Google `gemini-embedding-001` |
| **Orchestration** | LangGraph (StateGraph) |
| **Vector Store** | Chroma DB |
| **Web Search** | Tavily API |
| **Backend** | FastAPI + Uvicorn |
| **Database** | SQLite (via Python `sqlite3`) |
| **Frontend** | React + Vite |
| **Charts** | Recharts |

---

## 🗂️ Project Structure

```
Datascrap/
├── app.py                  # FastAPI backend — REST API endpoints
├── chatbot_graph.py        # LangGraph RAG pipeline (retrieve → web search → shop → generate)
├── database.py             # SQLite — conversations, messages, shop products
├── build_vectorstore.py    # One-time script to scrape & embed netsoltech.com
├── netsol_scrapper.py      # Web scraper for NetSol Tech website
├── document_upload.py      # Handles PDF/DOCX/TXT uploads into vector store
├── chat_history.db         # SQLite database (auto-created, gitignored)
├── chroma_db/              # Chroma vector store (auto-created, gitignored)
├── .env                    # API keys (gitignored)
└── frontend/
    ├── src/
    │   ├── App.jsx         # Main React UI with chat + graph rendering
    │   └── index.css       # Styling
    └── package.json
```

---

## ⚙️ Setup & Installation

### Prerequisites
- Python 3.10+
- Node.js 18+
- Google Gemini API key
- Tavily API key

### 1. Clone the repo
```bash
git clone https://github.com/abdull947/Datascrap.git
cd Datascrap
```

### 2. Create virtual environment
```bash
python -m venv venv

# Windows
venv\Scripts\activate

# Mac/Linux
source venv/bin/activate
```

### 3. Install Python dependencies
```bash
pip install fastapi uvicorn langchain langchain-chroma langchain-google-genai langgraph tavily-python python-dotenv chromadb pypdf python-docx
```

### 4. Setup environment variables
Create a `.env` file in the root directory:
```env
GOOGLE_API_KEY=your_google_gemini_api_key
TAVILY_API_KEY=your_tavily_api_key
```

### 5. Build the vector store (one-time)
```bash
python build_vectorstore.py
```

### 6. Start the backend
```bash
uvicorn app:app --reload --port 8000
```

### 7. Start the frontend
```bash
cd frontend
npm install
npm run dev
```

### 8. Open the app
Visit `http://localhost:5173` in your browser.

---

## 🔄 LangGraph Pipeline

```
User Question
      │
      ├──────────────────┬─────────────────────┐
      ▼                  ▼                     ▼
  [retrieve]        [web_search]           [shop]
  Chroma DB         Tavily API         SQLite Products
      │                  │                     │
      └──────────────────┴─────────────────────┘
                         │
                    [generate]
                  Gemini 2.5 Flash
                         │
                      Answer
```

All three nodes run in **parallel** from START and feed into the `generate` node.

---

## 💬 Example Queries

| Query | Response Type |
|---|---|
| "NetSol k products kya hain?" | RAG answer from knowledge base |
| "Salim Ghauri kaun hain?" | RAG + web search |
| "Basmati Chawal ka weekly profit?" | Shop DB query |
| "Sabse zyada bikne wala item?" | Top selling product |
| "Weekly profit ka graph banao" | Bar chart (Recharts) |
| "Daal category ka total sold?" | Category summary |

---

## 📊 Shop Analytics

The chatbot includes a **300-product kirayana store** dataset seeded into SQLite with:

- Product name, category, unit
- Buy price & sell price
- Stock quantity & reorder level
- Supplier info
- **Weekly sold** & **weekly profit**

Supported natural language queries:
- Total weekly profit/sales summary
- Per-category breakdown
- Per-product detail
- Low stock alerts
- Top selling / most profitable products
- **Visual bar chart** on request

---

## 🔑 API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/health` | Health check |
| `POST` | `/api/chat` | Send a message |
| `GET` | `/api/conversations` | List all conversations |
| `GET` | `/api/conversations/{id}` | Get conversation messages |
| `DELETE` | `/api/conversations/{id}` | Delete a conversation |
| `POST` | `/api/upload` | Upload a document |

---

## 🔒 Environment Variables

| Variable | Description |
|---|---|
| `GOOGLE_API_KEY` | Google Gemini API key |
| `TAVILY_API_KEY` | Tavily web search API key |

---

## 📄 License

MIT License — free to use and modify.
