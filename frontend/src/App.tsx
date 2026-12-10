import React, { useState } from "react";
import { A2UIRenderer, A2UISurfaceState } from "./a2ui/A2UIRenderer";

interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  text?: string;
  surface?: A2UISurfaceState;
}

export default function App() {
  const [token, setToken] = useState<string>("");
  const [username, setUsername] = useState("operator1");
  const [password, setPassword] = useState("Password123!");
  const [authError, setAuthError] = useState("");

  const [query, setQuery] = useState("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [loading, setLoading] = useState(false);

  const [docs, setDocs] = useState<any[]>([]);
  const [uploadTitle, setUploadTitle] = useState("");
  const [uploadDept, setUploadDept] = useState("Manufacturing");
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [uploadStatus, setUploadStatus] = useState("");

  const handleAuth = async (mode: "login" | "register") => {
    setAuthError("");
    const res = await fetch(`/api/auth/${mode}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(
        mode === "register"
          ? { username, password, roles: ["Employee", "Document manager", "Approver"], departments: ["Manufacturing"] }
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
  };

  const fetchDocs = async (tok = token) => {
    const res = await fetch("/api/documents", {
      headers: { Authorization: `Bearer ${tok}` },
    });
    if (res.ok) {
      const data = await res.json();
      setDocs(data.documents || []);
    }
  };

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!uploadFile || !uploadTitle) return;
    setUploadStatus("Uploading & running hybrid OCR...");
    const form = new FormData();
    form.append("file", uploadFile);
    form.append("title", uploadTitle);
    form.append("department", uploadDept);
    const res = await fetch("/api/documents/upload", {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body: form,
    });
    const data = await res.json();
    if (!res.ok) {
      setUploadStatus(`Error: ${data.detail}`);
      return;
    }
    setUploadStatus(`Indexed (${data.approval_status}, ${data.page_count} pages)`);
    fetchDocs();
  };

  const sendChat = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!query.trim() || loading) return;
    const userMsg: ChatMessage = { id: crypto.randomUUID(), role: "user", text: query };
    const assistantId = crypto.randomUUID();
    setMessages((prev) => [...prev, userMsg, { id: assistantId, role: "assistant" }]);
    const currentQuery = query;
    setQuery("");
    setLoading(true);

    try {
      const res = await fetch("/api/chat", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ message: currentQuery }),
      });

      const reader = res.body?.getReader();
      const decoder = new TextDecoder();
      let surfaceState: A2UISurfaceState = {
        surfaceId: "",
        root: "root",
        components: {},
        dataModel: {},
      };

      while (reader) {
        const { done, value } = await reader.read();
        if (done) break;
        const chunk = decoder.decode(value, { stream: true });
        for (const line of chunk.split("\n")) {
          if (!line.startsWith("data: ")) continue;
          const payload = JSON.parse(line.slice(6));
          if (payload.surfaceUpdate) {
            surfaceState.surfaceId = payload.surfaceUpdate.surfaceId;
            for (const c of payload.surfaceUpdate.components) {
              surfaceState.components[c.id] = c;
            }
          }
          if (payload.dataModelUpdate) {
            for (const item of payload.dataModelUpdate.contents) {
              if ("valueString" in item) surfaceState.dataModel[item.key] = item.valueString;
              if ("valueBoolean" in item) surfaceState.dataModel[item.key] = item.valueBoolean;
              if ("valueList" in item) surfaceState.dataModel[item.key] = item.valueList;
            }
          }
          if (payload.beginRendering) {
            surfaceState.root = payload.beginRendering.root;
          }
          setMessages((prev) =>
            prev.map((m) => (m.id === assistantId ? { ...m, surface: { ...surfaceState } } : m))
          );
        }
      }
    } finally {
      setLoading(false);
    }
  };

  const handleA2UIAction = async (actionName: string, dataModel: Record<string, any>) => {
    if (actionName === "flag_answer") {
      await fetch("/api/feedback", {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
        body: JSON.stringify({
          question: "Flagged via A2UI",
          answer: dataModel.answer || "",
          citations: dataModel.citations || [],
          reason: "User flagged answer",
        }),
      });
      alert("Answer flagged for review.");
    }
  };

  if (!token) {
    return (
      <div className="auth-container">
        <h1>RoMi — Manufacturing Knowledge Assistant</h1>
        <p>Sign in to access approved plant documentation.</p>
        <input value={username} onChange={(e) => setUsername(e.target.value)} placeholder="Username" />
        <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Password" />
        {authError && <div className="error">{authError}</div>}
        <div className="auth-buttons">
          <button onClick={() => handleAuth("login")}>Login</button>
          <button onClick={() => handleAuth("register")}>Register</button>
        </div>
      </div>
    );
  }

  return (
    <div className="app-layout">
      <aside className="sidebar">
        <h2>RoMi Documents</h2>
        <form onSubmit={handleUpload} className="upload-form">
          <input value={uploadTitle} onChange={(e) => setUploadTitle(e.target.value)} placeholder="Document Title" required />
          <input value={uploadDept} onChange={(e) => setUploadDept(e.target.value)} placeholder="Department" required />
          <input type="file" accept=".pdf,.docx,.xlsx,.pptx,.txt,.md" onChange={(e) => setUploadFile(e.target.files?.[0] || null)} required />
          <button type="submit">Upload & OCR</button>
          {uploadStatus && <div className="status">{uploadStatus}</div>}
        </form>
        <div className="doc-list">
          {docs.map((d) => (
            <div key={d.version_id} className="doc-item">
              <strong>{d.title}</strong> (v{d.version_label})
              <div className="doc-meta">{d.approval_status} · {d.department}</div>
            </div>
          ))}
        </div>
      </aside>

      <main className="chat-main">
        <header className="chat-header">
          <strong>RoMi</strong> · A2UI + Hybrid RAG
        </header>
        <div className="chat-messages">
          {messages.map((m) => (
            <div key={m.id} className={`msg msg-${m.role}`}>
              {m.role === "user" ? (
                <div className="user-bubble">{m.text}</div>
              ) : m.surface ? (
                <A2UIRenderer surface={m.surface} onAction={handleA2UIAction} />
              ) : (
                <div className="loading">RoMi is thinking...</div>
              )}
            </div>
          ))}
        </div>
        <form onSubmit={sendChat} className="chat-input-bar">
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Ask RoMi about SOPs, maintenance intervals, or specs..."
          />
          <button type="submit" disabled={loading}>Send</button>
        </form>
      </main>
    </div>
  );
}
