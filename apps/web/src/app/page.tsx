"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowUp,
  Calendar,
  Check,
  Clock,
  FileSpreadsheet,
  FolderOpen,
  Hash,
  PanelLeftClose,
  PanelLeftOpen,
  Pencil,
  Plus,
  Search,
  Tag,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import AnalysisCard from "@/components/AnalysisCard";
import DataCheckPanel from "@/components/DataCheckPanel";
import type {
  AnalysisCardData,
  ColumnMeta,
  DatasetKnowledge,
  DatasetProfile,
  DatasetSummary,
  IngestionChange,
  SessionSummary,
  TimelineEvent,
} from "@/lib/types";

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

interface UploadState {
  dataset_id: string;
  dataset_version_id: string;
  session_id: string;
  filename: string;
  row_count: number;
  columns: ColumnMeta[];
  changes: IngestionChange[];
  available_sheets: string[];
  sheet_name: string | null;
  profile: DatasetProfile;
}

interface ConstraintChip {
  id: string;
  label: string;
}

export default function SlateWorkspace() {
  const [panelOpen, setPanelOpen] = useState(true);
  const [activeTab, setActiveTab] = useState<"files" | "history">("files");
  const [colSearch, setColSearch] = useState("");

  const [datasets, setDatasets] = useState<DatasetSummary[]>([]);
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [activeDatasetId, setActiveDatasetId] = useState<string | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [datasetVersionId, setDatasetVersionId] = useState<string | null>(null);
  const [activeFilename, setActiveFilename] = useState<string>("");
  const [activeRowCount, setActiveRowCount] = useState<number>(0);
  const [activeColumns, setActiveColumns] = useState<ColumnMeta[]>([]);

  const [editingDatasetId, setEditingDatasetId] = useState<string | null>(null);
  const [renameDraft, setRenameDraft] = useState<string>("");

  const [pendingCheck, setPendingCheck] = useState<UploadState | null>(null);
  const [showReviewColumns, setShowReviewColumns] = useState(false);
  const [availableSheets, setAvailableSheets] = useState<string[]>([]);
  const [activeSheetName, setActiveSheetName] = useState<string | null>(null);
  const [ingestionChanges, setIngestionChanges] = useState<IngestionChange[]>([]);
  const [profile, setProfile] = useState<DatasetProfile | null>(null);
  const [knowledge, setKnowledge] = useState<DatasetKnowledge | null>(null);
  const [overallSummary, setOverallSummary] = useState<string>("");
  const [cards, setCards] = useState<AnalysisCardData[]>([]);
  const [timeline, setTimeline] = useState<TimelineEvent[]>([]);

  const [question, setQuestion] = useState("");
  const [constraints, setConstraints] = useState<ConstraintChip[]>([]);
  const [addingConstraint, setAddingConstraint] = useState(false);
  const [cCol, setCCol] = useState("");
  const [cOp, setCOp] = useState("=");
  const [cVal, setCVal] = useState("");

  const [busy, setBusy] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorBanner, setErrorBanner] = useState<{ reason: string; suggestion?: string } | null>(null);

  const fileInputRef = useRef<HTMLInputElement>(null);

  // Collapse left panel automatically on small screens
  useEffect(() => {
    if (typeof window !== "undefined" && window.innerWidth < 1024) {
      setPanelOpen(false);
    }
  }, []);

  async function refreshLists() {
    try {
      const [d, s] = await Promise.all([
        fetch(`${API_URL}/api/datasets`).then((r) => r.json()),
        fetch(`${API_URL}/api/sessions`).then((r) => r.json()),
      ]);
      setDatasets(Array.isArray(d) ? d : []);
      setSessions(Array.isArray(s) ? s : []);
    } catch {
      // Backend starting up
    }
  }

  useEffect(() => {
    refreshLists();
    const saved = window.localStorage.getItem("slate_last_session");
    if (saved) {
      loadSession(saved);
    }
  }, []);

  async function loadSession(sid: string) {
    try {
      const res = await fetch(`${API_URL}/api/sessions/${sid}`);
      if (!res.ok) return;
      const data = await res.json();
      setSessionId(data.session.session_id);
      setActiveDatasetId(data.session.dataset_id);
      setDatasetVersionId(data.session.dataset_version_id);
      window.localStorage.setItem("slate_last_session", data.session.session_id);

      const ver = data.dataset_version;
      if (ver) {
        setActiveFilename(ver.raw_uri?.split("/").pop()?.replace(/^ds_[^_]+_v_[^.]+/, data.session.title) || data.session.title);
        setActiveRowCount(ver.row_count || 0);
        setActiveColumns(ver.columns || []);
        setProfile(ver.profile || null);
        setKnowledge(ver.knowledge || null);
        setAvailableSheets(ver.available_sheets || []);
        setActiveSheetName(ver.sheet_name || null);
        setIngestionChanges(ver.changes || []);
      }
      setCards(data.cards || []);
      setTimeline(data.timeline || []);
      setPendingCheck(null);
      setShowReviewColumns(false);
      setErrorBanner(null);

      // Fetch exact dataset display name
      const dsRes = await fetch(`${API_URL}/api/datasets/${data.session.dataset_id}`);
      if (dsRes.ok) {
        const dsData = await dsRes.json();
        setActiveFilename(dsData.original_filename || dsData.name);
      }
    } catch {
      // ignore
    }
  }

  async function handleSwitchDataset(ds: DatasetSummary) {
    setBusy(true);
    setErrorBanner(null);
    setStatusMessage(`Opening ${ds.name}...`);
    try {
      const res = await fetch(`${API_URL}/api/datasets/${ds.dataset_id}/open`, { method: "POST" });
      if (!res.ok) return;
      const data = await res.json();
      setSessionId(data.session.session_id);
      setActiveDatasetId(ds.dataset_id);
      setDatasetVersionId(data.session.dataset_version_id);
      setActiveFilename(ds.original_filename || ds.name);
      setActiveRowCount(data.dataset_version?.row_count || ds.row_count);
      setActiveColumns(data.dataset_version?.columns || []);
      setProfile(data.dataset_version?.profile || null);
      setKnowledge(data.dataset_version?.knowledge || null);
      setAvailableSheets(data.dataset_version?.available_sheets || []);
      setActiveSheetName(data.dataset_version?.sheet_name || null);
      setIngestionChanges(data.dataset_version?.changes || []);
      setCards(data.cards || []);
      setTimeline(data.timeline || []);
      setPendingCheck(null);
      setShowReviewColumns(false);
      setConstraints([]);
      window.localStorage.setItem("slate_last_session", data.session.session_id);
    } finally {
      setBusy(false);
      setStatusMessage(null);
    }
  }

  async function handleRenameDataset(datasetId: string) {
    const trimmed = renameDraft.trim();
    if (!trimmed) {
      setEditingDatasetId(null);
      return;
    }
    const res = await fetch(`${API_URL}/api/datasets/${datasetId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: trimmed }),
    });
    setEditingDatasetId(null);
    if (res.ok) {
      if (activeDatasetId === datasetId) {
        setActiveFilename(trimmed);
      }
      await refreshLists();
    }
  }

  async function handleDeleteDataset(datasetId: string) {
    const res = await fetch(`${API_URL}/api/datasets/${datasetId}`, { method: "DELETE" });
    if (res.ok) {
      if (activeDatasetId === datasetId) {
        setActiveDatasetId(null);
        setSessionId(null);
        setDatasetVersionId(null);
        setActiveFilename("");
        setActiveRowCount(0);
        setActiveColumns([]);
        setProfile(null);
        setKnowledge(null);
        setCards([]);
        setTimeline([]);
        setPendingCheck(null);
        window.localStorage.removeItem("slate_last_session");
      }
      await refreshLists();
    }
  }

  async function handleFileUpload(file: File) {
    setBusy(true);
    setErrorBanner(null);
    setStatusMessage("Uploading and profiling dataset...");
    try {
      const form = new FormData();
      form.append("file", file);
      const res = await fetch(`${API_URL}/api/upload`, { method: "POST", body: form });
      const rawText = await res.text();
      let data: any = {};
      try {
        data = rawText ? JSON.parse(rawText) : {};
      } catch {
        data = { detail: rawText || `Server returned HTTP ${res.status}` };
      }
      if (!res.ok) {
        setErrorBanner({ reason: data.detail || `Upload failed (HTTP ${res.status}).` });
        return;
      }
      setActiveDatasetId(data.dataset_id);
      setSessionId(data.session_id);
      setDatasetVersionId(data.dataset_version_id);
      setActiveFilename(data.filename);
      setActiveRowCount(data.row_count);
      setActiveColumns(data.columns || []);
      setProfile(data.profile || null);
      setAvailableSheets(data.available_sheets || []);
      setActiveSheetName(data.sheet_name || null);
      setIngestionChanges(data.changes || []);
      setCards([]);
      setKnowledge(null);
      setOverallSummary("");
      setConstraints([]);
      setShowReviewColumns(false);
      window.localStorage.setItem("slate_last_session", data.session_id);

      // Stop and ask ONLY when something blocks analysis (e.g., choosing among multiple Excel sheets)
      if ((data.available_sheets || []).length > 1) {
        setPendingCheck(data);
        await refreshLists();
        const ws = await fetch(`${API_URL}/api/sessions/${data.session_id}`).then((r) => r.json());
        setTimeline(ws.timeline || []);
        return;
      }

      // Otherwise run automatic analysis immediately without a confirm step
      setPendingCheck(null);
      setStatusMessage("Running automatic analysis...");
      const discRes = await fetch(`${API_URL}/api/discover`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: data.session_id,
          dataset_version_id: data.dataset_version_id,
        }),
      });
      const discData = await discRes.json();
      if (!discRes.ok) {
        setErrorBanner({ reason: discData.detail || "Automatic analysis failed." });
        return;
      }
      setKnowledge(discData.knowledge || null);
      setOverallSummary(discData.overall_summary || "");
      setCards(discData.cards || []);
      await refreshLists();
      const ws = await fetch(`${API_URL}/api/sessions/${data.session_id}`).then((r) => r.json());
      setTimeline(ws.timeline || []);
    } catch {
      setErrorBanner({ reason: "Could not reach the SLATE API server." });
    } finally {
      setBusy(false);
      setStatusMessage(null);
    }
  }

  async function handleConfirmAndDiscover(
    sheet: string | null,
    overrides: Record<string, string>,
    updatedKnowledgeCols?: import("@/lib/types").KnowledgeColumn[]
  ) {
    const targetVerId = pendingCheck?.dataset_version_id || datasetVersionId;
    const targetSessId = pendingCheck?.session_id || sessionId;
    if (!targetVerId || !targetSessId) return;
    setBusy(true);
    setErrorBanner(null);
    setStatusMessage("Applying column settings and running analysis...");
    try {
      const confRes = await fetch(
        `${API_URL}/api/datasets/versions/${targetVerId}/confirm`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ sheet_name: sheet, type_overrides: overrides }),
        }
      );
      const confData = await confRes.json();
      if (!confRes.ok) {
        setErrorBanner({ reason: confData.detail || "Schema confirmation failed." });
        return;
      }
      const verId = confData.dataset_version_id;
      setDatasetVersionId(verId);
      setActiveRowCount(confData.profile?.row_count ?? activeRowCount);
      setActiveColumns(confData.columns || activeColumns);
      setProfile(confData.profile || profile);
      setAvailableSheets(confData.available_sheets || availableSheets);
      setActiveSheetName(confData.sheet_name || sheet);
      setIngestionChanges(confData.changes || ingestionChanges);

      if (updatedKnowledgeCols && knowledge) {
        const nextK = { ...knowledge, columns: updatedKnowledgeCols };
        await fetch(`${API_URL}/api/datasets/versions/${verId}/knowledge`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ knowledge: nextK, rerun_discovery: true }),
        });
      }

      const discRes = await fetch(`${API_URL}/api/discover`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: targetSessId,
          dataset_version_id: verId,
          force_refresh: !updatedKnowledgeCols,
        }),
      });
      const discData = await discRes.json();
      if (!discRes.ok) {
        setErrorBanner({ reason: discData.detail || "Automatic analysis failed." });
        return;
      }
      setKnowledge(discData.knowledge || null);
      setOverallSummary(discData.overall_summary || "");
      setCards(discData.cards || []);
      setPendingCheck(null);
      setShowReviewColumns(false);
      const ws = await fetch(`${API_URL}/api/sessions/${targetSessId}`).then((r) => r.json());
      setTimeline(ws.timeline || []);
      await refreshLists();
    } catch {
      setErrorBanner({ reason: "Failed to run automatic analysis." });
    } finally {
      setBusy(false);
      setStatusMessage(null);
    }
  }

  async function handleAsk(qOverride?: string) {
    const baseQ = (qOverride ?? question).trim();
    if (!baseQ || !datasetVersionId) return;
    const constraintText = constraints.map((c) => c.label).join(" AND ");
    const fullQuestion = constraintText ? `${baseQ} (with filter: ${constraintText})` : baseQ;

    setBusy(true);
    setErrorBanner(null);
    if (!qOverride) setQuestion("");
    setStatusMessage("Planning and running DuckDB query...");
    try {
      const res = await fetch(`${API_URL}/api/ask`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: sessionId,
          dataset_version_id: datasetVersionId,
          question: fullQuestion,
        }),
      });
      const data = await res.json();
      if (data.status === "ok" && data.card) {
        setCards((prev) => [...prev, data.card]);
      } else {
        setErrorBanner({
          reason: data.reason || "Could not answer this question.",
          suggestion: data.suggested_question,
        });
      }
      if (data.session_id) {
        setSessionId(data.session_id);
        window.localStorage.setItem("slate_last_session", data.session_id);
        const ws = await fetch(`${API_URL}/api/sessions/${data.session_id}`).then((r) => r.json());
        setTimeline(ws.timeline || []);
      }
      await refreshLists();
    } catch {
      setErrorBanner({ reason: "Network error while asking question." });
    } finally {
      setBusy(false);
      setStatusMessage(null);
    }
  }

  async function handleChangePrimaryOutcome(outcomeCol: string) {
    if (!datasetVersionId || !sessionId) return;
    setBusy(true);
    setErrorBanner(null);
    setStatusMessage(`Re-analyzing with primary outcome: ${outcomeCol}...`);
    try {
      const discRes = await fetch(`${API_URL}/api/discover`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: sessionId,
          dataset_version_id: datasetVersionId,
          primary_outcome: outcomeCol,
        }),
      });
      const discData = await discRes.json();
      if (!discRes.ok) {
        setErrorBanner({ reason: discData.detail || "Re-analysis failed." });
        return;
      }
      setKnowledge(discData.knowledge || null);
      setOverallSummary(discData.overall_summary || "");
      setCards(discData.cards || []);
      const ws = await fetch(`${API_URL}/api/sessions/${sessionId}`).then((r) => r.json());
      setTimeline(ws.timeline || []);
    } catch {
      setErrorBanner({ reason: "Failed to rerun analysis." });
    } finally {
      setBusy(false);
      setStatusMessage(null);
    }
  }

  // Group columns into Metrics, Dimensions, and Time strictly from actual schema/knowledge
  const groupedColumns = useMemo(() => {
    const q = colSearch.trim().toLowerCase();
    const kRoles = new Map((knowledge?.columns || []).map((k) => [k.name, k.role]));
    const metrics: ColumnMeta[] = [];
    const dimensions: ColumnMeta[] = [];
    const timeCols: ColumnMeta[] = [];

    for (const col of activeColumns) {
      if (q && !col.name.toLowerCase().includes(q)) continue;
      const role = kRoles.get(col.name);
      if (col.logical_type === "date" || col.logical_type === "timestamp" || role === "date") {
        timeCols.push(col);
      } else if (
        col.logical_type === "integer" ||
        col.logical_type === "float" ||
        col.logical_type === "decimal" ||
        role === "metric" ||
        role === "rate"
      ) {
        metrics.push(col);
      } else {
        dimensions.push(col);
      }
    }
    return { metrics, dimensions, timeCols };
  }, [activeColumns, knowledge, colSearch]);

  // Verified Key Highlights (up to 4 verified numbers + 2 short points, strictly from profile/cards)
  const highlights = useMemo(() => {
    if (!profile) return null;
    const stats: { label: string; value: string; sub?: string }[] = [
      {
        label: "Total Rows",
        value: profile.row_count.toLocaleString(),
        sub: `${profile.duplicate_rows} duplicates`,
      },
      {
        label: "Columns",
        value: String(profile.column_count),
        sub: `${groupedColumns.metrics.length} metrics · ${groupedColumns.dimensions.length} dims`,
      },
    ];

    // Focus highlights on primary_outcome (never total an average-only outcome)
    const numProfiles = profile.columns.filter(
      (c) => (c.logical_type === "integer" || c.logical_type === "float" || c.logical_type === "decimal") && c.mean !== null
    );
    const poName = knowledge?.primary_outcome;
    const poProfile = poName ? numProfiles.find((c) => c.name === poName) : undefined;
    const picks = poProfile ? [poProfile] : numProfiles.slice(0, 1);
    for (const p of picks) {
      stats.push({
        label: `Mean ${p.name}`,
        value: Number(p.mean).toLocaleString(undefined, { maximumFractionDigits: 2 }),
        sub: p.min !== null && p.max !== null ? `range ${p.min}–${p.max}` : undefined,
      });
    }

    const points: string[] = [];
    if (overallSummary) points.push(overallSummary);
    else if (knowledge?.summary) points.push(knowledge.summary);
    if (profile.quality_issues.length > 0) {
      points.push(profile.quality_issues[0]);
    } else if (cards.length > 0 && cards[0].key_finding) {
      if (!points.includes(cards[0].key_finding)) points.push(cards[0].key_finding);
    }

    return { stats: stats.slice(0, 4), points: points.slice(0, 2) };
  }, [profile, groupedColumns, knowledge, overallSummary, cards]);

  // 3 suggested questions grounded in this dataset
  const suggestedQuestions = useMemo(() => {
    const out: string[] = [];
    for (const card of cards) {
      for (const q of card.follow_up_questions || []) {
        if (!out.includes(q)) out.push(q);
        if (out.length >= 3) return out;
      }
    }
    const m = groupedColumns.metrics[0]?.name;
    const d = groupedColumns.dimensions[0]?.name;
    const t = groupedColumns.timeCols[0]?.name;
    if (m && d && out.length < 3) out.push(`What is the average ${m} by ${d}?`);
    if (m && t && out.length < 3) out.push(`Show the trend of ${m} over ${t}`);
    if (m && out.length < 3) out.push(`Which rows have unusual ${m} values?`);
    if (d && out.length < 3) out.push(`Show the distribution of ${d}`);
    return out.slice(0, 3);
  }, [cards, groupedColumns]);

  function addConstraint() {
    const col = cCol || activeColumns[0]?.name;
    const val = cVal.trim();
    if (!col || !val) return;
    setConstraints((prev) => [
      ...prev,
      { id: `${Date.now()}`, label: `${col} ${cOp} ${val}` },
    ]);
    setCVal("");
    setAddingConstraint(false);
  }

  return (
    <div className="flex h-screen overflow-hidden bg-white text-[#111111]">
      <input
        ref={fileInputRef}
        type="file"
        accept=".csv,.xlsx,.xls,.xlsm"
        className="hidden"
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) handleFileUpload(f);
          e.target.value = "";
        }}
      />

      {/* LEFT PANEL: Collapsible to icons; Files & History tabs */}
      <aside
        className={`${
          panelOpen ? "w-72" : "w-14"
        } flex shrink-0 flex-col border-r border-[#EAEAEA] bg-white transition-all duration-200`}
      >
        <div className="flex h-16 items-center justify-between border-b border-[#EAEAEA] px-3.5">
          {panelOpen && (
            <span className="text-[15px] font-semibold tracking-tight text-[#111111]">SLATE</span>
          )}
          <button
            onClick={() => setPanelOpen((v) => !v)}
            className="rounded-lg p-1.5 text-[#555555] hover:bg-[#F5F5F5] hover:text-[#111111]"
            title={panelOpen ? "Collapse sidebar" : "Expand sidebar"}
            aria-label={panelOpen ? "Collapse sidebar" : "Expand sidebar"}
          >
            {panelOpen ? <PanelLeftClose className="h-4 w-4" /> : <PanelLeftOpen className="h-4 w-4" />}
          </button>
        </div>

        {!panelOpen ? (
          <div className="flex flex-col items-center gap-3 py-4">
            <button
              onClick={() => {
                setPanelOpen(true);
                setActiveTab("files");
              }}
              className={`rounded-lg p-2 ${activeTab === "files" ? "bg-[#F5F5F5] text-[#111111]" : "text-[#666666]"}`}
              title="Files"
            >
              <FolderOpen className="h-4 w-4" />
            </button>
            <button
              onClick={() => {
                setPanelOpen(true);
                setActiveTab("history");
              }}
              className={`rounded-lg p-2 ${activeTab === "history" ? "bg-[#F5F5F5] text-[#111111]" : "text-[#666666]"}`}
              title="History"
            >
              <Clock className="h-4 w-4" />
            </button>
            <button
              onClick={() => fileInputRef.current?.click()}
              className="rounded-lg p-2 text-[#666666] hover:bg-[#F5F5F5] hover:text-[#111111]"
              title="Upload file"
            >
              <Upload className="h-4 w-4" />
            </button>
          </div>
        ) : (
          <>
            {/* Tabs: Files / History */}
            <div className="grid grid-cols-2 border-b border-[#EAEAEA] text-[13px] font-medium">
              <button
                onClick={() => setActiveTab("files")}
                className={`py-2.5 text-center transition ${
                  activeTab === "files"
                    ? "border-b-2 border-[#111111] text-[#111111]"
                    : "text-[#666666] hover:text-[#111111]"
                }`}
              >
                Files
              </button>
              <button
                onClick={() => setActiveTab("history")}
                className={`py-2.5 text-center transition ${
                  activeTab === "history"
                    ? "border-b-2 border-[#111111] text-[#111111]"
                    : "text-[#666666] hover:text-[#111111]"
                }`}
              >
                History
              </button>
            </div>

            {activeTab === "files" ? (
              <div className="flex-1 overflow-y-auto p-4 space-y-6">
                <div>
                  <div className="mb-2 flex items-center justify-between">
                    <span className="text-[13px] font-medium text-[#555555]">Datasets</span>
                    <button
                      onClick={() => fileInputRef.current?.click()}
                      className="inline-flex items-center gap-1 rounded-md border border-[#EAEAEA] px-2 py-1 text-[13px] font-medium text-[#111111] hover:bg-[#FAFAFA]"
                    >
                      <Plus className="h-3.5 w-3.5" /> Upload
                    </button>
                  </div>

                  {datasets.length === 0 ? (
                    <p className="text-[13px] text-[#777777]">No files uploaded yet.</p>
                  ) : (
                    <div className="space-y-1">
                      {datasets.map((d) => {
                        const isActive = d.dataset_id === activeDatasetId;
                        const isEditing = editingDatasetId === d.dataset_id;
                        return (
                          <div
                            key={d.dataset_id}
                            className={`group flex items-center justify-between rounded-lg px-2.5 py-2 text-[13px] ${
                              isActive ? "bg-[#F5F5F5] font-medium text-[#111111]" : "text-[#444444] hover:bg-[#FAFAFA]"
                            }`}
                          >
                            {isEditing ? (
                              <div className="flex flex-1 items-center gap-1">
                                <input
                                  value={renameDraft}
                                  onChange={(e) => setRenameDraft(e.target.value)}
                                  onKeyDown={(e) => {
                                    if (e.key === "Enter") handleRenameDataset(d.dataset_id);
                                    if (e.key === "Escape") setEditingDatasetId(null);
                                  }}
                                  autoFocus
                                  className="w-full rounded border border-[#EAEAEA] bg-white px-2 py-0.5 text-[13px]"
                                />
                                <button
                                  onClick={() => handleRenameDataset(d.dataset_id)}
                                  className="p-1 text-[#111111]"
                                  title="Save name"
                                >
                                  <Check className="h-3.5 w-3.5" />
                                </button>
                              </div>
                            ) : (
                              <>
                                <button
                                  onClick={() => handleSwitchDataset(d)}
                                  className="min-w-0 flex-1 truncate text-left"
                                >
                                  <div className="truncate">{d.name}</div>
                                  <div className="text-[13px] font-normal text-[#777777]">
                                    {d.row_count.toLocaleString()} rows &middot; {d.column_count} cols
                                  </div>
                                </button>
                                <div className="ml-1 flex shrink-0 items-center gap-0.5 opacity-0 transition group-hover:opacity-100">
                                  <button
                                    onClick={() => {
                                      setEditingDatasetId(d.dataset_id);
                                      setRenameDraft(d.name);
                                    }}
                                    className="rounded p-1 text-[#666666] hover:text-[#111111]"
                                    title="Rename"
                                  >
                                    <Pencil className="h-3.5 w-3.5" />
                                  </button>
                                  <button
                                    onClick={() => handleDeleteDataset(d.dataset_id)}
                                    className="rounded p-1 text-[#666666] hover:text-[#111111]"
                                    title="Delete"
                                  >
                                    <Trash2 className="h-3.5 w-3.5" />
                                  </button>
                                </div>
                              </>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>

                {activeColumns.length > 0 && (
                  <div className="space-y-4 border-t border-[#EAEAEA] pt-4">
                    <div className="relative">
                      <Search className="absolute left-2.5 top-2.5 h-3.5 w-3.5 text-[#888888]" />
                      <input
                        value={colSearch}
                        onChange={(e) => setColSearch(e.target.value)}
                        placeholder="Search columns..."
                        className="w-full rounded-lg border border-[#EAEAEA] bg-white py-1.5 pl-8 pr-3 text-[13px] text-[#111111] outline-none focus:border-[#CCCCCC]"
                      />
                    </div>

                    {groupedColumns.metrics.length > 0 && (
                      <div>
                        <div className="mb-1.5 text-[13px] font-medium text-[#666666]">
                          Metrics ({groupedColumns.metrics.length})
                        </div>
                        <div className="space-y-1">
                          {groupedColumns.metrics.map((c) => (
                            <button
                              key={c.name}
                              onClick={() =>
                                setConstraints((prev) => [
                                  ...prev,
                                  { id: `${Date.now()}_${c.name}`, label: `Focus: ${c.name}` },
                                ])
                              }
                              className="flex w-full items-center gap-2 rounded-md px-2 py-1 text-left text-[13px] text-[#333333] hover:bg-[#FAFAFA]"
                            >
                              <Hash className="h-3.5 w-3.5 shrink-0 text-[#888888]" />
                              <span className="truncate">{c.name}</span>
                            </button>
                          ))}
                        </div>
                      </div>
                    )}

                    {groupedColumns.dimensions.length > 0 && (
                      <div>
                        <div className="mb-1.5 text-[13px] font-medium text-[#666666]">
                          Dimensions ({groupedColumns.dimensions.length})
                        </div>
                        <div className="space-y-1">
                          {groupedColumns.dimensions.map((c) => (
                            <button
                              key={c.name}
                              onClick={() =>
                                setConstraints((prev) => [
                                  ...prev,
                                  { id: `${Date.now()}_${c.name}`, label: `Group by: ${c.name}` },
                                ])
                              }
                              className="flex w-full items-center gap-2 rounded-md px-2 py-1 text-left text-[13px] text-[#333333] hover:bg-[#FAFAFA]"
                            >
                              <Tag className="h-3.5 w-3.5 shrink-0 text-[#888888]" />
                              <span className="truncate">{c.name}</span>
                            </button>
                          ))}
                        </div>
                      </div>
                    )}

                    {groupedColumns.timeCols.length > 0 && (
                      <div>
                        <div className="mb-1.5 text-[13px] font-medium text-[#666666]">
                          Time ({groupedColumns.timeCols.length})
                        </div>
                        <div className="space-y-1">
                          {groupedColumns.timeCols.map((c) => (
                            <button
                              key={c.name}
                              onClick={() =>
                                setConstraints((prev) => [
                                  ...prev,
                                  { id: `${Date.now()}_${c.name}`, label: `Time: ${c.name}` },
                                ])
                              }
                              className="flex w-full items-center gap-2 rounded-md px-2 py-1 text-left text-[13px] text-[#333333] hover:bg-[#FAFAFA]"
                            >
                              <Calendar className="h-3.5 w-3.5 shrink-0 text-[#888888]" />
                              <span className="truncate">{c.name}</span>
                            </button>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>
            ) : (
              /* History tab: Investigation Timeline */
              <div className="flex-1 overflow-y-auto p-4 space-y-4">
                {timeline.length === 0 ? (
                  <p className="text-[13px] text-[#777777]">No investigation steps yet.</p>
                ) : (
                  timeline.map((ev) => (
                    <div key={ev.event_id} className="border-l-2 border-[#EAEAEA] pl-3">
                      <div className="text-[13px] font-medium text-[#111111]">{ev.title}</div>
                      {ev.summary && (
                        <p className="mt-0.5 text-[13px] text-[#666666]">{ev.summary}</p>
                      )}
                    </div>
                  ))
                )}
              </div>
            )}
          </>
        )}
      </aside>

      {/* MAIN COLUMN: Header + Scrollable Content + Non-overlapping Bottom Chat Bar */}
      <div className="flex min-w-0 flex-1 flex-col bg-white">
        {/* Header */}
        <header className="flex h-16 shrink-0 items-center justify-between border-b border-[#EAEAEA] bg-white px-8">
          <div className="flex min-w-0 items-center gap-3">
            {activeFilename ? (
              <>
                <span className="truncate text-[15px] font-semibold text-[#111111]">
                  {activeFilename}
                </span>
                <span className="text-[13px] text-[#666666]">
                  {activeRowCount.toLocaleString()} rows &middot; {activeColumns.length} columns
                </span>
              </>
            ) : (
              <span className="text-[15px] text-[#666666]">No file selected</span>
            )}
          </div>

          <div className="flex items-center gap-4">
            {statusMessage && (
              <span className="text-[13px] text-[#555555]">{statusMessage}</span>
            )}
            {profile && !pendingCheck && (
              <button
                disabled={busy}
                onClick={() => setShowReviewColumns((v) => !v)}
                className="rounded-lg border border-[#EAEAEA] bg-white px-3.5 py-2 text-[13px] font-medium text-[#111111] transition hover:bg-[#FAFAFA] disabled:opacity-50"
              >
                {showReviewColumns ? "Back to analysis" : "Review columns"}
              </button>
            )}
            <button
              disabled={busy}
              onClick={() => fileInputRef.current?.click()}
              className="inline-flex items-center gap-2 rounded-lg border border-[#EAEAEA] bg-white px-3.5 py-2 text-[13px] font-medium text-[#111111] transition hover:bg-[#FAFAFA] disabled:opacity-50"
            >
              <Upload className="h-4 w-4" />
              Upload
            </button>
          </div>
        </header>

        {/* Main Scrollable Content (48px padding, max-w 1100px) */}
        <main className="flex-1 overflow-y-auto p-12">
          <div className="mx-auto max-w-[1100px] space-y-8">
            {errorBanner && (
              <div className="rounded-xl border border-red-200 bg-red-50 p-5 text-[15px] text-red-900">
                <div className="mb-1 text-[13px] font-semibold uppercase tracking-wide text-red-700">
                  Issue
                </div>
                <p className="font-medium">{errorBanner.reason}</p>
                {errorBanner.suggestion && (
                  <button
                    onClick={() => handleAsk(errorBanner.suggestion)}
                    className="mt-2 text-[13px] font-medium text-red-800 underline"
                  >
                    Try instead: {errorBanner.suggestion}
                  </button>
                )}
              </div>
            )}

            {/* Empty State */}
            {!pendingCheck && cards.length === 0 && !knowledge && !busy && (
              <div
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault();
                  const f = e.dataTransfer.files?.[0];
                  if (f) handleFileUpload(f);
                }}
                className="flex flex-col items-center justify-center rounded-xl border border-dashed border-[#EAEAEA] bg-white p-16 text-center"
              >
                <FileSpreadsheet className="mb-4 h-10 w-10 text-[#666666]" />
                <h2 className="text-[20px] font-semibold text-[#111111]">
                  Upload a CSV or Excel file
                </h2>
                <p className="mt-2 max-w-md text-[15px] text-[#555555]">
                  SLATE profiles your dataset, verifies data quality, discovers notable findings
                  with DuckDB, and answers follow-up questions.
                </p>
                <button
                  onClick={() => fileInputRef.current?.click()}
                  className="mt-6 rounded-lg bg-[#111111] px-5 py-2.5 text-[15px] font-medium text-white transition hover:bg-[#333333]"
                >
                  Choose File
                </button>
              </div>
            )}

            {/* Loading State */}
            {busy && cards.length === 0 && !pendingCheck && (
              <div className="rounded-xl border border-[#EAEAEA] bg-white p-8 text-[15px] text-[#555555]">
                {statusMessage || "Analyzing dataset..."}
              </div>
            )}

            {/* Blocking Sheet Picker (only when multiple Excel sheets) */}
            {pendingCheck && (
              <DataCheckPanel
                filename={pendingCheck.filename}
                rowCount={pendingCheck.row_count}
                columns={pendingCheck.columns}
                changes={pendingCheck.changes}
                profile={pendingCheck.profile}
                availableSheets={pendingCheck.available_sheets}
                sheetName={pendingCheck.sheet_name}
                busy={busy}
                onConfirm={handleConfirmAndDiscover}
              />
            )}

            {/* Optional Review Columns View */}
            {!pendingCheck && showReviewColumns && profile && (
              <DataCheckPanel
                filename={activeFilename}
                rowCount={activeRowCount}
                columns={activeColumns}
                changes={ingestionChanges}
                profile={profile}
                knowledge={knowledge}
                availableSheets={availableSheets}
                sheetName={activeSheetName}
                busy={busy}
                reviewMode={true}
                onCancel={() => setShowReviewColumns(false)}
                onConfirm={handleConfirmAndDiscover}
              />
            )}

            {/* 1. Title + Primary Outcome Selector */}
            {!pendingCheck && !showReviewColumns && (knowledge || cards.length > 0) && (
              <div className="space-y-3">
                <div className="space-y-1">
                  <div className="text-[13px] text-[#666666]">
                    {knowledge?.subject_area || "Dataset Investigation"}
                  </div>
                  <h1 className="text-[28px] font-semibold tracking-tight text-[#111111]">
                    {activeFilename || "Analysis Workspace"}
                  </h1>
                  {knowledge?.row_grain && (
                    <p className="text-[15px] text-[#555555]">{knowledge.row_grain}</p>
                  )}
                </div>

                {knowledge?.primary_outcome && (
                  <div className="flex flex-wrap items-center gap-3 rounded-lg border border-[#EAEAEA] bg-[#FAFAFA] px-4 py-2.5 text-[13px]">
                    <span className="font-medium text-[#111111]">Analyzing:</span>
                    <select
                      disabled={busy}
                      value={knowledge.primary_outcome}
                      onChange={(e) => handleChangePrimaryOutcome(e.target.value)}
                      className="rounded-md border border-[#EAEAEA] bg-white px-2.5 py-1 text-[13px] font-medium text-[#111111]"
                    >
                      {groupedColumns.metrics.map((m) => (
                        <option key={m.name} value={m.name}>
                          {m.name}
                        </option>
                      ))}
                    </select>
                    {knowledge.primary_outcome_reason && (
                      <span className="text-[#666666]">{knowledge.primary_outcome_reason}</span>
                    )}
                  </div>
                )}
              </div>
            )}

            {/* 2. Key Highlights (up to 4 verified numbers + 2 short points) */}
            {!pendingCheck && !showReviewColumns && highlights && (cards.length > 0 || knowledge) && (
              <section className="rounded-xl border border-[#EAEAEA] bg-white p-8">
                <h2 className="mb-5 text-[15px] font-semibold text-[#111111]">Key Highlights</h2>
                <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
                  {highlights.stats.map((st) => (
                    <div
                      key={st.label}
                      className="rounded-lg border border-[#EAEAEA] bg-white p-4"
                    >
                      <div className="text-[13px] text-[#666666]">{st.label}</div>
                      <div className="mt-1 text-[24px] font-semibold tracking-tight text-[#111111]">
                        {st.value}
                      </div>
                      {st.sub && (
                        <div className="mt-1 text-[13px] text-[#666666]">{st.sub}</div>
                      )}
                    </div>
                  ))}
                </div>
                {highlights.points.length > 0 && (
                  <ul className="mt-5 list-inside list-disc space-y-1.5 border-t border-[#EAEAEA] pt-4 text-[15px] text-[#333333]">
                    {highlights.points.map((pt, i) => (
                      <li key={i}>{pt}</li>
                    ))}
                  </ul>
                )}
              </section>
            )}

            {/* 3. Analysis Cards (strictly 1 column, 32px gap) */}
            {!pendingCheck && !showReviewColumns && cards.length > 0 && (
              <section className="grid grid-cols-1 gap-8">
                {cards.map((card) => (
                  <AnalysisCard
                    key={card.card_id}
                    card={card}
                    onFollowUp={(q) => handleAsk(q)}
                  />
                ))}
              </section>
            )}
          </div>
        </main>

        {/* BOTTOM CHAT BAR: Compact, never covers content */}
        <footer className="shrink-0 border-t border-[#EAEAEA] bg-white px-12 py-3">
          <div className="mx-auto max-w-[1100px] space-y-2">
            {/* Filter chips + Add constraint */}
            {datasetVersionId && !pendingCheck && (
              <div className="flex flex-wrap items-center gap-2">
                {constraints.map((chip) => (
                  <span
                    key={chip.id}
                    className="inline-flex items-center gap-1.5 rounded-md border border-[#EAEAEA] bg-[#FAFAFA] px-2.5 py-1 text-[13px] text-[#111111]"
                  >
                    {chip.label}
                    <button
                      onClick={() =>
                        setConstraints((prev) => prev.filter((c) => c.id !== chip.id))
                      }
                      className="text-[#666666] hover:text-[#111111]"
                      aria-label={`Remove ${chip.label}`}
                    >
                      <X className="h-3.5 w-3.5" />
                    </button>
                  </span>
                ))}

                {!addingConstraint ? (
                  <button
                    type="button"
                    onClick={() => {
                      setCCol(activeColumns[0]?.name || "");
                      setAddingConstraint(true);
                    }}
                    className="inline-flex items-center gap-1 rounded-md border border-[#EAEAEA] bg-white px-2.5 py-1 text-[13px] font-medium text-[#555555] hover:text-[#111111]"
                  >
                    <Plus className="h-3.5 w-3.5" /> Add constraint
                  </button>
                ) : (
                  <div className="flex flex-wrap items-center gap-2 rounded-lg border border-[#EAEAEA] bg-[#FAFAFA] p-1.5 text-[13px]">
                    <select
                      value={cCol || activeColumns[0]?.name || ""}
                      onChange={(e) => setCCol(e.target.value)}
                      className="rounded border border-[#EAEAEA] bg-white px-2 py-1 text-[13px]"
                    >
                      {activeColumns.map((c) => (
                        <option key={c.name} value={c.name}>
                          {c.name}
                        </option>
                      ))}
                    </select>
                    <select
                      value={cOp}
                      onChange={(e) => setCOp(e.target.value)}
                      className="rounded border border-[#EAEAEA] bg-white px-2 py-1 text-[13px]"
                    >
                      <option value="=">=</option>
                      <option value="!=">!=</option>
                      <option value=">">&gt;</option>
                      <option value="<">&lt;</option>
                      <option value=">=">&gt;=</option>
                      <option value="<=">&lt;=</option>
                      <option value="contains">contains</option>
                    </select>
                    <input
                      value={cVal}
                      onChange={(e) => setCVal(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") {
                          e.preventDefault();
                          addConstraint();
                        }
                      }}
                      placeholder="Value..."
                      className="w-28 rounded border border-[#EAEAEA] bg-white px-2 py-1 text-[13px] outline-none"
                    />
                    <button
                      type="button"
                      onClick={addConstraint}
                      className="rounded bg-[#111111] px-2.5 py-1 text-[13px] font-medium text-white"
                    >
                      Apply
                    </button>
                    <button
                      type="button"
                      onClick={() => setAddingConstraint(false)}
                      className="px-1.5 text-[13px] text-[#666666]"
                    >
                      Cancel
                    </button>
                  </div>
                )}
              </div>
            )}

            {/* 3 suggested questions based on this data */}
            {datasetVersionId && !pendingCheck && suggestedQuestions.length > 0 && (
              <div className="flex flex-wrap gap-2">
                {suggestedQuestions.map((sq) => (
                  <button
                    key={sq}
                    disabled={busy}
                    onClick={() => handleAsk(sq)}
                    className="rounded-lg border border-[#EAEAEA] bg-white px-3 py-1 text-[13px] text-[#444444] transition hover:border-[#CCCCCC] hover:text-[#111111] disabled:opacity-50"
                  >
                    {sq}
                  </button>
                ))}
              </div>
            )}

            {/* Input row */}
            <form
              onSubmit={(e) => {
                e.preventDefault();
                handleAsk();
              }}
              className="flex items-center gap-3"
            >
              <input
                type="text"
                value={question}
                disabled={!datasetVersionId || busy || Boolean(pendingCheck)}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder={
                  pendingCheck
                    ? "Confirm your data check above to start asking questions..."
                    : datasetVersionId
                    ? "Ask a follow-up question about this data..."
                    : "Upload a dataset to begin..."
                }
                className="flex-1 rounded-lg border border-[#EAEAEA] bg-white px-3.5 py-2 text-[15px] text-[#111111] outline-none transition focus:border-[#111111] disabled:bg-[#FAFAFA] disabled:text-[#888888]"
              />
              <button
                type="submit"
                disabled={!datasetVersionId || !question.trim() || busy || Boolean(pendingCheck)}
                className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-[#111111] text-white transition hover:bg-[#333333] disabled:opacity-40"
                aria-label="Ask"
                title="Ask"
              >
                <ArrowUp className="h-4 w-4" />
              </button>
            </form>
          </div>
        </footer>
      </div>
    </div>
  );
}
