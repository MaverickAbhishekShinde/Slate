"use client";

import { useEffect, useMemo, useRef } from "react";

function toMonochromeSpec(spec: Record<string, unknown>): Record<string, unknown> {
  const cloned = JSON.parse(JSON.stringify(spec)) as Record<string, unknown>;
  delete cloned.title; // Card already renders title cleanly
  cloned.background = "#ffffff";
  cloned.height = 240;
  cloned.autosize = { type: "fit", contains: "padding" };

  if (typeof cloned.mark === "object" && cloned.mark !== null) {
    const m = cloned.mark as Record<string, unknown>;
    m.color = "#111111";
  } else if (typeof cloned.mark === "string") {
    cloned.mark = { type: cloned.mark, color: "#111111", tooltip: true };
  }

  // Enforce grayscale encoding if color condition exists
  const enc = cloned.encoding as Record<string, unknown> | undefined;
  if (enc && typeof enc.color === "object" && enc.color !== null) {
    const c = enc.color as Record<string, unknown>;
    if (c.condition && typeof c.condition === "object") {
      (c.condition as Record<string, unknown>).value = "#111111";
      c.value = "#9CA3AF";
    }
  }

  cloned.config = {
    background: "#ffffff",
    view: { stroke: "transparent" },
    axis: {
      domainColor: "#EAEAEA",
      gridColor: "#F3F4F6",
      tickColor: "#EAEAEA",
      labelColor: "#52525B",
      titleColor: "#111111",
      labelFontSize: 12,
      labelLimit: 0,
      labelOverlap: false,
      titleFontSize: 13,
      titleFontWeight: 500,
    },
    range: {
      category: ["#111111", "#52525B", "#71717A", "#A1A1AA", "#D4D4D8"],
    },
  };
  return cloned;
}

export default function VegaChart({ spec }: { spec: Record<string, unknown> }) {
  const containerRef = useRef<HTMLDivElement>(null);
  const monoSpec = useMemo(() => toMonochromeSpec(spec), [spec]);

  useEffect(() => {
    const el = containerRef.current;
    if (!el || !monoSpec) return;
    let cancelled = false;
    let finalize: (() => void) | undefined;

    import("vega-embed")
      .then(({ default: embed }) =>
        embed(el, monoSpec as never, {
          actions: false,
          renderer: "svg",
        })
      )
      .then((res) => {
        if (cancelled) {
          res.finalize();
        } else {
          finalize = () => res.finalize();
        }
      })
      .catch(() => {
        // Safely isolated from table view
      });

    return () => {
      cancelled = true;
      if (finalize) finalize();
    };
  }, [monoSpec]);

  return <div ref={containerRef} className="w-full overflow-x-auto" />;
}
