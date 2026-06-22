import { useEffect, useRef, useState } from 'react'
import { Paperclip, Plus, MessageSquare, Trash2 } from 'lucide-react'
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid,
  Tooltip, Legend, ResponsiveContainer
} from 'recharts'

const API_BASE = 'http://localhost:8000/api'
const CHAT_URL = `${API_BASE}/chat`
const UPLOAD_URL = `${API_BASE}/upload`
const CONVERSATIONS_URL = `${API_BASE}/conversations`

// ─── Graph Component ──────────────────────────────────────────────────────────
function ShopChart({ data }) {
  if (!data || data.length === 0) return null
  return (
    <div style={{
      background: 'var(--bg-secondary, #1e1e2e)',
      border: '1px solid var(--border, #333)',
      borderRadius: '12px',
      padding: '16px',
      marginTop: '8px',
    }}>
      <p style={{ marginBottom: '12px', fontWeight: 600, fontSize: '14px' }}>
        📊 Weekly Sales &amp; Profit by Category
      </p>
      <ResponsiveContainer width="100%" height={300}>
        <BarChart data={data} margin={{ top: 4, right: 16, left: 0, bottom: 60 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#333" />
          <XAxis
            dataKey="category"
            tick={{ fill: '#aaa', fontSize: 11 }}
            angle={-40}
            textAnchor="end"
            interval={0}
          />
          <YAxis tick={{ fill: '#aaa', fontSize: 11 }} />
          <Tooltip
            contentStyle={{ background: '#1e1e2e', border: '1px solid #444', borderRadius: 8 }}
            formatter={(val, name) =>
              name === 'weekly_profit' ? [`Rs. ${val.toLocaleString()}`, 'Weekly Profit'] : [val, 'Weekly Sold']
            }
          />
          <Legend wrapperStyle={{ paddingTop: 16, fontSize: 12 }} />
          <Bar dataKey="weekly_sold"   name="Weekly Sold"   fill="#6c8ebf" radius={[4,4,0,0]} />
          <Bar dataKey="weekly_profit" name="Weekly Profit" fill="#82ca9d" radius={[4,4,0,0]} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}

// ─── Message bubble with optional chart ──────────────────────────────────────
function MessageBubble({ m }) {
  const graphData = m.shop_context?.graph_data || null

  return (
    <div className={`row ${m.role}`}>
      <div className={`bubble ${m.role}${m.isError ? ' error' : ''}`}>
        <p>{m.content}</p>
        {m.role === 'assistant' && graphData && (
          <ShopChart data={graphData} />
        )}
      </div>
    </div>
  )
}

// ─── Main App ─────────────────────────────────────────────────────────────────
function App() {
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [conversations, setConversations] = useState([])
  const [activeConversationId, setActiveConversationId] = useState(null)
  const bottomRef = useRef(null)
  const fileInputRef = useRef(null)

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, loading])

  useEffect(() => {
    refreshConversations()
  }, [])

  const refreshConversations = async () => {
    try {
      const res = await fetch(CONVERSATIONS_URL)
      if (!res.ok) return
      const data = await res.json()
      setConversations(data)
    } catch {}
  }

  const startNewChat = () => {
    setActiveConversationId(null)
    setMessages([])
  }

  const openConversation = async (id) => {
    if (id === activeConversationId) return
    try {
      const res = await fetch(`${CONVERSATIONS_URL}/${id}`)
      if (!res.ok) throw new Error('Could not load conversation')
      const data = await res.json()
      setActiveConversationId(id)
      setMessages(data.messages)
    } catch {}
  }

  const deleteConversation = async (id, e) => {
    e.stopPropagation()
    try {
      await fetch(`${CONVERSATIONS_URL}/${id}`, { method: 'DELETE' })
      setConversations((prev) => prev.filter((c) => c.id !== id))
      if (id === activeConversationId) startNewChat()
    } catch {}
  }

  const sendMessage = async () => {
    const text = input.trim()
    if (!text || loading) return

    const userMessage = { role: 'user', content: text }
    const nextMessages = [...messages, userMessage]
    setMessages(nextMessages)
    setInput('')
    setLoading(true)

    try {
      const history = messages.map((m) => ({ role: m.role, content: m.content }))
      const res = await fetch(CHAT_URL, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          message: text,
          history,
          conversation_id: activeConversationId,
        }),
      })
      if (!res.ok) throw new Error(`Server responded with ${res.status}`)
      const data = await res.json()

      // Assistant message mein shop_context bhi store karo
      setMessages([
        ...nextMessages,
        {
          role: 'assistant',
          content: data.answer,
          shop_context: data.shop_context || {},
        },
      ])

      if (activeConversationId === null) {
        setActiveConversationId(data.conversation_id)
      }
      refreshConversations()
    } catch (err) {
      setMessages([
        ...nextMessages,
        {
          role: 'assistant',
          content: `Connection error: ${err.message}. Make sure the backend is running.`,
          isError: true,
        },
      ])
    } finally {
      setLoading(false)
    }
  }

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      sendMessage()
    }
  }

  const handleFilePicked = async (e) => {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file || uploading) return

    setUploading(true)
    setMessages((prev) => [
      ...prev,
      { role: 'user', content: `📎 Uploading "${file.name}"...` },
    ])

    try {
      const formData = new FormData()
      formData.append('file', file)
      const res = await fetch(UPLOAD_URL, { method: 'POST', body: formData })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || `Server responded with ${res.status}`)
      setMessages((prev) => [...prev, { role: 'assistant', content: data.message }])
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        { role: 'assistant', content: `Upload failed: ${err.message}`, isError: true },
      ])
    } finally {
      setUploading(false)
    }
  }

  return (
    <div className="layout">
      <aside className="sidebar">
        <button className="new-chat-button" onClick={startNewChat}>
          <Plus size={16} />
          New chat
        </button>
        <div className="conversation-list">
          {conversations.map((c) => (
            <div
              key={c.id}
              className={`conversation-item${c.id === activeConversationId ? ' active' : ''}`}
              onClick={() => openConversation(c.id)}
            >
              <MessageSquare size={15} className="conversation-icon" />
              <span className="conversation-title">{c.title}</span>
              <button
                className="conversation-delete"
                onClick={(e) => deleteConversation(c.id, e)}
                title="Delete conversation"
              >
                <Trash2 size={14} />
              </button>
            </div>
          ))}
        </div>
      </aside>

      <div className="app">
        <header className="header">
          <div className="brand">
            <span className="brand-mark">N</span>
            <div>
              <h1>NetSol Assistant</h1>
              <p>Answers grounded in netsoltech.com</p>
            </div>
          </div>
        </header>

        <main className="chat">
          {messages.length === 0 && (
            <div className="empty-state">
              <span className="empty-mark">N</span>
              <h2>Ask me anything about NetSol Tech</h2>
              <p>Products, services, and insights — sourced straight from the website. You can also upload a document to ask about it.</p>
            </div>
          )}

          {messages.map((m, i) => (
            <MessageBubble key={i} m={m} />
          ))}

          {(loading || uploading) && (
            <div className="row assistant">
              <div className="bubble assistant thinking">
                <span className="dot" />
                <span className="dot" />
                <span className="dot" />
              </div>
            </div>
          )}

          <div ref={bottomRef} />
        </main>

        <footer className="composer">
          <input
            type="file"
            ref={fileInputRef}
            onChange={handleFilePicked}
            accept=".pdf,.docx,.txt,.md"
            style={{ display: 'none' }}
          />
          <button
            type="button"
            className="attach-button"
            onClick={() => fileInputRef.current?.click()}
            disabled={uploading || loading}
            title="Upload a document"
          >
            <Paperclip size={18} />
          </button>
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Message NetSol Assistant..."
            rows={1}
          />
          <button onClick={sendMessage} disabled={loading || !input.trim()}>
            Send
          </button>
        </footer>
      </div>
    </div>
  )
}

export default App