import {
  ChevronLeft,
  ChevronRight,
  FolderOpen,
  LayoutGrid,
  List,
  Loader2,
  Plus,
  Search,
  Upload,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { type Project, projectsApi } from "@/api/projects";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

const PAGE_SIZE = 20;
const VIEW_KEY = "inkscape-mcp.projects.view";

type SortKey = "updated" | "name" | "revisions";
const selectClass =
  "h-9 rounded-md border border-slate-800 bg-slate-950 px-2 text-sm text-slate-200";

/** SVG preview on a light checkerboard, so transparent and dark art both show. */
export function SvgPreview({
  src,
  alt,
  className = "",
}: {
  src: string;
  alt: string;
  className?: string;
}) {
  return (
    <div
      className={`flex items-center justify-center overflow-hidden rounded-md border border-slate-800 bg-[length:16px_16px] ${className}`}
      style={{
        backgroundColor: "#f8fafc",
        backgroundImage:
          "linear-gradient(45deg,#e2e8f0 25%,transparent 25%),linear-gradient(-45deg,#e2e8f0 25%,transparent 25%),linear-gradient(45deg,transparent 75%,#e2e8f0 75%),linear-gradient(-45deg,transparent 75%,#e2e8f0 75%)",
        backgroundPosition: "0 0,0 8px,8px -8px,-8px 0",
      }}
    >
      <img
        src={src}
        alt={alt}
        className="max-h-full max-w-full object-contain"
      />
    </div>
  );
}

export function Projects() {
  const navigate = useNavigate();
  const fileInput = useRef<HTMLInputElement>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("all");
  const [sort, setSort] = useState<SortKey>("updated");
  const [page, setPage] = useState(1);
  const [view, setView] = useState<"grid" | "list">(
    () => (localStorage.getItem(VIEW_KEY) as "grid" | "list") || "grid",
  );

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setProjects(await projectsApi.list());
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    localStorage.setItem(VIEW_KEY, view);
  }, [view]);

  // Any change to what is shown starts again at page 1.
  useEffect(() => setPage(1), [query, filter, sort]);

  const tags = useMemo(
    () => [...new Set(projects.flatMap((p) => p.tags))].sort(),
    [projects],
  );

  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = projects.filter((p) => {
      if (filter === "demos" && !p.is_builtin) return false;
      if (filter === "mine" && p.is_builtin) return false;
      if (filter.startsWith("tag:") && !p.tags.includes(filter.slice(4)))
        return false;
      if (!q) return true;
      return [p.name, p.description, ...p.tags].some((s) =>
        s.toLowerCase().includes(q),
      );
    });
    return list.sort((a, b) => {
      if (sort === "name") return a.name.localeCompare(b.name);
      if (sort === "revisions") return b.current_rev - a.current_rev;
      return b.updated_at.localeCompare(a.updated_at);
    });
  }, [projects, query, filter, sort]);

  const pages = Math.max(1, Math.ceil(shown.length / PAGE_SIZE));
  const pageItems = shown.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);

  const createBlank = useCallback(async () => {
    setBusy(true);
    setError(null);
    try {
      const p = await projectsApi.create({ name: "Untitled project" });
      navigate(`/projects/${p.id}`);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }, [navigate]);

  const importFile = useCallback(
    async (file: File) => {
      setBusy(true);
      setError(null);
      try {
        const svg = await file.text();
        const p = await projectsApi.create({
          name: file.name.replace(/\.svg$/i, ""),
          svg,
        });
        navigate(`/projects/${p.id}`);
      } catch (e) {
        setError(`Import failed: ${(e as Error).message}`);
      } finally {
        setBusy(false);
      }
    },
    [navigate],
  );

  return (
    <div className="space-y-6 p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="flex h-8 w-8 items-center justify-center rounded-md border border-slate-800 bg-slate-900/50 text-blue-400">
            <FolderOpen className="h-4 w-4" />
          </div>
          <div>
            <h1 className="text-lg font-semibold text-slate-100">Projects</h1>
            <p className="text-sm text-slate-200">
              SVG documents with full revision history. Open one to run Inkscape
              operations on it.
            </p>
          </div>
        </div>
        <div className="flex gap-2">
          <Button
            size="sm"
            onClick={createBlank}
            disabled={busy}
            className="bg-blue-600 text-white hover:bg-blue-500"
          >
            <Plus className="mr-1 h-3 w-3" /> New blank
          </Button>
          <Button
            size="sm"
            variant="outline"
            disabled={busy}
            onClick={() => fileInput.current?.click()}
            className="border-slate-800 text-slate-300"
          >
            <Upload className="mr-1 h-3 w-3" /> Import SVG
          </Button>
          <input
            ref={fileInput}
            type="file"
            accept=".svg,image/svg+xml"
            className="hidden"
            data-testid="import-svg"
            onChange={(e) => {
              const f = e.target.files?.[0];
              e.target.value = "";
              if (f) importFile(f);
            }}
          />
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-56 flex-1">
          <Search className="absolute left-2 top-2.5 h-4 w-4 text-slate-500" />
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search name, description, tag"
            className="border-slate-800 bg-slate-950 pl-8 text-slate-200"
          />
        </div>
        <select
          aria-label="Filter"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          className={selectClass}
        >
          <option value="all">All projects</option>
          <option value="mine">My projects</option>
          <option value="demos">Demos</option>
          {tags.map((t) => (
            <option key={t} value={`tag:${t}`}>
              Tag: {t}
            </option>
          ))}
        </select>
        <select
          aria-label="Sort"
          value={sort}
          onChange={(e) => setSort(e.target.value as SortKey)}
          className={selectClass}
        >
          <option value="updated">Last changed</option>
          <option value="name">Name</option>
          <option value="revisions">Most revisions</option>
        </select>
        <div className="flex rounded-md border border-slate-800">
          <button
            type="button"
            title="Grid"
            onClick={() => setView("grid")}
            className={`p-2 ${view === "grid" ? "bg-slate-800 text-slate-100" : "text-slate-400"}`}
          >
            <LayoutGrid className="h-4 w-4" />
          </button>
          <button
            type="button"
            title="List"
            onClick={() => setView("list")}
            className={`p-2 ${view === "list" ? "bg-slate-800 text-slate-100" : "text-slate-400"}`}
          >
            <List className="h-4 w-4" />
          </button>
        </div>
        <span className="text-sm text-slate-400" data-testid="project-count">
          {shown.length} of {projects.length}
        </span>
      </div>

      {error && (
        <div className="rounded-lg border border-red-800 bg-red-950/20 px-4 py-2 text-sm text-red-400">
          {error}
        </div>
      )}

      {loading ? (
        <div className="flex items-center gap-2 text-sm text-slate-200">
          <Loader2 className="h-4 w-4 animate-spin" /> Loading projects...
        </div>
      ) : shown.length === 0 ? (
        <p className="text-sm text-slate-400">
          {projects.length === 0
            ? "No projects yet. Create a blank one or import an SVG."
            : "No project matches the search or filter."}
        </p>
      ) : view === "grid" ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {pageItems.map((p) => (
            <Link
              key={p.id}
              to={`/projects/${p.id}`}
              className="group space-y-2 rounded-lg border border-slate-800 bg-slate-950/50 p-3 transition hover:border-blue-700"
            >
              <SvgPreview
                src={projectsApi.svgUrl(p)}
                alt={p.name}
                className="h-40 w-full"
              />
              <div className="flex items-center justify-between gap-2">
                <span className="truncate text-sm font-medium text-slate-200 group-hover:text-blue-300">
                  {p.name}
                </span>
                <span className="shrink-0 text-xs text-slate-500">
                  r{p.current_rev}
                </span>
              </div>
              <p className="line-clamp-2 min-h-8 text-xs text-slate-400">
                {p.description}
              </p>
              <div className="flex flex-wrap gap-1">
                {p.is_builtin && (
                  <Badge className="bg-blue-950 text-blue-300">demo</Badge>
                )}
                {p.tags.map((t) => (
                  <Badge
                    key={t}
                    variant="outline"
                    className="border-slate-700 text-slate-400"
                  >
                    {t}
                  </Badge>
                ))}
              </div>
            </Link>
          ))}
        </div>
      ) : (
        <div className="divide-y divide-slate-800 rounded-lg border border-slate-800">
          {pageItems.map((p) => (
            <Link
              key={p.id}
              to={`/projects/${p.id}`}
              className="flex items-center gap-4 p-3 hover:bg-slate-900/60"
            >
              <SvgPreview
                src={projectsApi.svgUrl(p)}
                alt={p.name}
                className="h-12 w-16 shrink-0"
              />
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2">
                  <span className="truncate text-sm text-slate-200">
                    {p.name}
                  </span>
                  {p.is_builtin && (
                    <Badge className="bg-blue-950 text-blue-300">demo</Badge>
                  )}
                </div>
                <p className="truncate text-xs text-slate-400">
                  {p.description}
                </p>
              </div>
              <span className="text-xs text-slate-500">r{p.current_rev}</span>
              <span className="w-40 text-right text-xs text-slate-500">
                {new Date(p.updated_at).toLocaleString()}
              </span>
            </Link>
          ))}
        </div>
      )}

      {pages > 1 && (
        <div className="flex items-center justify-center gap-2 text-sm text-slate-300">
          <Button
            size="sm"
            variant="outline"
            disabled={page === 1}
            onClick={() => setPage(page - 1)}
            className="border-slate-800"
          >
            <ChevronLeft className="h-4 w-4" />
          </Button>
          Page {page} of {pages}
          <Button
            size="sm"
            variant="outline"
            disabled={page === pages}
            onClick={() => setPage(page + 1)}
            className="border-slate-800"
          >
            <ChevronRight className="h-4 w-4" />
          </Button>
        </div>
      )}
    </div>
  );
}
