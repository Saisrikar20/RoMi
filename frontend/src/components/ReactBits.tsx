import React, { useRef, useState } from "react";

export const AuroraBackground: React.FC<{ children: React.ReactNode }> = ({
  children,
}) => {
  return (
    <div className="rb-aurora-wrapper">
      <div className="rb-aurora-layer" aria-hidden="true" />
      <div className="rb-aurora-content">{children}</div>
    </div>
  );
};

export const BlurText: React.FC<{
  text: string;
  className?: string;
}> = ({ text, className = "" }) => {
  const words = text.split(" ");
  return (
    <span className={`rb-blur-text ${className}`}>
      {words.map((word, idx) => (
        <span
          key={`${word}-${idx}`}
          className="rb-blur-word"
          style={{ animationDelay: `${idx * 45}ms` }}
        >
          {word}
          {idx < words.length - 1 ? "\u00A0" : ""}
        </span>
      ))}
    </span>
  );
};

export const SpotlightCard: React.FC<{
  children: React.ReactNode;
  className?: string;
  onClick?: () => void;
}> = ({ children, className = "", onClick }) => {
  const cardRef = useRef<HTMLDivElement | null>(null);
  const [pos, setPos] = useState({ x: 0, y: 0, active: false });

  const handleMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    const rect = cardRef.current?.getBoundingClientRect();
    if (!rect) return;
    setPos({
      x: e.clientX - rect.left,
      y: e.clientY - rect.top,
      active: true,
    });
  };

  return (
    <div
      ref={cardRef}
      className={`rb-spotlight-card ${className}`}
      onMouseMove={handleMouseMove}
      onMouseLeave={() => setPos((p) => ({ ...p, active: false }))}
      onClick={onClick}
      style={
        {
          "--spotlight-x": `${pos.x}px`,
          "--spotlight-y": `${pos.y}px`,
          "--spotlight-opacity": pos.active ? 1 : 0,
        } as React.CSSProperties
      }
    >
      {children}
    </div>
  );
};

export const ThinkingOrbs: React.FC<{ label?: string }> = ({
  label = "RoMi is thinking...",
}) => {
  return (
    <div className="rb-thinking-orbs" role="status" aria-live="polite">
      <div className="rb-orbs-row" aria-hidden="true">
        {[0, 1, 2, 3, 4, 5].map((i) => (
          <span
            key={i}
            className="rb-orb"
            style={{ animationDelay: `${i * 120}ms` }}
          />
        ))}
      </div>
      <span className="rb-thinking-label">{label}</span>
    </div>
  );
};
