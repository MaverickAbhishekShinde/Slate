"use client";

import { useState } from "react";
import type {
  ColumnMeta,
  DatasetKnowledge,
  DatasetProfile,
  IngestionChange,
  KnowledgeColumn,
  LogicalType,
} from "@/lib/types";

const TYPE_OPTIONS: LogicalType[] = ["string", "integer", "float", "decimal", "date", "boolean"];
const ROLE_OPTIONS = ["outcome", "factor", "date", "id", "ignore"] as const;
const AGG_OPTIONS = ["sum", "average", "none"] as const;
const DIR_OPTIONS = ["higher_is_better", "lower_is_better", "neutral"] as const;

export default function DataCheckPanel({
  filename,
  rowCount,
  columns,
  changes,
  profile,
  knowledge,
  availableSheets,
  sheetName,
  busy,
  reviewMode = false,
  onCancel,
  onConfirm,
}: {
  filename: string;
  rowCount: number;
  columns: ColumnMeta[];
  changes: IngestionChange[];
  profile: DatasetProfile;
  knowledge?: DatasetKnowledge | null;
  availableSheets: string[];
  sheetName: string | null;
  busy: boolean;
  reviewMode?: boolean;
  onCancel?: () => void;
  onConfirm: (
    sheet: string | null,
    overrides: Record<string, string>,
    knowledgeCols?: KnowledgeColumn[]
  ) => void;
}) {
  const [selectedSheet, setSelectedSheet] = useState<string | null>(sheetName);
  const [overrides, setOverrides] = useState<Record<string, string>>({});
  const [kCols, setKCols] = useState<Record<string, KnowledgeColumn>>(() => {
    const m: Record<string, KnowledgeColumn> = {};
    for (const kc of knowledge?.columns || []) {
      m[kc.name] = { ...kc };
    }
    return m;
  });

  function updateKCol(name: string, patch: Partial<KnowledgeColumn>) {
    setKCols((prev) => {
      const base = prev[name] || {
        name,
        meaning: name,
        role: "attribute",
        analysis_role: "factor",
        aggregation: "none",
        direction: null,
        unit: null,
        summable: false,
        confidence: 0.8,
      };
      const next = { ...base, ...patch };
      if (next.analysis_role !== "outcome") {
        next.direction = null;
      } else if (!next.direction) {
        next.direction = "neutral";
      }
      if (next.analysis_role === "date" || next.analysis_role === "id" || next.analysis_role === "ignore") {
        next.aggregation = "none";
      }
      next.summable = next.aggregation === "sum";
      return { ...prev, [name]: next };
    });
  }

  return (
    <section className="rounded-xl border border-[#EAEAEA] bg-white p-8">
      <div className="mb-6 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-[22px] font-semibold text-[#111111]">
            {reviewMode ? `Review Columns: ${filename}` : `Choose Sheet: ${filename}`}
          </h2>
          <p className="mt-1 text-[15px] text-[#555555]">
            {rowCount.toLocaleString()} rows &middot; {columns.length} columns &middot;{" "}
            {profile.duplicate_rows} duplicate row(s)
          </p>
        </div>
        <div className="flex items-center gap-3">
          {reviewMode && onCancel && (
            <button
              disabled={busy}
              onClick={onCancel}
              className="rounded-lg border border-[#EAEAEA] bg-white px-4 py-2.5 text-[15px] font-medium text-[#111111] transition hover:bg-[#FAFAFA] disabled:opacity-50"
            >
              Back to Analysis
            </button>
          )}
          <button
            disabled={busy}
            onClick={() =>
              onConfirm(
                selectedSheet,
                overrides,
                reviewMode ? Object.values(kCols) : undefined
              )
            }
            className="rounded-lg bg-[#111111] px-5 py-2.5 text-[15px] font-medium text-white transition hover:bg-[#333333] disabled:opacity-50"
          >
            {busy
              ? "Running analysis..."
              : reviewMode
              ? "Apply & Rerun Analysis"
              : "Run Analysis on Selected Sheet"}
          </button>
        </div>
      </div>

      {availableSheets.length > 1 && (
        <div className="mb-6 flex items-center gap-3 rounded-lg border border-[#EAEAEA] bg-[#FAFAFA] p-3.5 text-[15px]">
          <span className="font-medium text-[#111111]">Excel sheet:</span>
          <select
            value={selectedSheet || availableSheets[0]}
            onChange={(e) => setSelectedSheet(e.target.value)}
            className="rounded-md border border-[#EAEAEA] bg-white px-3 py-1.5 text-[15px] text-[#111111]"
          >
            {availableSheets.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </div>
      )}

      {changes.length > 0 && (
        <div className="mb-6 rounded-lg border border-[#EAEAEA] bg-[#FAFAFA] p-4 text-[13px] text-[#333333]">
          <div className="mb-1.5 font-medium text-[#111111]">Changes made while reading your file</div>
          <ul className="list-inside list-disc space-y-1">
            {changes.map((ch, idx) => (
              <li key={idx}>{ch.message}</li>
            ))}
          </ul>
        </div>
      )}

      <div className="mb-6 overflow-x-auto rounded-lg border border-[#EAEAEA]">
        <table className="min-w-full divide-y divide-[#EAEAEA] text-left text-[13px]">
          <thead className="bg-[#FAFAFA] text-[#555555]">
            <tr>
              <th className="px-4 py-2.5 font-medium">Column</th>
              <th className="px-4 py-2.5 font-medium">Detected type</th>
              {reviewMode && (
                <>
                  <th className="px-4 py-2.5 font-medium">Role</th>
                  <th className="px-4 py-2.5 font-medium">Aggregation</th>
                  <th className="px-4 py-2.5 font-medium">Outcome direction</th>
                </>
              )}
              <th className="px-4 py-2.5 font-medium">Missing</th>
              <th className="px-4 py-2.5 font-medium">Unique</th>
              <th className="px-4 py-2.5 font-medium">Sample values</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#EAEAEA] bg-white">
            {profile.columns.map((c) => {
              const kc = kCols[c.name];
              const aRole = kc?.analysis_role || "factor";
              const agg = kc?.aggregation || "none";
              const dir = kc?.direction || "neutral";
              return (
                <tr key={c.name}>
                  <td className="px-4 py-2.5 font-medium text-[#111111]">
                    {c.name}
                    {c.is_pii && (
                      <span className="ml-2 rounded border border-[#EAEAEA] bg-[#FAFAFA] px-1.5 py-0.5 text-[13px] text-[#555555]">
                        PII masked
                      </span>
                    )}
                  </td>
                  <td className="px-4 py-2.5">
                    <select
                      value={overrides[c.name] || c.logical_type}
                      onChange={(e) => {
                        const val = e.target.value;
                        setOverrides((prev) => {
                          const next = { ...prev };
                          if (val === c.logical_type) delete next[c.name];
                          else next[c.name] = val;
                          return next;
                        });
                      }}
                      className="rounded-md border border-[#EAEAEA] bg-white px-2.5 py-1 text-[13px] text-[#111111]"
                    >
                      {TYPE_OPTIONS.map((t) => (
                        <option key={t} value={t}>
                          {t}
                        </option>
                      ))}
                    </select>
                  </td>
                  {reviewMode && (
                    <>
                      <td className="px-4 py-2.5">
                        <select
                          value={aRole}
                          onChange={(e) =>
                            updateKCol(c.name, {
                              analysis_role: e.target.value as KnowledgeColumn["analysis_role"],
                            })
                          }
                          className="rounded-md border border-[#EAEAEA] bg-white px-2 py-1 text-[13px] text-[#111111]"
                        >
                          {ROLE_OPTIONS.map((r) => (
                            <option key={r} value={r}>
                              {r}
                            </option>
                          ))}
                        </select>
                      </td>
                      <td className="px-4 py-2.5">
                        <select
                          value={agg}
                          onChange={(e) =>
                            updateKCol(c.name, {
                              aggregation: e.target.value as KnowledgeColumn["aggregation"],
                            })
                          }
                          className="rounded-md border border-[#EAEAEA] bg-white px-2 py-1 text-[13px] text-[#111111]"
                        >
                          {AGG_OPTIONS.map((a) => (
                            <option key={a} value={a}>
                              {a}
                            </option>
                          ))}
                        </select>
                      </td>
                      <td className="px-4 py-2.5">
                        {aRole === "outcome" ? (
                          <select
                            value={dir}
                            onChange={(e) =>
                              updateKCol(c.name, {
                                direction: e.target.value as KnowledgeColumn["direction"],
                              })
                            }
                            className="rounded-md border border-[#EAEAEA] bg-white px-2 py-1 text-[13px] text-[#111111]"
                          >
                            {DIR_OPTIONS.map((d) => (
                              <option key={d} value={d}>
                                {d.replaceAll("_", " ")}
                              </option>
                            ))}
                          </select>
                        ) : (
                          <span className="text-[#888888]">—</span>
                        )}
                      </td>
                    </>
                  )}
                  <td className="px-4 py-2.5 text-[#555555]">{(c.null_rate * 100).toFixed(1)}%</td>
                  <td className="px-4 py-2.5 text-[#555555]">{c.distinct_count.toLocaleString()}</td>
                  <td className="max-w-xs truncate px-4 py-2.5 text-[#666666]">
                    {c.sample_values.slice(0, 3).map(String).join(", ")}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {profile.preview_rows.length > 0 && (
        <div>
          <h3 className="mb-2.5 text-[13px] font-medium text-[#555555]">
            Data preview (first {Math.min(5, profile.preview_rows.length)} rows)
          </h3>
          <div className="overflow-x-auto rounded-lg border border-[#EAEAEA]">
            <table className="min-w-full divide-y divide-[#EAEAEA] text-left text-[13px]">
              <thead className="bg-[#FAFAFA] text-[#555555]">
                <tr>
                  {columns.map((c) => (
                    <th key={c.name} className="whitespace-nowrap px-4 py-2 font-medium">
                      {c.name}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-[#EAEAEA] bg-white">
                {profile.preview_rows.slice(0, 5).map((row, i) => (
                  <tr key={i}>
                    {columns.map((c) => (
                      <td key={c.name} className="whitespace-nowrap px-4 py-2 text-[#333333]">
                        {row[c.name] === null || row[c.name] === undefined ? "—" : String(row[c.name])}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </section>
  );
}
