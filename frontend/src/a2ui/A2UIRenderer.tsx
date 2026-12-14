import React from "react";
import ReactMarkdown from "react-markdown";
import { FileText, Flag, Sparkles } from "lucide-react";

export interface A2UIComponent {
  id: string;
  component: Record<string, any>;
}

export interface A2UISurfaceState {
  surfaceId: string;
  root: string;
  components: Record<string, A2UIComponent>;
  dataModel: Record<string, any>;
}

interface Props {
  surface: A2UISurfaceState;
  onAction: (
    actionName: string,
    dataModel: Record<string, any>,
    actionContext?: Record<string, any>
  ) => void;
}

function resolveValue(val: any, dataModel: Record<string, any>): any {
  if (!val || typeof val !== "object") return val;
  if ("literalString" in val) return val.literalString;
  if ("path" in val && typeof val.path === "string") {
    const key = val.path.replace(/^\//, "");
    return dataModel[key];
  }
  return val;
}

export const A2UIRenderer: React.FC<Props> = ({ surface, onAction }) => {
  const renderNode = (id: string): React.ReactNode => {
    const node = surface.components[id];
    if (!node) return null;
    const comp = node.component;

    if (comp.Column) {
      const children: string[] = comp.Column.children?.explicitList || [];
      return (
        <div key={id} className="a2ui-col">
          {children.map((cid) => renderNode(cid))}
        </div>
      );
    }

    if (comp.Row) {
      const children: string[] = comp.Row.children?.explicitList || [];
      return (
        <div key={id} className="a2ui-row">
          {children.map((cid) => renderNode(cid))}
        </div>
      );
    }

    if (comp.Card) {
      const renderedChild = comp.Card.child ? renderNode(comp.Card.child) : null;
      if (!renderedChild) return null;
      return (
        <div key={id} className="a2ui-card">
          {renderedChild}
        </div>
      );
    }

    if (comp.Text) {
      const text = resolveValue(comp.Text.text, surface.dataModel) || "";
      const hint = comp.Text.usageHint || "body";
      return (
        <div key={id} className={`a2ui-text a2ui-text-${hint}`}>
          <ReactMarkdown>{String(text)}</ReactMarkdown>
        </div>
      );
    }

    if (comp.Button) {
      const actionName = comp.Button.action?.name || "action";
      const actionContext = comp.Button.action?.context || comp.Button.action?.payload;
      const variant = actionName === "flag_answer" ? "a2ui-btn-danger" : "a2ui-btn-secondary";
      const Icon = actionName === "flag_answer" ? Flag : Sparkles;
      return (
        <button
          key={id}
          type="button"
          className={`a2ui-btn ${variant}`}
          onClick={() => onAction(actionName, surface.dataModel, actionContext)}
        >
          <Icon size={14} style={{ marginRight: "0.35rem", verticalAlign: "-2px" }} />
          {comp.Button.child ? renderNode(comp.Button.child) : actionName}
        </button>
      );
    }

    if (comp.Divider) {
      return <hr key={id} className="a2ui-divider" />;
    }

    if (comp.List) {
      const items = resolveValue(comp.List.items, surface.dataModel);
      if (!Array.isArray(items) || items.length === 0) return null;
      return (
        <div key={id} className="a2ui-citations">
          <div className="a2ui-citations-title">
            Sources &amp; Citations ({items.length})
          </div>
          <ul className="a2ui-citations-list">
            {items.map((c: any, idx: number) => (
              <li
                key={c.chunk_id || idx}
                className="a2ui-citation-item a2ui-citation-clickable"
                onClick={() => onAction("open_citation", surface.dataModel, { citation: c })}
                role="button"
                tabIndex={0}
                onKeyDown={(e) =>
                  e.key === "Enter" &&
                  onAction("open_citation", surface.dataModel, { citation: c })
                }
              >
                <div className="a2ui-citation-header">
                  <FileText size={14} style={{ color: "#0284c7", flexShrink: 0 }} />
                  <span className="a2ui-citation-source">{c.title || "Document"}</span>
                  <span className="a2ui-citation-meta">
                    {c.version_label ? `v${c.version_label}` : ""}
                    {c.page_number ? ` · p.${c.page_number}` : ""}
                  </span>
                  {c.ocr_applied ? <span className="badge">OCR</span> : null}
                </div>
                {c.snippet ? <div className="snippet">{c.snippet}</div> : null}
              </li>
            ))}
          </ul>
        </div>
      );
    }

    return null;
  };

  if (!surface.root || !surface.components[surface.root]) {
    return null;
  }

  return <div className="a2ui-surface">{renderNode(surface.root)}</div>;
};
