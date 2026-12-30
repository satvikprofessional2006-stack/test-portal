"use client";

/**
 * DjangoFileTree
 *
 * A collapsible, hierarchical VS Code-style file-tree for the Django
 * multi-file coding workspace.
 *
 * Props:
 *   projectFiles   – { [path: string]: string }  (path → content map)
 *   starterFiles   – Array<{ path, is_protected }> from type_config
 *   activeFile     – currently selected file path
 *   onSelectFile   – callback when a file is clicked
 */

import { useState, useMemo } from "react";
import {
  ChevronRight,
  ChevronDown,
  Folder,
  FolderOpen,
  Lock,
  FileCode,
  FileText,
  FileJson,
  Settings,
  Database,
} from "lucide-react";

// ─── Types ────────────────────────────────────────────────────────────────────

export interface StarterFileMeta {
  path: string;
  is_protected: boolean;
}

interface TreeFile {
  type: "file";
  name: string;
  path: string;
  isProtected: boolean;
}

interface TreeFolder {
  type: "folder";
  name: string;
  children: TreeNode[];
}

type TreeNode = TreeFile | TreeFolder;

interface DjangoFileTreeProps {
  projectFiles: Record<string, string>;
  starterFiles?: StarterFileMeta[];
  activeFile: string;
  onSelectFile: (path: string) => void;
}

// ─── Helpers ──────────────────────────────────────────────────────────────────

/** Build a nested tree from a flat { path: content } map. */
function buildTree(
  paths: string[],
  protectedSet: Set<string>
): TreeNode[] {
  const root: TreeFolder = { type: "folder", name: "", children: [] };

  for (const filePath of paths) {
    const parts = filePath.split("/");
    let current = root;

    for (let i = 0; i < parts.length; i++) {
      const part = parts[i];
      const isLast = i === parts.length - 1;

      if (isLast) {
        // It's a file
        current.children.push({
          type: "file",
          name: part,
          path: filePath,
          isProtected: protectedSet.has(filePath),
        });
      } else {
        // It's a folder segment — find or create
        let folder = current.children.find(
          (n): n is TreeFolder => n.type === "folder" && n.name === part
        );
        if (!folder) {
          folder = { type: "folder", name: part, children: [] };
          current.children.push(folder);
        }
        current = folder;
      }
    }
  }

  // Sort: folders first, then files, both alphabetically
  const sortChildren = (nodes: TreeNode[]): TreeNode[] => {
    const folders = nodes
      .filter((n): n is TreeFolder => n.type === "folder")
      .sort((a, b) => a.name.localeCompare(b.name))
      .map((f) => ({ ...f, children: sortChildren(f.children) }));
    const files = nodes
      .filter((n): n is TreeFile => n.type === "file")
      .sort((a, b) => a.name.localeCompare(b.name));
    return [...folders, ...files];
  };

  return sortChildren(root.children);
}

/** Pick an appropriate icon for a filename. */
function FileIcon({
  name,
  active,
}: {
  name: string;
  active: boolean;
}) {
  const ext = name.split(".").pop()?.toLowerCase() ?? "";
  const cls = `w-3.5 h-3.5 shrink-0 ${active ? "text-blue-400" : "text-slate-500"}`;

  if (["json", "jsonc"].includes(ext))
    return <FileJson className={cls} />;
  if (["py", "pyi"].includes(ext))
    return <FileCode className={cls} />;
  if (["toml", "cfg", "ini", "env"].includes(ext))
    return <Settings className={cls} />;
  if (["sql", "sqlite", "db"].includes(ext))
    return <Database className={cls} />;
  if (["md", "txt", "rst"].includes(ext))
    return <FileText className={cls} />;
  return <FileCode className={cls} />;
}

// ─── FolderNode ───────────────────────────────────────────────────────────────

