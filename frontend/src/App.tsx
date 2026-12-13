import React, { useEffect, useRef, useState } from "react";
import { A2UIRenderer, A2UISurfaceState } from "./a2ui/A2UIRenderer";
import { streamAGUIChat } from "./agui/client";

interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  text: string;
  surface?: A2UISurfaceState;
  streaming?: boolean;
  error?: string;
}

const STARTER_PROMPTS = [
  "What are the safety procedures for equipment lockout?",
  "Summarize the latest manufacturing SOP updates.",
  "Which documents require approval in Manufacturing?",
];

export default function App() {
  const [token, setToken] = useState<string>("");
  const [username, setUsername] = useState("operator1");
  const [password, setPassword] = useState("Password123!");
  const [authError, setAuthError] = useState("");
  const [authLoading, setAuthLoading] = useState(false);

  const [query, setQuery] = useState("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [loading, setLoading] = useState(false);
  const [threadId, setThreadId] = useState<string>(() => crypto.randomUUID());

  const [docs, setDocs] = useState<any[]>([]);
  const [docError, setDocError] = useState("");
  const [uploadTitle, setUploadTitle] = useState("");
  const [uploadDept, setUploadDept] = useState("Manufacturing");
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [uploadStatus, setUploadStatus] = useState("");
  const [uploading, setUploading] = useState(false);

  const abortRef = useRef<AbortController | null>(null);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const handleAuth = async (mode: "login" | "register") => {
    setAuthError("");
    setAuthLoading(true);
    try {
      const res = await fetch(`/api/auth/${mode}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(
          mode === "register"
            ? {
                username,
                password,
                roles: ["Employee", "Document manager", "Approver"],
                departments: ["Manufacturing"],
              }
            : { username, password }
        ),
      });
      const data = await res.json();
      if (!res.ok) {
        setAuthError(data.detail || "Authentication failed");
        return;
      }
      if (mode === "register") {
        await handleAuth("login");
        return;
      }
      setToken(data.access_token);
      fetchDocs(data.access_token);
    } catch {
      setAuthError("Network error while authenticating");
    } finally {
      setAuthLoading(false);
    }
  };

  const fetchDocs = async (tok = token) => {
    if (!tok) return;
    try {
      const res = await fetch("/api/documents", {
        headers: { Authorization: `Bearer ${tok}` },
      });
      if (res.ok) {
        const data = await res.json();
        setDocs(data.documents || []);
      }
    } catch {
      // ignore fetch errors
    }
  };

  const handleTransition = async (
    versionId: string,
    newStatus: "Approved" | "Draft"
  ) => {
    setDocError("");
    try {
      const res = await fetch(`/api/documents/${versionId}/transition`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ new_status: newStatus }),
      });
      if (!res.ok) {
        let detail = `Transition failed (HTTP ${res.status})`;
        try {
          const data = await res.json();
          detail = data.detail || detail;
        } catch {
          // ignore
        }
        setDocError(detail);
        return;
      }
      await fetchDocs();
    } catch {
      setDocError("Network error while updating document status");
    }
  };

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!uploadFile || !uploadTitle.trim() || uploading) return;
    setUploading(true);
    setUploadStatus("Uploading & running hybrid OCR...");
    try {
      const form = new FormData();
      form.append("file", uploadFile);
      form.append("title", uploadTitle.trim());
      form.append("department", uploadDept.trim() || "Manufacturing");
      const res = await fetch("/api/documents/upload", {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
        body: form,
      });
      const data = await res.json();
      if (!res.ok) {
        setUploadStatus(`Error: ${data.detail || "Upload failed"}`);
        return;
      }
      setUploadStatus(
        `Indexed (${data.approval_status}, ${data.page_count} pages)`
      );
      setUploadTitle("");
      setUploadFile(null);
      fetchDocs();
    } catch {
      setUploadStatus("Error: Network failure during upload");
    } finally {
      setUploading(false);
    }
  };

  const sendMessageText = async (textToSend: string) => {
    const trimmed = textToSend.trim();
    if (!trimmed || loading) return;

    const userMsg: ChatMessage = {
      id: crypto.randomUUID(),
      role: "user",
      text: trimmed,
    };
    const assistantId = crypto.randomUUID();
    setMessages((prev) => [
      ...prev,
      userMsg,
      { id: assistantId, role: "assistant", text: "", streaming: true },
    ]);
    setQuery("");
    setLoading(true);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      await streamAGUIChat(
        {
          message: trimmed,
          token,
          threadId,
          signal: controller.signal,
        },
        {
          onTextDelta: (delta) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId ? { ...m, text: m.text + delta } : m
              )
            );
          },
          onSurfaceUpdate: (surface) => {
            setMessages((prev) =>
              prev.map((m) => (m.id === assistantId ? { ...m, surface } : m))
            );
          },
          onRunError: (error) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId ? { ...m, error, streaming: false } : m
              )
            );
          },
          onRunFinished: () => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId ? { ...m, streaming: false } : m
              )
            );
          },
        }
      );
    } catch (err: any) {
      if (err?.name !== "AbortError") {
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantId
              ? { ...m, error: "Connection interrupted", streaming: false }
              : m
          )
        );
      }
    } finally {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantId ? { ...m, streaming: false } : m
        )
      );
      setLoading(false);
      abortRef.current = null;
    }
  };

  const sendChat = async (e: React.FormEvent) => {
    e.preventDefault();
    await sendMessageText(query);
  };

  const handleStop = () => {
    abortRef.current?.abort();
    setLoading(false);
  };

  const handleNewChat = () => {
    abortRef.current?.abort();
    setMessages([]);
    setThreadId(crypto.randomUUID());
    setLoading(false);
  };

  const handleA2UIAction = async (
    actionName: string,
    dataModel: Record<string, any>,
    actionContext?: Record<string, any>
  ) => {
    if (actionName === "flag_answer") {
      await fetch("/api/feedback", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          question: "Flagged via A2UI",
          answer: dataModel.answer || "",
          citations: dataModel.citations || [],
          reason: "User flagged answer",
        }),
      });
      alert("Answer flagged for review.");
      return;
    }

    const followUpPrompt =
      actionContext?.prompt ||
      actionContext?.query ||
      dataModel.followUpPrompt;
    if (typeof followUpPrompt === "string" && followUpPrompt.trim()) {
      await sendMessageText(followUpPrompt);
    }
  };

  if (!token) {
    return (
      <div className="auth-page">
        <div className="auth-container">
          <div className="auth-brand">
            <div className="brand-dot" />
            <div>
              <h1>RoMi Assistant</h1>
              <p>Enterprise Document Intelligence &amp; AG-UI Chat</p>
            </div>
          </div>

          <label className="field-label">
            Username
            <input
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="operator1"
            />
          </label>

          <label className="field-label">
            Password
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Password"
            />
          </label>

          {authError && <div className="error">{authError}</div>}

          <div className="auth-buttons">
            <button
              type="button"
              disabled={authLoading}
              onClick={() => handleAuth("login")}
            >
              {authLoading ? "Signing in..." : "Sign In"}
            </button>
            <button
              type="button"
              className="btn-secondary"
              disabled={authLoading}
              onClick={() => handleAuth("register")}
            >
              Register
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="app-layout">
      <aside className="sidebar">
        <div className="sidebar-header">
          <div className="brand-row">
            <div className="brand-dot" />
            <span className="brand-title">RoMi</span>
          </div>
          <button
            type="button"
            className="btn-ghost btn-sm"
            onClick={() => setToken("")}
          >
            Sign out
          </button>
        </div>

        <section className="sidebar-section">
          <h3>Upload Document</h3>
          <form onSubmit={handleUpload} className="upload-form">
            <input
              placeholder="Document title"
              value={uploadTitle}
              onChange={(e) => setUploadTitle(e.target.value)}
              required
            />
            <input
              placeholder="Department"
              value={uploadDept}
              onChange={(e) => setUploadDept(e.target.value)}
            />
            <input
              type="file"
              accept=".pdf,.txt,.md,.docx"
              onChange={(e) => setUploadFile(e.target.files?.[0] || null)}
              required
            />
            <button type="submit" disabled={uploading}>
              {uploading ? "Uploading..." : "Upload & Index"}
            </button>
          </form>
          {uploadStatus && <div className="upload-status">{uploadStatus}</div>}
        </section>

        <section className="sidebar-section docs-section">
          <div className="section-header">
            <h3>Documents ({docs.length})</h3>
            <button
              type="button"
              className="btn-ghost btn-sm"
              onClick={() => fetchDocs()}
            >
              Refresh
            </button>
          </div>
          {docError && <div className="error" style={{ marginBottom: "0.5rem" }}>{docError}</div>}
          <div className="doc-list">
            {docs.length === 0 ? (
              <div className="empty-docs">No documents indexed yet.</div>
            ) : (
              docs.map((d) => (
                <div key={d.id} className="doc-item">
                  <div className="doc-title">{d.title}</div>
                  <div className="doc-meta">
                    <span className="status-pill">{d.approval_status}</span>
                    <span>v{d.version_label}</span>
                    <span>{d.page_count}p</span>
                  </div>
                  {d.approval_status === "Pending approval" && (
                    <div className="doc-actions" style={{ display: "flex", gap: "0.4rem", marginTop: "0.5rem" }}>
                      <button
                        type="button"
                        className="btn-sm"
                        onClick={() => handleTransition(d.version_id, "Approved")}
                      >
                        Approve
                      </button>
                      <button
                        type="button"
                        className="btn-danger btn-sm"
                        onClick={() => handleTransition(d.version_id, "Draft")}
                      >
                        Reject
                      </button>
                    </div>
                  )}
                </div>
              ))
            )}
          </div>
        </section>
      </aside>

      <main className="chat-main">
        <header className="chat-header">
          <div className="chat-header-left">
            <h2>RoMi AG-UI Workspace</h2>
            <span className="thread-badge">Thread {threadId.slice(0, 8)}</span>
          </div>
          <div className="chat-header-right">
            {loading && <span className="streaming-pill">Streaming</span>}
            <button
              type="button"
              className="btn-secondary btn-sm"
              onClick={handleNewChat}
            >
              New Chat
            </button>
          </div>
        </header>

        <div className="chat-messages">
          {messages.length === 0 ? (
            <div className="empty-chat">
              <h3>Ask RoMi about your documents</h3>
              <p>
                Responses stream in real time with grounded citations and
                interactive A2UI cards.
              </p>
              <div className="starter-grid">
                {STARTER_PROMPTS.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    className="starter-chip"
                    onClick={() => sendMessageText(prompt)}
                  >
                    {prompt}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((m) => (
              <div
                key={m.id}
                className={
                  m.role === "user" ? "msg-row msg-user" : "msg-row msg-assistant"
                }
              >
                {m.role === "user" ? (
                  <div className="user-bubble">{m.text}</div>
                ) : (
                  <div className="assistant-block">
                    {m.text && (
                      <div className="assistant-text">
                        {m.text}
                        {m.streaming && <span className="cursor-blink" />}
                      </div>
                    )}
                    {!m.text && m.streaming && (
                      <div className="assistant-thinking">
                        Thinking<span className="cursor-blink" />
                      </div>
                    )}
                    {m.error && <div className="error">{m.error}</div>}
                    {m.surface && (
                      <A2UIRenderer
                        surface={m.surface}
                        onAction={handleA2UIAction}
                      />
                    )}
                  </div>
                )}
              </div>
            ))
          )}
          <div ref={messagesEndRef} />
        </div>

        <form onSubmit={sendChat} className="chat-input-bar">
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Ask a question about your uploaded documents..."
            disabled={loading}
          />
          {loading ? (
            <button
              type="button"
              className="btn-danger"
              onClick={handleStop}
            >
              Stop
            </button>
          ) : (
            <button type="submit" disabled={!query.trim()}>
              Send
            </button>
          )}
        </form>
      </main>
    </div>
  );
}
