import {
  ArrowLeft,
  Copy,
  Download,
  ExternalLink,
  History,
  Loader2,
  Pencil,
  Play,
  RotateCcw,
  Save,
  Trash2,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  type ApplyResult,
  type Project,
  projectsApi,
  type QuickAction,
} from "@/api/projects";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { SvgPreview } from "@/pages/projects";

type Notice = { kind: "ok" | "warn" | "error"; text: string } | null;

function describeDiff(diff: ApplyResult["diff"]): string {
  if (!diff) return "";
  const parts = Object.entries(diff.elements).map(
    ([tag, n]) => `${n > 0 ? "+" : ""}${n} ${tag}`,
  );
  for (const [attr, [from, to]] of Object.entries(diff.canvas))
    parts.push(`${attr} ${from ?? "-"} -> ${to ?? "-"}`);
  return parts.join(", ");
}

const noticeClass = {
  ok: "border-emerald-800 bg-emerald-950/20 text-emerald-300",
  warn: "border-amber-800 bg-amber-950/20 text-amber-300",
  error: "border-red-800 bg-red-950/20 text-red-400",
};

export function ProjectDetail() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const [project, setProject] = useState<Project | null>(null);
  const [actions, setActions] = useState<QuickAction[]>([]);
  const [viewRev, setViewRev] = useState<number | null>(null);
  const [running, setRunning] = useState<string | null>(null);
  const [notice, setNotice] = useState<Notice>(null);
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [tool, setTool] = useState("inkscape_vector");
  const [operation, setOperation] = useState("");
  const [paramsText, setParamsText] = useState("{}");

  const load = useCallback(async () => {
    try {
      const p = await projectsApi.get(id);
      setProject(p);
      setName(p.name);
      setDescription(p.description);
    } catch (e) {
      setNotice({ kind: "error", text: (e as Error).message });
    }
  }, [id]);

  useEffect(() => {
    load();
    projectsApi
      .quickActions()
      .then(setActions)
      .catch(() => setActions([]));
  }, [load]);

  // Back from the Inkscape window: refresh whether the working copy was saved.
  useEffect(() => {
    const onFocus = () => {
      projectsApi
        .get(id)
        .then(setProject)
        .catch(() => {});
    };
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  }, [id]);

  /** Responses other than GET carry no `edit`; keep the status we have. */
  const updateProject = useCallback((p: Project) => {
    setProject((prev) => ({
      ...p,
      edit: p.edit !== undefined ? p.edit : (prev?.edit ?? null),
    }));
  }, []);

  const groups = useMemo(() => {
    const g = new Map<string, QuickAction[]>();
    for (const a of actions) g.set(a.group, [...(g.get(a.group) ?? []), a]);
    return [...g.entries()];
  }, [actions]);

  const apply = useCallback(
    async (
      key: string,
      body: {
        tool: string;
        operation: string;
        params?: Record<string, unknown>;
        label?: string;
      },
    ) => {
      setRunning(key);
      setNotice(null);
      try {
        const r = await projectsApi.apply(id, body);
        if (!r.success) {
          setNotice({ kind: "error", text: r.error || "Operation failed" });
          return;
        }
        updateProject(r.project);
        setViewRev(null);
        const what = body.label ?? body.operation;
        const rev = `r${r.project.current_rev}`;
        setNotice(
          r.changed
            ? {
                kind: "ok",
                text: `${what}: saved as ${rev}. ${describeDiff(r.diff)}`,
              }
            : {
                kind: "warn",
                text: `${what} ran and was saved as ${rev}, but no element count or canvas size changed. Style or path data may still differ.`,
              },
        );
      } catch (e) {
        setNotice({ kind: "error", text: (e as Error).message });
      } finally {
        setRunning(null);
      }
    },
    [id, updateProject],
  );

  const runAdvanced = useCallback(() => {
    let params: Record<string, unknown>;
    try {
      params = JSON.parse(paramsText || "{}");
    } catch {
      setNotice({ kind: "error", text: "Params must be valid JSON" });
      return;
    }
    apply("advanced", { tool, operation, params });
  }, [apply, tool, operation, paramsText]);

  const revert = useCallback(
    async (rev: number) => {
      setRunning(`revert-${rev}`);
      try {
        updateProject(await projectsApi.revert(id, rev));
        setViewRev(null);
        setNotice({ kind: "ok", text: `Reverted to r${rev}` });
      } catch (e) {
        setNotice({ kind: "error", text: (e as Error).message });
      } finally {
        setRunning(null);
      }
    },
    [id, updateProject],
  );

  const saveMeta = useCallback(async () => {
    try {
      updateProject(await projectsApi.update(id, { name, description }));
      setEditing(false);
    } catch (e) {
      setNotice({ kind: "error", text: (e as Error).message });
    }
  }, [id, name, description, updateProject]);

  const openInInkscape = useCallback(async () => {
    setRunning("open");
    setNotice(null);
    try {
      const { edit } = await projectsApi.openInInkscape(id);
      setProject((prev) => (prev ? { ...prev, edit } : prev));
      setNotice({
        kind: "ok",
        text: edit.reused
          ? "Inkscape opened on your existing working copy."
          : `Inkscape opened on a working copy of r${edit.base_rev}. Save there (Ctrl+S), then come back to store it as a revision.`,
      });
    } catch (e) {
      setNotice({ kind: "error", text: (e as Error).message });
    } finally {
      setRunning(null);
    }
  }, [id]);

  const commitEdit = useCallback(async () => {
    setRunning("commit");
    setNotice(null);
    try {
      const r = await projectsApi.commitEdit(id);
      setProject({ ...r.project, edit: null });
      setViewRev(null);
      const rev = `r${r.project.current_rev}`;
      setNotice(
        r.changed
          ? {
              kind: "ok",
              text: `Inkscape edits saved as ${rev}. ${describeDiff(r.diff)}`,
            }
          : {
              kind: "warn",
              text: `Inkscape edits saved as ${rev}; no element count or canvas size changed. Style or path data may still differ.`,
            },
      );
    } catch (e) {
      setNotice({ kind: "error", text: (e as Error).message });
    } finally {
      setRunning(null);
    }
  }, [id]);

  const discardEdit = useCallback(async () => {
    if (
      !window.confirm(
        "Discard the Inkscape working copy? Edits saved there are lost; revisions are not touched. Close the Inkscape window first.",
      )
    )
      return;
    try {
      await projectsApi.discardEdit(id);
      setProject((prev) => (prev ? { ...prev, edit: null } : prev));
      setNotice({ kind: "ok", text: "Working copy discarded." });
    } catch (e) {
      setNotice({ kind: "error", text: (e as Error).message });
    }
  }, [id]);

  const duplicate = useCallback(async () => {
    try {
      const copy = await projectsApi.duplicate(id);
      navigate(`/projects/${copy.id}`);
    } catch (e) {
      setNotice({ kind: "error", text: (e as Error).message });
    }
  }, [id, navigate]);

  const remove = useCallback(async () => {
    if (
      !project ||
      !window.confirm(`Delete "${project.name}" and all its revisions?`)
    )
      return;
    try {
      await projectsApi.remove(id);
      navigate("/projects");
    } catch (e) {
      setNotice({ kind: "error", text: (e as Error).message });
    }
  }, [id, project, navigate]);

  if (!project) {
    return (
      <div className="space-y-4 p-6">
        <Link to="/projects" className="text-sm text-blue-400 hover:underline">
          <ArrowLeft className="mr-1 inline h-4 w-4" /> Projects
        </Link>
        {notice ? (
          <p className="text-sm text-red-400">{notice.text}</p>
        ) : (
          <Loader2 className="h-4 w-4 animate-spin text-slate-400" />
        )}
      </div>
    );
  }

  const shownRev = viewRev ?? project.current_rev;
  const busy = running !== null;

  return (
    <div className="space-y-4 p-6">
      <Link to="/projects" className="text-sm text-blue-400 hover:underline">
        <ArrowLeft className="mr-1 inline h-4 w-4" /> Projects
      </Link>

      <div className="flex flex-wrap items-start justify-between gap-3">
        {editing ? (
          <div className="flex min-w-80 flex-1 flex-col gap-2">
            <Input
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="border-slate-800 bg-slate-950 text-slate-100"
            />
            <Input
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Description"
              className="border-slate-800 bg-slate-950 text-slate-200"
            />
            <div className="flex gap-2">
              <Button size="sm" onClick={saveMeta} className="bg-blue-600">
                Save
              </Button>
              <Button
                size="sm"
                variant="outline"
                onClick={() => setEditing(false)}
                className="border-slate-800"
              >
                Cancel
              </Button>
            </div>
          </div>
        ) : (
          <div>
            <h1 className="flex items-center gap-2 text-lg font-semibold text-slate-100">
              {project.name}
              {project.is_builtin && (
                <Badge className="bg-blue-950 text-blue-300">demo</Badge>
              )}
            </h1>
            <p className="text-sm text-slate-300">{project.description}</p>
            <div className="mt-1 flex flex-wrap gap-1">
              {project.tags.map((t) => (
                <Badge
                  key={t}
                  variant="outline"
                  className="border-slate-700 text-slate-400"
                >
                  {t}
                </Badge>
              ))}
            </div>
          </div>
        )}
        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            onClick={openInInkscape}
            disabled={busy}
            title="Open a working copy in the Inkscape app on this computer"
            className="bg-blue-600 text-white hover:bg-blue-500"
          >
            {running === "open" ? (
              <Loader2 className="mr-1 h-3 w-3 animate-spin" />
            ) : (
              <ExternalLink className="mr-1 h-3 w-3" />
            )}
            Open in Inkscape
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => setEditing(true)}
            className="border-slate-800 text-slate-300"
          >
            <Pencil className="mr-1 h-3 w-3" /> Rename
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={duplicate}
            className="border-slate-800 text-slate-300"
          >
            <Copy className="mr-1 h-3 w-3" /> Duplicate
          </Button>
          <a href={projectsApi.downloadUrl(project, shownRev)}>
            <Button
              size="sm"
              variant="outline"
              className="border-slate-800 text-slate-300"
            >
              <Download className="mr-1 h-3 w-3" /> Download r{shownRev}
            </Button>
          </a>
          {!project.is_builtin && (
            <Button
              size="sm"
              variant="outline"
              onClick={remove}
              className="border-slate-800 text-red-400"
            >
              <Trash2 className="mr-1 h-3 w-3" /> Delete
            </Button>
          )}
        </div>
      </div>

      {notice && (
        <div
          data-testid="project-notice"
          className={`rounded-lg border px-4 py-2 text-sm ${noticeClass[notice.kind]}`}
        >
          {notice.text}
        </div>
      )}

      {project.edit && (
        <div
          data-testid="inkscape-edit"
          className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-blue-900 bg-blue-950/30 px-4 py-2 text-sm text-blue-200"
        >
          <div className="space-y-0.5">
            <p>
              Inkscape working copy of r{project.edit.base_rev} is open.{" "}
              {project.edit.modified
                ? "It has been saved in Inkscape since it was opened."
                : "Not saved in Inkscape yet: save there (Ctrl+S) first."}
            </p>
            {project.edit.base_rev !== project.current_rev && (
              <p className="text-amber-300">
                The project moved on to r{project.current_rev} since then.
                Storing the copy makes it current; r{project.current_rev} stays
                in history.
              </p>
            )}
          </div>
          <div className="flex gap-2">
            <Button
              size="sm"
              onClick={commitEdit}
              disabled={busy || !project.edit.modified}
              className="bg-blue-600 text-white hover:bg-blue-500"
            >
              {running === "commit" ? (
                <Loader2 className="mr-1 h-3 w-3 animate-spin" />
              ) : (
                <Save className="mr-1 h-3 w-3" />
              )}
              Save Inkscape edits as revision
            </Button>
            <Button
              size="sm"
              variant="outline"
              onClick={discardEdit}
              disabled={busy}
              className="border-slate-700 text-slate-300"
            >
              <X className="mr-1 h-3 w-3" /> Discard
            </Button>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[1fr_22rem]">
        <div className="space-y-2">
          <SvgPreview
            src={projectsApi.svgUrl(project, shownRev)}
            alt={`${project.name} r${shownRev}`}
            className="h-[28rem] w-full p-4"
          />
          <p className="text-xs text-slate-400">
            Showing r{shownRev}
            {viewRev !== null && viewRev !== project.current_rev && (
              <>
                {" "}
                (current is r{project.current_rev}){" "}
                <button
                  type="button"
                  onClick={() => setViewRev(null)}
                  className="text-blue-400 hover:underline"
                >
                  show current
                </button>
              </>
            )}
          </p>
        </div>

        <div className="space-y-4">
          <section className="space-y-3 rounded-lg border border-slate-800 bg-slate-950/50 p-3">
            <h2 className="text-sm font-semibold text-slate-200">Operations</h2>
            {groups.map(([group, items]) => (
              <div key={group} className="space-y-1">
                <p className="text-xs uppercase tracking-wide text-slate-500">
                  {group}
                </p>
                <div className="flex flex-wrap gap-1">
                  {items.map((a) => (
                    <Button
                      key={a.id}
                      size="sm"
                      variant="outline"
                      title={a.description}
                      disabled={busy}
                      onClick={() =>
                        apply(a.id, {
                          tool: a.tool,
                          operation: a.operation,
                          params: a.params,
                          label: a.label,
                        })
                      }
                      className="border-slate-700 text-slate-200"
                    >
                      {running === a.id && (
                        <Loader2 className="mr-1 h-3 w-3 animate-spin" />
                      )}
                      {a.label}
                    </Button>
                  ))}
                </div>
              </div>
            ))}
            <details className="space-y-2">
              <summary className="cursor-pointer text-xs text-slate-400">
                Any tool (advanced)
              </summary>
              <Input
                value={tool}
                onChange={(e) => setTool(e.target.value)}
                placeholder="tool, e.g. inkscape_vector"
                className="mt-2 border-slate-800 bg-slate-950 font-mono text-xs text-slate-200"
              />
              <Input
                value={operation}
                onChange={(e) => setOperation(e.target.value)}
                placeholder="operation, e.g. path_simplify"
                className="border-slate-800 bg-slate-950 font-mono text-xs text-slate-200"
              />
              <textarea
                value={paramsText}
                onChange={(e) => setParamsText(e.target.value)}
                rows={3}
                aria-label="Params JSON"
                className="w-full rounded-md border border-slate-800 bg-slate-950 px-2 py-1 font-mono text-xs text-slate-200"
              />
              <p className="text-xs text-slate-500">
                input_path and output_path are filled in for you.
              </p>
              <Button
                size="sm"
                disabled={busy || !tool || !operation}
                onClick={runAdvanced}
                className="bg-blue-600 text-white"
              >
                {running === "advanced" ? (
                  <Loader2 className="mr-1 h-3 w-3 animate-spin" />
                ) : (
                  <Play className="mr-1 h-3 w-3" />
                )}
                Run
              </Button>
            </details>
          </section>

          <section className="space-y-2 rounded-lg border border-slate-800 bg-slate-950/50 p-3">
            <h2 className="flex items-center gap-1 text-sm font-semibold text-slate-200">
              <History className="h-4 w-4" /> History
            </h2>
            <ol className="max-h-80 space-y-1 overflow-y-auto">
              {project.revisions?.map((r) => (
                <li
                  key={r.rev}
                  className={`flex items-center gap-2 rounded px-2 py-1 text-xs ${r.rev === shownRev ? "bg-slate-800" : "hover:bg-slate-900"}`}
                >
                  <button
                    type="button"
                    onClick={() => setViewRev(r.rev)}
                    className="min-w-0 flex-1 text-left"
                    title={
                      r.operation
                        ? `${r.tool}.${r.operation} ${JSON.stringify(r.params)}`
                        : r.label
                    }
                  >
                    <span className="font-mono text-slate-400">r{r.rev}</span>{" "}
                    <span className="text-slate-200">{r.label}</span>
                    <span className="block text-slate-500">
                      {new Date(r.created_at).toLocaleString()} ·{" "}
                      {(r.size_bytes / 1024).toFixed(1)} KB
                      {r.rev === project.current_rev && " · current"}
                    </span>
                  </button>
                  {r.rev !== project.current_rev && (
                    <button
                      type="button"
                      title={`Make r${r.rev} current again`}
                      disabled={busy}
                      onClick={() => revert(r.rev)}
                      className="rounded p-1 text-slate-400 hover:bg-slate-700 hover:text-slate-100"
                    >
                      <RotateCcw className="h-3 w-3" />
                    </button>
                  )}
                </li>
              ))}
            </ol>
          </section>
        </div>
      </div>
    </div>
  );
}
