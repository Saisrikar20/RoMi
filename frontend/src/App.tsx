import React, { useEffect, useRef, useState } from "react";
import {
  FileText,
  LogOut,
  Plus,
  RefreshCw,
  Send,
  ShieldAlert,
  Square,
  Upload,
  X,
} from "lucide-react";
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
  const [includeHistorical, setIncludeHistorical] = useState(false);

  const [previewDoc, setPreviewDoc] = useState<any | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);

  const [auditOpen, setAuditOpen] = useState(false);
  const [feedbackList, setFeedbackList] = useState<any[]>([]);
  const [auditLogs, setAuditLogs] = useState<any[]>([]);
  const [auditLoading, setAuditLoading] = useState(false);

  const [docs, setDocs] = useState<any[]>([]);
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
          include_historical: includeHistorical,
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

  const openDocPreview = async (doc: any) => {
    setPreviewDoc({ title: doc.title, version_label: doc.version_label, loading: true });
    setPreviewLoading(true);
    try {
      const res = await fetch(`/api/documents/${doc.version_id}/preview`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        const data = await res.json();
        setPreviewDoc(data);
      } else {
        setPreviewDoc({ title: doc.title, error: `Failed to load preview (HTTP ${res.status})` });
      }
    } catch {
      setPreviewDoc({ title: doc.title, error: "Network error loading preview" });
    } finally {
      setPreviewLoading(false);
    }
  };

  const openAuditModal = async () => {
    setAuditOpen(true);
    setAuditLoading(true);
    try {
      const [fbRes, audRes] = await Promise.all([
        fetch("/api/feedback", { headers: { Authorization: `Bearer ${token}` } }).catch(() => null),
        fetch("/api/audit", { headers: { Authorization: `Bearer ${token}` } }).catch(() => null),
      ]);
      if (fbRes && fbRes.ok) {
        const fbData = await fbRes.json();
        setFeedbackList(fbData.feedback || fbData.items || []);
      }
      if (audRes && audRes.ok) {
        const audData = await audRes.json();
        setAuditLogs(audData.logs || audData.audit || []);
      }
    } finally {
      setAuditLoading(false);
    }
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
            <LogOut size={14} style={{ marginRight: "0.3rem", verticalAlign: "-2px" }} />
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
              <Upload size={14} style={{ marginRight: "0.35rem", verticalAlign: "-2px" }} />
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
              <RefreshCw size={13} style={{ marginRight: "0.25rem", verticalAlign: "-2px" }} />
              Refresh
            </button>
          </div>
          <div className="doc-list">
            {docs.length === 0 ? (
              <div className="empty-docs">No documents indexed yet.</div>
            ) : (
              docs.map((d) => (
                <div
                  key={d.id}
                  className="doc-item doc-item-clickable"
                  onClick={() => openDocPreview(d)}
                  role="button"
                  tabIndex={0}
                  onKeyDown={(e) => e.key === "Enter" && openDocPreview(d)}
                >
                  <div className="doc-title" style={{ display: "flex", alignItems: "center", gap: "0.4rem" }}>
                    <FileText size={14} style={{ color: "#2563eb", flexShrink: 0 }} />
                    <span>{d.title}</span>
                  </div>
                  <div className="doc-meta">
                    <span className="status-pill">{d.approval_status}</span>
                    <span>v{d.version_label}</span>
                    <span>{d.page_count}p</span>
                  </div>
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
          </div>
          <div className="chat-header-right">
            {loading && <span className="streaming-pill">Streaming</span>}
            <button
              type="button"
              className="btn-secondary btn-sm"
              onClick={openAuditModal}
            >
              <ShieldAlert size={14} style={{ marginRight: "0.35rem", verticalAlign: "-2px" }} />
              Feedback &amp; Audit
            </button>
            <button
              type="button"
              className="btn-secondary btn-sm"
              onClick={handleNewChat}
            >
              <Plus size={14} style={{ marginRight: "0.3rem", verticalAlign: "-2px" }} />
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
                    {!m.surface && m.text && (
                      <div className="assistant-text">
                        {m.text}
                        {m.streaming && <span className="cursor-blink" />}
                      </div>
                    )}
                    {!m.surface && !m.text && m.streaming && (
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
          <label className="historical-toggle" title="Include historical/superseded document versions">
            <input
              type="checkbox"
              checked={includeHistorical}
              onChange={(e) => setIncludeHistorical(e.target.checked)}
            />
            <span>Include Historical</span>
          </label>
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
              <Square size={14} style={{ marginRight: "0.35rem", verticalAlign: "-2px" }} />
              Stop
            </button>
          ) : (
            <button type="submit" disabled={!query.trim()}>
              <Send size={14} style={{ marginRight: "0.35rem", verticalAlign: "-2px" }} />
              Send
            </button>
          )}
        </form>

        {previewDoc && (
          <div className="modal-backdrop" onClick={() => setPreviewDoc(null)}>
            <div className="modal-card" onClick={(e) => e.stopPropagation()}>
              <div className="modal-header">
                <h3>{previewDoc.title || "Document Preview"}</h3>
                <button
                  type="button"
                  className="btn-ghost btn-sm"
                  onClick={() => setPreviewDoc(null)}
                  aria-label="Close preview"
                >
                  <X size={16} />
                </button>
              </div>
              {previewLoading ? (
                <div className="modal-body">Loading preview...</div>
              ) : previewDoc.error ? (
                <div className="modal-body error">{previewDoc.error}</div>
              ) : (
                <div className="modal-body">
                  <div className="doc-meta" style={{ marginBottom: "0.75rem" }}>
                    {previewDoc.department && <span>Dept: {previewDoc.department}</span>}
                    {previewDoc.version_label && <span>v{previewDoc.version_label}</span>}
                    {previewDoc.page_count != null && <span>{previewDoc.page_count} pages</span>}
                  </div>
                  <div className="preview-chunks">
                    {(previewDoc.chunks || previewDoc.preview || []).length === 0 ? (
                      <div className="empty-docs">No extracted text chunks available.</div>
                    ) : (
                      (previewDoc.chunks || previewDoc.preview || []).map((c: any, idx: number) => (
                        <div key={c.chunk_id || idx} className="preview-chunk">
                          <div className="preview-chunk-meta">
                            Page {c.page_number ?? idx + 1}
                          </div>
                          <div className="preview-chunk-text">{c.text || c.snippet || ""}</div>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              )}
            </div>
          </div>
        )}

        {auditOpen && (
          <div className="modal-backdrop" onClick={() => setAuditOpen(false)}>
            <div className="modal-card modal-wide" onClick={(e) => e.stopPropagation()}>
              <div className="modal-header">
                <h3>Feedback &amp; Audit Log</h3>
                <button
                  type="button"
                  className="btn-ghost btn-sm"
                  onClick={() => setAuditOpen(false)}
                  aria-label="Close audit modal"
                >
                  <X size={16} />
                </button>
              </div>
              <div className="modal-body">
                {auditLoading ? (
                  <div>Loading feedback and audit records...</div>
                ) : (
                  <div className="audit-sections">
                    <div>
                      <h4 className="audit-heading">Flagged Answers ({feedbackList.length})</h4>
                      {feedbackList.length === 0 ? (
                        <div className="empty-docs">No flagged answers.</div>
                      ) : (
                        <div className="audit-list">
                          {feedbackList.map((f: any, idx: number) => (
                            <div key={f.id || idx} className="audit-item">
                              <div className="audit-item-top">
                                <strong>{f.status || "Open"}</strong>
                                <span>{f.reason || "Flagged"}</span>
                              </div>
                              <div className="snippet">{f.answer || f.question || ""}</div>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                    <div>
                      <h4 className="audit-heading">Audit Events ({auditLogs.length})</h4>
                      {auditLogs.length === 0 ? (
                        <div className="empty-docs">No audit events recorded.</div>
                      ) : (
                        <div className="audit-list">
                          {auditLogs.map((a: any, idx: number) => (
                            <div key={a.id || idx} className="audit-item">
                              <div className="audit-item-top">
                                <strong>{a.action || a.event_type || "Event"}</strong>
                                <span>{a.username || a.actor || ""}</span>
                              </div>
                              {a.details && <div className="snippet">{String(a.details)}</div>}
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                )}
              </div>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
