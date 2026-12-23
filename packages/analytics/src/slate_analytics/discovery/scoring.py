from __future__ import annotations

import math
from typing import Any

from slate_analytics.models.result import VerifiedResult

# Minimum thresholds so weak noise never becomes a headline finding
MIN_CORRELATION_ABS = 0.35
MIN_SIZE_ADJUSTED_SHARE_DIFF = 0.08  # 8 percentage points above/below row-count share
MIN_AVG_DISPARITY_RATIO = 1.25  # 25% difference between highest and lowest group average
MIN_PERIOD_CHANGE_ABS = 0.20  # 20% change across periods
MIN_ANOMALY_Z = 3.0
MIN_DISTRIBUTION_CV = 0.90  # plain uniform/normal distributions have CV < 0.7


def score_verified_result(
    result: VerifiedResult,
    probe_kind: str,
    metric_importance: float = 1.0,
) -> dict[str, Any]:
    """Deterministic interestingness scorer with strict minimum thresholds (spec §20.5)."""
    rows = result.preview_rows
    effect = 0.0
    detail = ""

    if not rows:
        return {"score": 0.0, "effect_size": 0.0, "reliability_factor": 0.0, "detail": "No rows returned."}

    if probe_kind == "correlation":
        best_abs = 0.0
        for row in rows:
            coef = row.get("coefficient")
            n_val = row.get("n") or 0
            if isinstance(coef, (int, float)) and not math.isnan(coef) and n_val >= 20:
                if abs(coef) > best_abs:
                    best_abs = abs(coef)
                    detail = f"Pearson r = {coef:.3f} between {row.get('a')} and {row.get('b')} (n={n_val})"
        if best_abs < MIN_CORRELATION_ABS:
            return {
                "score": 0.0,
                "effect_size": round(best_abs, 4),
                "reliability_factor": 0.0,
                "detail": "No correlation met the minimum strength threshold (|r| >= 0.35).",
            }
        effect = best_abs

    elif probe_kind == "share_concentration":
        # Account for group size: compare metric share against row_count share, AND check average disparity
        total_rows = sum(float(r.get("row_count", 0) or 0) for r in rows)
        avg_key = next((k for k in rows[0].keys() if k.startswith("avg_")), None)
        shares = [float(r["share"]) for r in rows if r.get("share") is not None]
        avgs = [float(r[avg_key]) for r in rows if avg_key and r.get(avg_key) is not None]

        max_excess_share = 0.0
        best_group_desc = ""
        dim_key = next((k for k in rows[0].keys() if k not in ("row_count", "share") and not k.startswith(("total_", "avg_"))), None)

        if shares and total_rows > 0:
            norm_shares = [s / 100.0 if max(shares) > 1.5 else s for s in shares]
            for r, m_share in zip(rows, norm_shares):
                r_share = float(r.get("row_count", 0) or 0) / total_rows
                diff = abs(m_share - r_share)
                if diff > max_excess_share:
                    max_excess_share = diff
                    g_name = r.get(dim_key, "group") if dim_key else "group"
                    avg_val = r.get(avg_key) if avg_key else None
                    avg_str = f", avg {avg_val:.2f}" if isinstance(avg_val, (int, float)) else ""
                    best_group_desc = (
                        f"'{g_name}' accounts for {m_share * 100:.1f}% of total across "
                        f"{r.get('row_count')} rows ({r_share * 100:.1f}% of rows{avg_str})"
                    )

        avg_ratio = 1.0
        if len(avgs) >= 2:
            pos_avgs = [abs(a) for a in avgs if a != 0]
            if len(pos_avgs) >= 2 and min(pos_avgs) > 0:
                avg_ratio = max(pos_avgs) / min(pos_avgs)

        if max_excess_share < MIN_SIZE_ADJUSTED_SHARE_DIFF and avg_ratio < MIN_AVG_DISPARITY_RATIO:
            return {
                "score": 0.0,
                "effect_size": round(max_excess_share, 4),
                "reliability_factor": 0.0,
                "detail": "Group shares are proportional to group sizes.",
            }

        eff_share = min(1.0, max_excess_share * 3.0) if max_excess_share >= MIN_SIZE_ADJUSTED_SHARE_DIFF else 0.0
        eff_avg = min(1.0, (avg_ratio - 1.0) / 1.5) if avg_ratio >= MIN_AVG_DISPARITY_RATIO else 0.0
        effect = max(eff_share, eff_avg)
        if not best_group_desc and avgs and dim_key:
            top_r = max(rows, key=lambda r: float(r.get(avg_key, 0) or 0))
            bot_r = min(rows, key=lambda r: float(r.get(avg_key, 0) or 0))
            best_group_desc = (
                f"'{top_r.get(dim_key)}' averages {float(top_r[avg_key]):.2f} (n={top_r.get('row_count')}) "
                f"vs '{bot_r.get(dim_key)}' at {float(bot_r[avg_key]):.2f} (n={bot_r.get('row_count')})"
            )
        detail = best_group_desc

    elif probe_kind == "period_change":
        # Inspect chronological time-series rows:
        # 1. Separate record-count effect from average effect (never headline a total driven mainly by count)
        # 2. Check month adjacency and period completeness
        from datetime import date as _date

        avg_key = next((k for k in rows[0].keys() if k.startswith("avg_")), None)
        sum_key = next((k for k in rows[0].keys() if k.startswith("sum_")), None)
        metric_key = avg_key or sum_key
        valid_rows = [r for r in rows if (r.get("records") or 0) >= 3 and metric_key and r.get(metric_key) is not None]
        if len(valid_rows) < 2:
            return {
                "score": 0.0,
                "effect_size": 0.0,
                "reliability_factor": 0.0,
                "detail": "Insufficient time periods for trend analysis.",
            }

        counts = [int(r.get("records") or 0) for r in valid_rows]
        sorted_counts = sorted(counts)
        median_count = sorted_counts[len(sorted_counts) // 2]

        def _parse_ym(p_str: str) -> tuple[int, int] | None:
            try:
                d = _date.fromisoformat(str(p_str)[:10])
                return (d.year, d.month)
            except ValueError:
                return None

        best_score_eff = 0.0
        best_detail = ""
        best_penalty = 1.0

        for i in range(1, len(valid_rows)):
            r_prev, r_curr = valid_rows[i - 1], valid_rows[i]
            n_prev, n_curr = int(r_prev.get("records") or 0), int(r_curr.get("records") or 0)
            avg_prev = float(r_prev[avg_key]) if avg_key and r_prev.get(avg_key) is not None else None
            avg_curr = float(r_curr[avg_key]) if avg_key and r_curr.get(avg_key) is not None else None
            sum_prev = float(r_prev[sum_key]) if sum_key and r_prev.get(sum_key) is not None else None
            sum_curr = float(r_curr[sum_key]) if sum_key and r_curr.get(sum_key) is not None else None

            count_chg = (n_curr - n_prev) / n_prev if n_prev > 0 else 0.0
            avg_chg = (avg_curr - avg_prev) / abs(avg_prev) if (avg_prev is not None and avg_curr is not None and abs(avg_prev) > 1e-9) else 0.0
            total_chg = (sum_curr - sum_prev) / abs(sum_prev) if (sum_prev is not None and sum_curr is not None and abs(sum_prev) > 1e-9) else avg_chg

            # Rule 1: Do not headline a total that rose/fell mainly because there were more/fewer records
            if abs(avg_chg) < MIN_PERIOD_CHANGE_ABS:
                continue

            ym_prev = _parse_ym(str(r_prev.get("period", "")))
            ym_curr = _parse_ym(str(r_curr.get("period", "")))
            month_gap = ((ym_curr[0] * 12 + ym_curr[1]) - (ym_prev[0] * 12 + ym_prev[1])) if (ym_prev and ym_curr) else 1
            non_adjacent = month_gap > 1
            incomplete = (n_prev < max(3, int(0.5 * median_count))) or (n_curr < max(3, int(0.5 * median_count)))

            caveats: list[str] = []
            penalty = 1.0
            if non_adjacent:
                caveats.append(f"non-adjacent periods ({month_gap} months apart)")
                penalty *= 0.8
            if incomplete:
                caveats.append(f"incomplete period sample ({n_prev} vs {n_curr} records; median {median_count})")
                penalty *= 0.75

            eff = min(1.0, abs(avg_chg))
            if eff * penalty > best_score_eff * best_penalty:
                best_score_eff = eff
                best_penalty = penalty
                p_prev, p_curr = str(r_prev.get("period", "")), str(r_curr.get("period", ""))
                parts = [
                    f"Average changed {avg_chg * 100:+.1f}% from {p_prev} ({avg_prev:.2f}) to {p_curr} ({avg_curr:.2f})",
                    f"record count changed {count_chg * 100:+.1f}% ({n_prev} to {n_curr} records)",
                ]
                if sum_prev is not None and sum_curr is not None:
                    parts.append(f"total changed {total_chg * 100:+.1f}% ({sum_prev:.2f} to {sum_curr:.2f})")
                caveat_str = f" [Caveat: {'; '.join(caveats)}]" if caveats else ""
                best_detail = "; ".join(parts) + caveat_str + "."

        if best_score_eff < MIN_PERIOD_CHANGE_ABS:
            return {
                "score": 0.0,
                "effect_size": round(best_score_eff, 4),
                "reliability_factor": 0.0,
                "detail": "No notable average-level period change (record-count-only shifts excluded).",
            }
        effect = best_score_eff
        detail = best_detail

    elif probe_kind == "anomaly_scan":
        # Require strong z-score outlier (>= 3.0), use FULL result.row_count (not preview length),
        # and avoid flagging ordinary ends of a bounded rating/discrete scale.
        total_n = result.execution.rows_scanned or len(rows)
        total_outliers = result.row_count
        strong_rows = [
            r for r in rows
            if r.get("is_anomaly") is True
            and isinstance(r.get("anomaly_zscore"), (int, float))
            and abs(float(r["anomaly_zscore"])) >= MIN_ANOMALY_Z
        ]
        if not strong_rows or total_outliers == 0 or total_n < 20:
            return {
                "score": 0.0,
                "effect_size": 0.0,
                "reliability_factor": 0.0,
                "detail": "No extreme outliers detected (|z| >= 3.0).",
            }
        max_z = max(abs(float(r["anomaly_zscore"])) for r in strong_rows)
        if total_outliers == 1 and max_z < 3.5:
            return {
                "score": 0.0,
                "effect_size": round(max_z / 5.0, 4),
                "reliability_factor": 0.0,
                "detail": "Single borderline outlier excluded to avoid reporting ordinary maximums.",
            }
        effect = min(1.0, (max_z - 2.5) / 3.0)
        detail = f"{total_outliers:,} strong outlier(s) out of {total_n:,} rows (|z| up to {max_z:.2f})"

    elif probe_kind == "distribution":
        # Reject plain uniform/normal distributions; only surface strong skew/concentration (CV >= 0.90)
        counts = [float(r.get("count", 0.0)) for r in rows if isinstance(r.get("count"), (int, float))]
        if len(counts) >= 3 and sum(counts) > 0:
            mean_c = sum(counts) / len(counts)
            var_c = sum((c - mean_c) ** 2 for c in counts) / len(counts)
            cv = math.sqrt(var_c) / mean_c if mean_c > 0 else 0.0
            if cv < MIN_DISTRIBUTION_CV:
                return {
                    "score": 0.0,
                    "effect_size": round(cv, 4),
                    "reliability_factor": 0.0,
                    "detail": "Plain distribution without strong skew or concentration.",
                }
            effect = min(1.0, (cv - 0.5) / 1.5)
            detail = f"Strongly uneven distribution (CV = {cv:.2f})"
        else:
            return {"score": 0.0, "effect_size": 0.0, "reliability_factor": 0.0, "detail": "Too few bins."}

    elif probe_kind == "controlled_factor":
        # Measure whether secondary_factor still produces >= 20% within-stratum difference after controlling for primary factor
        avg_key = next((k for k in rows[0].keys() if k.startswith("avg_")), None)
        non_metric_keys = [k for k in rows[0].keys() if k != "row_count" and not k.startswith("avg_")]
        if not avg_key or len(non_metric_keys) < 2:
            return {"score": 0.0, "effect_size": 0.0, "reliability_factor": 0.0, "detail": "Insufficient strata."}
        ctrl_key, sec_key = non_metric_keys[0], non_metric_keys[1]
        by_ctrl: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            if (r.get("row_count") or 0) >= 3 and r.get(avg_key) is not None:
                by_ctrl.setdefault(str(r.get(ctrl_key)), []).append(r)

        max_rel_gap = 0.0
        best_desc = ""
        for c_val, strata in by_ctrl.items():
            if len(strata) < 2:
                continue
            vals = [float(s[avg_key]) for s in strata]
            mn, mx = min(vals), max(vals)
            if abs(mn) > 1e-9:
                rel_gap = (mx - mn) / abs(mn)
                if rel_gap > max_rel_gap:
                    max_rel_gap = rel_gap
                    hi = max(strata, key=lambda s: float(s[avg_key]))
                    lo = min(strata, key=lambda s: float(s[avg_key]))
                    best_desc = (
                        f"Within {ctrl_key}='{c_val}', {sec_key}='{hi.get(sec_key)}' averages "
                        f"{float(hi[avg_key]):.2f} (n={hi.get('row_count')}) vs '{lo.get(sec_key)}' at "
                        f"{float(lo[avg_key]):.2f} (n={lo.get('row_count')})"
                    )
        if max_rel_gap < 0.20:
            return {
                "score": 0.0,
                "effect_size": round(max_rel_gap, 4),
                "reliability_factor": 0.0,
                "detail": "No secondary factor difference remained after controlling for the strongest factor.",
            }
        effect = min(1.0, max_rel_gap / 1.5)
        detail = best_desc

    else:
        return {"score": 0.0, "effect_size": 0.0, "reliability_factor": 0.0, "detail": "Unsupported probe."}

    # Reliability penalties
    rel_factor = best_penalty if probe_kind == "period_change" else 1.0
    if "small_n" in result.reliability.flags:
        rel_factor *= 0.65
    if "high_missing" in result.reliability.flags:
        rel_factor *= 0.65
    if "zero_universe_sum" in result.reliability.flags:
        rel_factor *= 0.2
    if "alignment_incomplete" in result.reliability.flags:
        rel_factor *= 0.8

    score = round(effect * max(0.1, min(1.5, metric_importance)) * rel_factor, 4)
    return {
        "score": score,
        "effect_size": round(effect, 4),
        "reliability_factor": round(rel_factor, 4),
        "detail": detail,
    }
