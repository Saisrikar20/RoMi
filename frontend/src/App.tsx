import React, { useEffect, useRef, useState } from "react";
import {
  FileText,
  FileUp,
  LogOut,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  RefreshCw,
  RotateCcw,
  Send,
  Settings,
  ShieldAlert,
  Square,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import { A2UIRenderer, A2UISurfaceState } from "./a2ui/A2UIRenderer";
import { streamAGUIChat } from "./agui/client";
import {
  AuroraBackground,
  BlurText,
  SpotlightCard,
  ThinkingOrbs,
} from "./components/ReactBits";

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

  const [view, setView] = useState<"chat" | "admin">("chat");
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [adminDocs, setAdminDocs] = useState<any[]>([]);
  const [adminLoading, setAdminLoading] = useState(false);
  const [adminStatus, setAdminStatus] = useState("");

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

  const closePreview = () => {
    if (previewDoc?.pageImageUrl) {
      URL.revokeObjectURL(previewDoc.pageImageUrl);
    }
    setPreviewDoc(null);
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

  const fetchAdminDocs = async (tok = token) => {
    if (!tok) return;
    setAdminLoading(true);
    setAdminStatus("");
    try {
      const res = await fetch("/api/admin/documents", {
        headers: { Authorization: `Bearer ${tok}` },
      });
      if (res.status === 401) {
        setToken("");
        return;
      }
      if (res.ok) {
        const data = await res.json();
        setAdminDocs(data.documents || []);
      } else {
        setAdminStatus(`Error loading admin documents (HTTP ${res.status})`);
      }
    } catch {
      setAdminStatus("Network error loading admin documents");
    } finally {
      setAdminLoading(false);
    }
  };

  const handleAdminDelete = async (versionId: string, permanent = false) => {
    setAdminStatus("");
    try {
      const url = permanent
        ? `/api/documents/${versionId}?permanent=true`
        : `/api/documents/${versionId}`;
      const res = await fetch(url, {
        method: "DELETE",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) {
        setAdminStatus(`Delete failed (HTTP ${res.status})`);
        return;
      }
      setAdminStatus(
        permanent
          ? "Document permanently deleted."
          : "Document marked Pending deletion (3-day grace)."
      );
      await fetchAdminDocs();
      await fetchDocs();
    } catch {
      setAdminStatus("Network error deleting document");
    }
  };

  const handleAdminRestore = async (versionId: string) => {
    setAdminStatus("");
    try {
      const res = await fetch(`/api/documents/${versionId}/restore`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) {
        setAdminStatus(`Restore failed (HTTP ${res.status})`);
        return;
      }
      setAdminStatus("Document restored to Approved.");
      await fetchAdminDocs();
      await fetchDocs();
    } catch {
      setAdminStatus("Network error restoring document");
    }
  };

  const handlePurgeExpired = async () => {
    setAdminStatus("");
    try {
      const res = await fetch("/api/admin/purge-expired", {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) {
        setAdminStatus(`Purge failed (HTTP ${res.status})`);
        return;
      }
      const data = await res.json();
      setAdminStatus(`Purged ${data.count ?? 0} expired document(s).`);
      await fetchAdminDocs();
      await fetchDocs();
    } catch {
      setAdminStatus("Network error purging expired documents");
    }
  };

  const formatPurgeCountdown = (purgeAfter?: string) => {
    if (!purgeAfter) return "";
    const diffMs = new Date(purgeAfter).getTime() - Date.now();
    if (Number.isNaN(diffMs)) return purgeAfter;
    if (diffMs <= 0) return "Expired";
    const hours = Math.floor(diffMs / (1000 * 60 * 60));
    const days = Math.floor(hours / 24);
    const remHours = hours % 24;
    return days > 0 ? `${days}d ${remHours}h remaining` : `${hours}h remaining`;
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
        setAuditLogs(audData.audit_logs || audData.logs || audData.audit || []);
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
    if (actionName === "open_citation") {
      const c = actionContext?.citation || dataModel.citation;
      if (!c?.version_id) return;
      const pageNum = c.page_number || 1;
      setPreviewDoc({
        title: c.title || "Citation",
        version_label: c.version_label,
        pageNumber: pageNum,
      });
      setPreviewLoading(true);
      try {
        const res = await fetch(
          `/api/documents/${c.version_id}/page/${pageNum}`,
          { headers: { Authorization: `Bearer ${token}` } }
        );
        if (res.ok) {
          const blob = await res.blob();
          const url = URL.createObjectURL(blob);
          setPreviewDoc({
            title: c.title || "Citation",
            version_label: c.version_label,
            pageNumber: pageNum,
            pageImageUrl: url,
          });
          setPreviewLoading(false);
          return;
        }
      } catch {
        // fall back to /preview
      }
      await openDocPreview(c);
      return;
    }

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
      <AuroraBackground>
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
      </AuroraBackground>
    );
  }

  return (
    <AuroraBackground>
      <div className={`app-layout ${sidebarCollapsed ? "app-layout-collapsed" : ""}`}>
      {!sidebarCollapsed && (
      <aside className="sidebar">
        <div className="sidebar-header">
          <div className="brand-row">
            <div className="brand-dot" />
            <span className="brand-title">RoMi</span>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: "0.25rem" }}>
            <button
              type="button"
              className="btn-ghost btn-sm"
              onClick={() => setToken("")}
            >
              <LogOut size={14} style={{ marginRight: "0.3rem", verticalAlign: "-2px" }} />
              Sign out
            </button>
            <button
              type="button"
              className="btn-ghost btn-sm"
              onClick={() => setSidebarCollapsed(true)}
              aria-label="Collapse sidebar"
              title="Collapse sidebar"
            >
              <PanelLeftClose size={15} />
            </button>
          </div>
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
            <label className="file-picker-pill">
              <input
                type="file"
                accept=".pdf,.docx,.xlsx,.pptx,.txt,.md"
                onChange={(e) => setUploadFile(e.target.files?.[0] || null)}
                required
              />
              <FileUp size={15} style={{ flexShrink: 0 }} />
              <span className="file-picker-text">
                {uploadFile ? uploadFile.name : "Choose File"}
              </span>
            </label>
            <button type="submit" disabled={uploading}>
              <Upload size={14} style={{ marginRight: "0.35rem", verticalAlign: "-2px" }} />
              {uploading ? "Uploading..." : "Upload & Index"}
            </button>
          </form>
          {uploadStatus && <div className="upload-status">{uploadStatus}</div>}
        </section>
      </aside>
      )}

      <main className="chat-main">
        {sidebarCollapsed && (
          <button
            type="button"
            className="btn-secondary btn-sm floating-expand-btn"
            onClick={() => setSidebarCollapsed(false)}
            aria-label="Expand sidebar"
            title="Expand sidebar"
          >
            <PanelLeftOpen size={15} />
          </button>
        )}
        <div className="floating-header-actions">
          {loading && <span className="streaming-pill">Streaming</span>}
            <button
              type="button"
              className="btn-secondary btn-sm"
              onClick={() => {
                const next = view === "chat" ? "admin" : "chat";
                setView(next);
                if (next === "admin") fetchAdminDocs();
              }}
            >
              <Settings size={14} style={{ marginRight: "0.35rem", verticalAlign: "-2px" }} />
              {view === "chat" ? "Admin" : "Back to Chat"}
            </button>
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

        {view === "admin" ? (
          <div className="admin-view">
            <div className="admin-toolbar">
              <div>
                <h3>Document Lifecycle &amp; Retention</h3>
                <p className="admin-subtitle">
                  Soft-deleted documents enter a 3-day grace period before permanent purge.
                </p>
              </div>
              <div className="admin-toolbar-actions">
                <button
                  type="button"
                  className="btn-secondary btn-sm"
                  onClick={() => fetchAdminDocs()}
                  disabled={adminLoading}
                >
                  <RefreshCw size={14} style={{ marginRight: "0.35rem", verticalAlign: "-2px" }} />
                  Refresh
                </button>
                <button
                  type="button"
                  className="btn-danger btn-sm"
                  onClick={handlePurgeExpired}
                >
                  <Trash2 size={14} style={{ marginRight: "0.35rem", verticalAlign: "-2px" }} />
                  Purge Expired
                </button>
              </div>
            </div>

            {adminStatus && <div className="admin-status">{adminStatus}</div>}

            {adminLoading ? (
              <div className="empty-docs">Loading documents...</div>
            ) : adminDocs.length === 0 ? (
              <div className="empty-docs">No documents found.</div>
            ) : (
              <div className="admin-table-wrap">
                <table className="admin-table">
                  <thead>
                    <tr>
                      <th>Title</th>
                      <th>Department</th>
                      <th>Version</th>
                      <th>Status</th>
                      <th>Retention</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {adminDocs.map((d) => {
                      const vid = d.version_id || d.id;
                      const isPendingDel = d.approval_status === "Pending deletion";
                      return (
                        <tr key={vid}>
                          <td className="admin-doc-title">
                            <button
                              type="button"
                              className="btn-ghost btn-sm admin-title-btn"
                              onClick={() => openDocPreview(d)}
                            >
                              {d.title}
                            </button>
                          </td>
                          <td>{d.department || "—"}</td>
                          <td>v{d.version_label}</td>
                          <td>
                            <span className={`status-pill ${isPendingDel ? "status-pill-warn" : ""}`}>
                              {d.approval_status}
                            </span>
                          </td>
                          <td>
                            {isPendingDel && d.purge_after
                              ? formatPurgeCountdown(d.purge_after)
                              : "Active"}
                          </td>
                          <td>
                            <div className="admin-row-actions">
                              <button
                                type="button"
                                className="btn-secondary btn-sm"
                                onClick={() => openDocPreview(d)}
                              >
                                Preview
                              </button>
                              {isPendingDel ? (
                                <>
                                  <button
                                    type="button"
                                    className="btn-secondary btn-sm"
                                    onClick={() => handleAdminRestore(vid)}
                                  >
                                    <RotateCcw size={13} style={{ marginRight: "0.3rem", verticalAlign: "-2px" }} />
                                    Restore
                                  </button>
                                  <button
                                    type="button"
                                    className="btn-danger btn-sm"
                                    onClick={() => handleAdminDelete(vid, true)}
                                  >
                                    <Trash2 size={13} style={{ marginRight: "0.3rem", verticalAlign: "-2px" }} />
                                    Delete Now
                                  </button>
                                </>
                              ) : (
                                <button
                                  type="button"
                                  className="btn-danger btn-sm"
                                  onClick={() => handleAdminDelete(vid)}
                                >
                                  <Trash2 size={13} style={{ marginRight: "0.3rem", verticalAlign: "-2px" }} />
                                  Delete (3-day grace)
                                </button>
                              )}
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        ) : (
          <>
            <div className="chat-messages">
          {messages.length === 0 ? (
            <div className="empty-chat">
              <h3>
                <BlurText text="Ask RoMi about your documents" />
              </h3>
              <p>
                Responses stream in real time with grounded citations and
                interactive A2UI cards.
              </p>
              <div className="starter-grid">
                {STARTER_PROMPTS.map((prompt) => (
                  <SpotlightCard key={prompt} className="starter-spotlight">
                    <button
                      type="button"
                      className="starter-chip"
                      onClick={() => sendMessageText(prompt)}
                    >
                      {prompt}
                    </button>
                  </SpotlightCard>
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
                      <ThinkingOrbs />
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
          </>
        )}

        {previewDoc && (
          <div className="modal-backdrop" onClick={closePreview}>
            <div className="modal-card" onClick={(e) => e.stopPropagation()}>
              <div className="modal-header">
                <h3>{previewDoc.title || "Document Preview"}</h3>
                <button
                  type="button"
                  className="btn-ghost btn-sm"
                  onClick={closePreview}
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
                    {previewDoc.pageNumber != null && <span>Page {previewDoc.pageNumber}</span>}
                    {previewDoc.page_count != null && <span>{previewDoc.page_count} pages</span>}
                  </div>
                  {previewDoc.pageImageUrl ? (
                    <img
                      src={previewDoc.pageImageUrl}
                      alt={`${previewDoc.title} page ${previewDoc.pageNumber}`}
                      className="preview-page-img"
                    />
                  ) : (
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
                  )}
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
    </AuroraBackground>
  );
}
