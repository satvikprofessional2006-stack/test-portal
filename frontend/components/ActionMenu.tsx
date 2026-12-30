"use client";

import React, { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Loader2, MoreVertical } from "lucide-react";

export interface ActionMenuItem {
  id: string;
  label: string;
  icon?: React.ComponentType<{ className?: string }>;
  onClick: () => void;
  disabled?: boolean;
  hidden?: boolean;
  destructive?: boolean;
  separatorBefore?: boolean;
  loading?: boolean;
  title?: string;
}

interface ActionMenuProps {
  items: ActionMenuItem[];
  ariaLabel?: string;
  align?: "left" | "right";
  className?: string;
}

export function ActionMenu({
  items,
  ariaLabel = "Row actions",
  align = "right",
  className = "",
}: ActionMenuProps) {
  const [open, setOpen] = useState(false);
  const [coords, setCoords] = useState<{ top: number; left: number; openUp: boolean }>({
    top: 0,
    left: 0,
    openUp: false,
  });
  const triggerRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);

  const visibleItems = items.filter((item) => !item.hidden);

  const updatePosition = () => {
    const btn = triggerRef.current;
    if (!btn) return;
    const rect = btn.getBoundingClientRect();
    const menuWidth = 208;
    const estimatedHeight = Math.min(360, visibleItems.length * 38 + 16);
    const spaceBelow = window.innerHeight - rect.bottom;
    const openUp = spaceBelow < estimatedHeight && rect.top > estimatedHeight;
    const top = openUp ? rect.top - 6 : rect.bottom + 6;
    let left = align === "right" ? rect.right - menuWidth : rect.left;
    left = Math.max(8, Math.min(left, window.innerWidth - menuWidth - 8));
    setCoords({ top, left, openUp });
  };

  useLayoutEffect(() => {
    if (!open) return;
    updatePosition();
  }, [open, visibleItems.length]);

  useEffect(() => {
    if (!open) return;
    const handleOutside = (e: MouseEvent) => {
      const target = e.target as Node;
      if (
        menuRef.current?.contains(target) ||
        triggerRef.current?.contains(target)
      ) {
        return;
      }
      setOpen(false);
    };
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        triggerRef.current?.focus();
      }
    };
    const handleScrollOrResize = () => setOpen(false);

    document.addEventListener("mousedown", handleOutside);
    document.addEventListener("keydown", handleKey);
    window.addEventListener("scroll", handleScrollOrResize, true);
    window.addEventListener("resize", handleScrollOrResize);
    return () => {
      document.removeEventListener("mousedown", handleOutside);
      document.removeEventListener("keydown", handleKey);
      window.removeEventListener("scroll", handleScrollOrResize, true);
      window.removeEventListener("resize", handleScrollOrResize);
    };
  }, [open]);

  if (visibleItems.length === 0) return null;

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        aria-label={ariaLabel}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={(e) => {
          e.stopPropagation();
          setOpen((prev) => !prev);
        }}
        className={`inline-flex items-center justify-center w-8 h-8 rounded-lg border border-transparent text-slate-400 hover:text-slate-100 hover:bg-slate-800/70 hover:border-slate-700 transition-colors cursor-pointer focus:outline-none focus:ring-2 focus:ring-blue-500/40 ${className}`}
      >
        <MoreVertical className="w-4 h-4" />
      </button>

      {open &&
        typeof document !== "undefined" &&
        createPortal(
          <div
            ref={menuRef}
            role="menu"
            style={{
              position: "fixed",
              top: coords.top,
              left: coords.left,
              transform: coords.openUp ? "translateY(-100%)" : undefined,
              width: 208,
              zIndex: 9999,
            }}
            className="rounded-xl border border-slate-700/80 bg-slate-900 shadow-2xl py-1.5 backdrop-blur-md"
            onClick={(e) => e.stopPropagation()}
          >
            {visibleItems.map((item) => {
              const Icon = item.loading ? Loader2 : item.icon;
              return (
                <React.Fragment key={item.id}>
                  {item.separatorBefore && (
                    <div className="my-1 border-t border-slate-800" role="separator" />
                  )}
                  <button
                    type="button"
                    role="menuitem"
                    disabled={item.disabled || item.loading}
                    title={item.title}
                    onClick={() => {
                      if (item.disabled || item.loading) return;
                      setOpen(false);
                      item.onClick();
                    }}
                    className={`w-full flex items-center gap-2.5 px-3 py-2 text-left text-xs font-medium transition-colors ${
                      item.disabled || item.loading
                        ? "opacity-45 cursor-not-allowed text-slate-500"
                        : item.destructive
                        ? "text-red-400 hover:bg-red-500/10 cursor-pointer"
                        : "text-slate-200 hover:bg-slate-800/80 cursor-pointer"
                    }`}
                  >
                    {Icon && (
                      <Icon
                        className={`w-3.5 h-3.5 shrink-0 ${
                          item.loading ? "animate-spin" : ""
                        }`}
                      />
                    )}
                    <span className="truncate">{item.label}</span>
                  </button>
                </React.Fragment>
              );
            })}
          </div>,
          document.body
        )}
    </>
  );
}

export default ActionMenu;