function FolderNodeView({
  folder,
  activeFile,
  onSelectFile,
  depth,
  defaultOpen,
}: {
  folder: TreeFolder;
  activeFile: string;
  onSelectFile: (path: string) => void;
  depth: number;
  defaultOpen: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const indent = depth * 12;

  return (
    <div>
      {/* Folder header row */}
      <button
        onClick={() => setOpen((o) => !o)}
        className="w-full text-left flex items-center gap-1.5 px-2 py-1 rounded-md text-slate-400 hover:text-slate-200 hover:bg-slate-800/50 transition-colors group"
        style={{ paddingLeft: `${8 + indent}px` }}
      >
        <span className="text-slate-500 flex-shrink-0">
          {open ? (
            <ChevronDown className="w-3 h-3" />
          ) : (
            <ChevronRight className="w-3 h-3" />
          )}
        </span>
        {open ? (
          <FolderOpen className="w-3.5 h-3.5 text-blue-400 shrink-0" />
        ) : (
          <Folder className="w-3.5 h-3.5 text-blue-400/70 shrink-0" />
        )}
        <span className="text-xs font-medium font-mono truncate text-slate-300 group-hover:text-slate-100">
          {folder.name}
        </span>
      </button>

      {/* Children */}
      {open && (
        <div
          className="border-l border-slate-700/40 ml-3.5"
          style={{ marginLeft: `${14 + indent}px` }}
        >
          {folder.children.map((child) =>
            child.type === "folder" ? (
              <FolderNodeView
                key={child.name}
                folder={child}
                activeFile={activeFile}
                onSelectFile={onSelectFile}
                depth={depth + 1}
                defaultOpen={true}
              />
            ) : (
              <FileNodeView
                key={child.path}
                file={child}
                activeFile={activeFile}
                onSelectFile={onSelectFile}
                depth={depth + 1}
              />
            )
          )}
        </div>
      )}
    </div>
  );
}

// ─── FileNode ─────────────────────────────────────────────────────────────────

function FileNodeView({
  file,
  activeFile,
  onSelectFile,
  depth,
}: {
  file: TreeFile;
  activeFile: string;
  onSelectFile: (path: string) => void;
  depth: number;
}) {
  const isActive = file.path === activeFile;
  const indent = depth * 12;

  return (
    <button
      onClick={() => onSelectFile(file.path)}
      title={file.isProtected ? `${file.path} (Read-only — Protected by faculty)` : file.path}
      className={`w-full text-left flex items-center gap-1.5 px-2 py-1 rounded-md text-xs font-mono transition-all ${
        isActive
          ? "bg-blue-600/20 text-blue-300 font-semibold border border-blue-500/30"
          : "text-slate-400 hover:text-slate-200 hover:bg-slate-800/40 border border-transparent"
      }`}
      style={{ paddingLeft: `${8 + indent}px` }}
    >
      <FileIcon name={file.name} active={isActive} />

      <span className="truncate flex-1">{file.name}</span>

      {file.isProtected ? (
        <span
          className="shrink-0 ml-1 text-[10px] text-amber-400 bg-amber-500/10 px-1 py-0.5 rounded border border-amber-500/20 flex items-center gap-0.5"
          title="Read-only (protected by faculty)"
        >
          <Lock className="w-2.5 h-2.5" />
        </span>
      ) : (
        <span
          className="shrink-0 ml-1 text-[10px] text-emerald-400 bg-emerald-500/10 px-1 py-0.5 rounded border border-emerald-500/20 opacity-0 group-hover:opacity-100 transition-opacity"
          title="Editable file"
        >
          ✏
        </span>
      )}
    </button>
  );
}

// ─── DjangoFileTree ───────────────────────────────────────────────────────────

export default function DjangoFileTree({
  projectFiles,
  starterFiles = [],
  activeFile,
  onSelectFile,
}: DjangoFileTreeProps) {
  const protectedSet = useMemo(
    () =>
      new Set(
        starterFiles.filter((f) => f.is_protected).map((f) => f.path)
      ),
    [starterFiles]
  );

  const tree = useMemo(
    () => buildTree(Object.keys(projectFiles).sort(), protectedSet),
    [projectFiles, protectedSet]
  );

  const totalFiles = Object.keys(projectFiles).length;
  const protectedCount = protectedSet.size;
  const editableCount = totalFiles - protectedCount;

  return (
    <div className="flex flex-col h-full select-none">
      {/* Header */}
      <div className="px-3 py-2 border-b border-border/60 flex items-center justify-between shrink-0">
        <span className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground flex items-center gap-1.5">
          <Folder className="w-3.5 h-3.5 text-blue-400" />
          Project Files
        </span>
        <div className="flex items-center gap-1.5">
          {editableCount > 0 && (
            <span className="text-[9px] text-emerald-400 bg-emerald-500/10 px-1.5 py-0.5 rounded border border-emerald-500/20 font-mono">
              {editableCount} edit
            </span>
          )}
          {protectedCount > 0 && (
            <span className="text-[9px] text-amber-400 bg-amber-500/10 px-1.5 py-0.5 rounded border border-amber-500/20 flex items-center gap-0.5 font-mono">
              <Lock className="w-2 h-2" />
              {protectedCount}
            </span>
          )}
        </div>
      </div>

      {/* Tree */}
      <div className="flex-1 overflow-y-auto py-1.5 px-1">
        {tree.length === 0 ? (
          <div className="px-3 py-4 text-[11px] text-slate-500 text-center italic">
            No project files
          </div>
        ) : (
          tree.map((node) =>
            node.type === "folder" ? (
              <FolderNodeView
                key={node.name}
                folder={node}
                activeFile={activeFile}
                onSelectFile={onSelectFile}
                depth={0}
                defaultOpen={true}
              />
            ) : (
              <FileNodeView
                key={node.path}
                file={node}
                activeFile={activeFile}
                onSelectFile={onSelectFile}
                depth={0}
              />
            )
          )
        )}
      </div>

      {/* Footer */}
      <div className="px-3 py-1.5 border-t border-border/40 shrink-0">
        <span className="text-[10px] text-slate-600 font-mono">
          {totalFiles} file{totalFiles !== 1 ? "s" : ""}
        </span>
      </div>
    </div>
  );
}
