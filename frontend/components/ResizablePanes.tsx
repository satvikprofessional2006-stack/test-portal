"use client";

/**
 * ResizablePanes
 *
 * A zero-dependency three-pane horizontal splitter for the Django
 * multi-file workspace. Uses the Pointer Capture API so drags stay
 * live even when the cursor passes over the Monaco editor iframe.
 *
 * Layout (left → right):
 *   [left pane]  drag-handle  [middle pane]  drag-handle*  [right pane]*
 *   (* right handle and pane only rendered when rightWidth > 0)
 *
 * Props:
 *   leftWidth     – controlled left pane width in px
 *   rightWidth    – controlled right pane width in px  (0 = hidden/collapsed)
 *   onLeftResize  – called with new px width during left drag
 *   onRightResize – called with new px width during right drag
 *   leftMinWidth  – clamp min for left pane  (default 160)
 *   leftMaxWidth  – clamp max for left pane  (default 340)
 *   rightMinWidth – clamp min for right pane (default 280)
 *   children      – tuple [leftNode, middleNode, rightNode]
 */

import { useRef, useCallback, ReactNode } from "react";

interface ResizablePanesProps {
  leftWidth: number;
  rightWidth: number;
  onLeftResize: (w: number) => void;
  onRightResize: (w: number) => void;
  leftMinWidth?: number;
  leftMaxWidth?: number;
  rightMinWidth?: number;
  children: [ReactNode, ReactNode, ReactNode];
}

// ─── DragHandle ───────────────────────────────────────────────────────────────

export interface DragHandleProps {
  onPointerDown: (e: React.PointerEvent<HTMLDivElement>) => void;
  onPointerMove: (e: React.PointerEvent<HTMLDivElement>) => void;
  onPointerUp: (e: React.PointerEvent<HTMLDivElement>) => void;
  className?: string;
  id?: string;
}

export function DragHandle({ onPointerDown, onPointerMove, onPointerUp, className, id }: DragHandleProps) {
  return (
    <div
      id={id}
      role="separator"
      aria-orientation="vertical"
      aria-hidden="true"
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerCancel={onPointerUp}
      className={`w-[6px] shrink-0 group relative cursor-col-resize select-none z-10 ${className || ""}`}
    >
      {/* Visual track */}
      <div className="absolute inset-y-0 left-[2px] w-[2px] bg-[#1e2d47] group-hover:bg-blue-500/80 group-active:bg-blue-500 transition-colors" />
      {/* Wider invisible hit-area */}
      <div className="absolute inset-0 -left-1 -right-1" />
    </div>
  );
}

export function RowDragHandle({ onPointerDown, onPointerMove, onPointerUp, className, id }: DragHandleProps) {
  return (
    <div
      id={id}
      role="separator"
      aria-orientation="horizontal"
      aria-hidden="true"
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerCancel={onPointerUp}
      className={`h-[6px] shrink-0 group relative cursor-row-resize select-none z-10 ${className || ""}`}
    >
      {/* Visual track */}
      <div className="absolute inset-x-0 top-[2px] h-[2px] bg-[#1e2d47] group-hover:bg-blue-500/80 group-active:bg-blue-500 transition-colors" />
      {/* Wider invisible hit-area */}
      <div className="absolute inset-0 -top-1 -bottom-1" />
    </div>
  );
}

// ─── ResizablePanes ───────────────────────────────────────────────────────────

export default function ResizablePanes({
  leftWidth,
  rightWidth,
  onLeftResize,
  onRightResize,
  leftMinWidth = 160,
  leftMaxWidth = 340,
  rightMinWidth = 280,
  children,
}: ResizablePanesProps) {
  const [leftContent, middleContent, rightContent] = children;

  // Each handle stores its own drag origin in a ref (stable across renders,
  // no stale-closure issues because we read it synchronously on pointermove).
  const leftOrigin = useRef<{ startX: number; startW: number } | null>(null);
  const rightOrigin = useRef<{ startX: number; startW: number } | null>(null);

  // ── Left handle ─────────────────────────────────────────────────────────────
  const leftPointerDown = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      e.preventDefault();
      leftOrigin.current = { startX: e.clientX, startW: leftWidth };
      (e.currentTarget as HTMLDivElement).setPointerCapture(e.pointerId);
    },
    [leftWidth]
  );

  const leftPointerMove = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      if (!leftOrigin.current) return;
      const next = Math.min(
        leftMaxWidth,
        Math.max(leftMinWidth, leftOrigin.current.startW + (e.clientX - leftOrigin.current.startX))
      );
      onLeftResize(next);
    },
    [leftMaxWidth, leftMinWidth, onLeftResize]
  );

  const leftPointerUp = useCallback((_e: React.PointerEvent<HTMLDivElement>) => {
    leftOrigin.current = null;
  }, []);

  // ── Right handle ─────────────────────────────────────────────────────────────
  const rightPointerDown = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      e.preventDefault();
      rightOrigin.current = { startX: e.clientX, startW: rightWidth };
      (e.currentTarget as HTMLDivElement).setPointerCapture(e.pointerId);
    },
    [rightWidth]
  );

  const rightPointerMove = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      if (!rightOrigin.current) return;
      // Dragging handle right → cursor moves right → smaller right pane
      const next = Math.max(
        rightMinWidth,
        rightOrigin.current.startW - (e.clientX - rightOrigin.current.startX)
      );
      onRightResize(next);
    },
    [rightMinWidth, onRightResize]
  );

  const rightPointerUp = useCallback((_e: React.PointerEvent<HTMLDivElement>) => {
    rightOrigin.current = null;
  }, []);

  const showRight = rightWidth > 0;

  return (
    <div className="flex flex-1 min-h-0 min-w-0 overflow-hidden">
      {/* Left pane */}
      <div
        className="shrink-0 flex flex-col min-h-0 overflow-hidden bg-[#0c1220]"
        style={{ width: leftWidth }}
      >
        {leftContent}
      </div>

      {/* Left drag handle */}
      <DragHandle
        onPointerDown={leftPointerDown}
        onPointerMove={leftPointerMove}
        onPointerUp={leftPointerUp}
      />

      {/* Middle pane — takes all remaining space */}
      <div className="flex-1 flex flex-col min-h-0 min-w-0 overflow-hidden">
        {middleContent}
      </div>

      {/* Right drag handle + pane — only when preview is open */}
      {showRight && (
        <>
          <DragHandle
            onPointerDown={rightPointerDown}
            onPointerMove={rightPointerMove}
            onPointerUp={rightPointerUp}
          />
          <div
            className="shrink-0 flex flex-col min-h-0 overflow-hidden"
            style={{ width: rightWidth }}
          >
            {rightContent}
          </div>
        </>
      )}
    </div>
  );
}
