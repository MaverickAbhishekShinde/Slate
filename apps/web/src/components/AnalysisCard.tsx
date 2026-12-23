"use client";

import { useState } from "react";
import { AlertCircle, ChevronDown, ChevronUp } from "lucide-react";
import type { AnalysisCardData } from "@/lib/types";
import VegaChart from "./VegaChart";

function formatCell(val: unknown): string {
  if (val === null || val === undefined) return "—";
  if (typeof val === "number") {
    return Number.isInteger(val) ? val.toLocaleString() : val.toFixed(3).replace(/\.?0+$/, "");
  }
  return String(val);
}

export default function AnalysisCard({
  card,
  onFollowUp,
}: {
  card: AnalysisCardData;
  onFollowUp: (q: string) => void;
}) {
  const [showWorking, setShowWorking] = useState(false);
  const [view, setView] = useState<"chart" | "table">(card.chart_spec ? "chart" : "table");

  return (
    <article className="rounded-xl border border-[#EAEAEA] bg-white p-8">
      <div className="mb-4 flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0 flex-1">
          <div className="mb-1.5 flex flex-wrap items-center gap-2 text-[13px] text-[#666666]">
            <span className="font-medium text-[#111111]">
              {card.kind === "discovery" ? "Discovery" : "Answer"}
            </span>
            <span>&middot;</span>
            <span>Confidence: {card.confidence}</span>
          </div>
          <h3 className="text-[18px] font-semibold leading-snug text-[#111111]">{card.title}</h3>
          {card.question && (
            <p className="mt-1 text-[13px] text-[#666666]">&ldquo;{card.question}&rdquo;</p>
          )}
        </div>

        <div className="flex items-center rounded-lg border border-[#EAEAEA] bg-white p-0.5 text-[13px]">
          {card.chart_spec && (
            <button
              onClick={() => setView("chart")}
              className={`rounded-md px-3 py-1 font-medium transition ${
                view === "chart" ? "bg-[#111111] text-white" : "text-[#555555] hover:text-[#111111]"
              }`}
            >
              Chart
            </button>
          )}
          <button
            onClick={() => setView("table")}
            className={`rounded-md px-3 py-1 font-medium transition ${
              view === "table" ? "bg-[#111111] text-white" : "text-[#555555] hover:text-[#111111]"
            }`}
          >
            Table ({card.table.row_count})
          </button>
        </div>
      </div>

      {view === "chart" && card.chart_spec ? (
        <div className="mb-5 rounded-lg border border-[#EAEAEA] bg-white p-4">
          <VegaChart spec={card.chart_spec} />
        </div>
      ) : (
        <div className="mb-5 max-h-64 overflow-auto rounded-lg border border-[#EAEAEA]">
          <table className="min-w-full divide-y divide-[#EAEAEA] text-left text-[13px]">
            <thead className="sticky top-0 bg-[#FAFAFA] text-[#555555]">
              <tr>
                {card.table.columns.map((c) => (
                  <th key={c.name} className="whitespace-nowrap px-3.5 py-2.5 font-medium">
                    {c.name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-[#EAEAEA] bg-white">
              {card.table.rows.slice(0, 50).map((row, i) => (
                <tr key={i}>
                  {card.table.columns.map((c) => (
                    <td key={c.name} className="whitespace-nowrap px-3.5 py-2 text-[#111111]">
                      {formatCell(row[c.name])}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {card.key_finding && (
        <p className="mb-2 text-[15px] font-medium text-[#111111]">{card.key_finding}</p>
      )}

      <p className="mb-4 text-[15px] leading-relaxed text-[#444444]">{card.narrative}</p>

      {card.reliability_flags.length > 0 && (
        <div className="mb-4 flex flex-wrap gap-2">
          {card.reliability_flags.map((flag) => (
            <span
              key={flag}
              className="inline-flex items-center gap-1 rounded-md border border-[#EAEAEA] bg-[#FAFAFA] px-2.5 py-1 text-[13px] text-[#555555]"
            >
              <AlertCircle className="h-3.5 w-3.5" />
              {flag.replaceAll("_", " ")}
            </span>
          ))}
        </div>
      )}

      <div className="border-t border-[#EAEAEA] pt-3">
        <button
          onClick={() => setShowWorking((v) => !v)}
          className="flex w-full items-center justify-between text-[13px] font-medium text-[#555555] hover:text-[#111111]"
        >
          <span>How was this calculated?</span>
          {showWorking ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
        </button>

        {showWorking && card.working && (
          <div className="mt-3 space-y-2 rounded-lg border border-[#EAEAEA] bg-[#FAFAFA] p-4 text-[13px] text-[#444444]">
            <div>
              <span className="font-medium text-[#111111]">Steps:</span>
              <ol className="mt-1 list-inside list-decimal space-y-0.5">
                {card.working.steps.map((s, idx) => (
                  <li key={idx}>{s}</li>
                ))}
              </ol>
            </div>
            {card.working.filters.length > 0 && (
              <div>
                <span className="font-medium text-[#111111]">Filters:</span>{" "}
                <code className="rounded border border-[#EAEAEA] bg-white px-1.5 py-0.5 text-[13px]">
                  {card.working.filters.join("; ")}
                </code>
              </div>
            )}
            <div className="flex flex-wrap gap-x-5 gap-y-1 text-[#666666]">
              <span>Rows scanned: {card.working.rows_scanned.toLocaleString()}</span>
              <span>Rows returned: {card.working.rows_returned.toLocaleString()}</span>
              <span>Engine: {card.working.engine}</span>
              <span>Time: {card.working.duration_ms} ms</span>
            </div>
            {card.working.warnings.length > 0 && (
              <div>
                <span className="font-medium text-[#111111]">Warnings:</span>{" "}
                {card.working.warnings.join(" | ")}
              </div>
            )}
            <div className="break-all text-[13px] text-[#777777]">
              Verified result ID(s): {card.result_ids.join(", ")}
            </div>
          </div>
        )}
      </div>
    </article>
  );
}
