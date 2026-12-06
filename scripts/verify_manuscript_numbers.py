# SPDX-License-Identifier: Apache-2.0
"""Independently verify every number reported in the LaTeX manuscript.

Directly parses tables, prose claims, and native PGFPlots figures under
``docs/paper/`` and cross-checks them against the immutable artifacts under
``results/released`` and ``data/manifests``, then writes a JSON verification
record to ``docs/attestations``. Also records the SHA-256 of the manuscript
sources so the frozen text can be re-identified.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RELEASED = ROOT / "results" / "released"

MANUSCRIPT_SOURCES = (
    "docs/paper/main.tex",
    "docs/paper/style/healthcard.sty",
    "docs/paper/bib/references.bib",
    "docs/paper/sections/00_abstract.tex",
    "docs/paper/sections/00_abstract_zh.tex",
    "docs/paper/sections/01_introduction.tex",
    "docs/paper/sections/02_design.tex",
    "docs/paper/sections/03_workflow.tex",
    "docs/paper/sections/04_results.tex",
    "docs/paper/sections/05_reproducibility.tex",
    "docs/paper/sections/06_discussion_conclusion.tex",
    "docs/paper/figures/logos.tex",
    "docs/paper/figures/fig_workflow.tex",
    "docs/paper/figures/fig_macro_f1.tex",
    "docs/paper/figures/fig_gaps.tex",
)

SPLITS_ORDER = ("random", "cluster70", "cluster50", "cluster30")
GAP_SPLITS_ORDER = ("cluster70", "cluster50", "cluster30")
METHODS_ORDER = (
    "majority",
    "length-logistic",
    "aac-logistic",
    "kmer3-logistic",
    "nearest-homolog",
    "esm2-35m",
    "esm2-150m",
)

TABLE2_METHOD_MAP = {
    "Majority": "majority",
    "Length logistic": "length-logistic",
    "AAC logistic": "aac-logistic",
    "3-mer logistic": "kmer3-logistic",
    "Nearest homolog": "nearest-homolog",
    "ESM-2 35M": "esm2-35m",
    "ESM-2 150M": "esm2-150m",
}

FIG_MACRO_METHOD_MAP = {
    "Majority": "majority",
    "Length log.": "length-logistic",
    "AAC log.": "aac-logistic",
    "3-mer log.": "kmer3-logistic",
    "Nearest hom.": "nearest-homolog",
    "ESM-2 35M": "esm2-35m",
    "ESM-2 150M": "esm2-150m",
}

FIG_GAPS_Y_METHOD_MAP = {
    1: "majority",
    2: "length-logistic",
    3: "aac-logistic",
    4: "kmer3-logistic",
    5: "nearest-homolog",
    6: "esm2-35m",
    7: "esm2-150m",
}

FIG_GAPS_LEGEND_MAP = {
    "R $-$ C70": ("cluster70", 0.21),
    "R $-$ C50": ("cluster50", 0.00),
    "R $-$ C30": ("cluster30", -0.21),
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_json(relative: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((ROOT / relative).read_bytes())
    return data


def _strip_tex_comments(text: str) -> str:
    lines: list[str] = []
    for line in text.splitlines():
        cleaned = re.sub(r"((?:^|[^\\])(?:\\\\)*)%.*$", r"\1", line)
        lines.append(cleaned)
    return "\n".join(lines)


def _extract_english_tex(cell: str) -> str:
    """Extract readable English text from a LaTeX table cell or legend entry."""
    text = cell.strip()
    while True:
        updated = re.sub(r"\\hcbi\{[^{}]*\}\{([^{}]*)\}", r"\1", text)
        updated = re.sub(r"\\textbf\{([^{}]*)\}", r"\1", updated)
        if updated == text:
            break
        text = updated
    # Remove row-styling commands such as \hcaltrow, \hcbestrow, \hcmidrule
    text = re.sub(r"\\hc[a-z]+\b", "", text)
    return " ".join(text.split())


def _normalize_zero(value: float) -> float:
    return 0.0 if value == 0.0 else value


def _round_clean(value: float, digits: int) -> float:
    return _normalize_zero(round(value, digits))


def _extract_table_block(tex: str, label: str) -> str:
    label_token = rf"\label{{{label}}}"
    for match in re.finditer(r"\\begin\{table\*?\}(.*?)\\end\{table\*?\}", tex, flags=re.DOTALL):
        block = match.group(1)
        if label_token not in block:
            continue
        tabular = re.search(
            r"\\begin\{tabularx\}\{[^}]+\}\{[^}]+\}(.*?)\\end\{tabularx\}",
            block,
            flags=re.DOTALL,
        )
        if tabular is None:
            raise SystemExit(f"failed to locate tabularx body for table {label!r}")
        return tabular.group(1)
    raise SystemExit(f"failed to locate table with label {label!r}")


def _split_table_rows(tabular_body: str) -> list[list[str]]:
    rows: list[list[str]] = []
    for raw_row in tabular_body.split(r"\\"):
        cleaned = raw_row.strip()
        if not cleaned or "&" not in cleaned:
            continue
        if r"\hctablehead" in cleaned or r"\hcth{" in cleaned:
            continue
        cells = [_extract_english_tex(part) for part in cleaned.split("&")]
        rows.append(cells)
    return rows


def _parse_int(token: str) -> int:
    return int(token.replace(",", "").strip())


def _parse_table1(results_tex: str) -> dict[str, Any]:
    body = _extract_table_block(results_tex, "tab:cohort")
    rows = {row[0]: row[1:] for row in _split_table_rows(body)}

    required = (
        "Downloaded source",
        "Accepted candidates",
        "Frozen cohort",
        "Train / Val / Test",
        "Test support",
    )
    for key in required:
        if key not in rows:
            raise SystemExit(f"missing Table 1 row {key!r} in 04_results.tex")

    downloaded = _parse_int(rows["Downloaded source"][0])
    accepted = _parse_int(rows["Accepted candidates"][0])

    cohort_cells = rows["Frozen cohort"]
    cohort_total = _parse_int(cohort_cells[0])
    c21, c41 = (_parse_int(part) for part in cohort_cells[4].split("/"))
    cohort_by_class = [
        _parse_int(cohort_cells[1]),
        _parse_int(cohort_cells[2]),
        _parse_int(cohort_cells[3]),
        c21,
        c41,
    ]

    split_parts = [_parse_int(part) for part in rows["Train / Val / Test"][0].split("/")]
    if len(split_parts) != 3:
        raise SystemExit(f"unexpected Table 1 Train/Val/Test cell: {rows['Train / Val / Test'][0]}")
    split_counts = {
        "train": split_parts[0],
        "validation": split_parts[1],
        "test": split_parts[2],
    }

    support_cells = rows["Test support"]
    support_total = _parse_int(support_cells[0])
    s21, s41 = (_parse_int(part) for part in support_cells[4].split("/"))
    test_supports = {
        "2.7": _parse_int(support_cells[1]),
        "3.1": _parse_int(support_cells[2]),
        "1.1": _parse_int(support_cells[3]),
        "2.1": s21,
        "4.1": s41,
    }
    if sum(test_supports.values()) != support_total:
        raise SystemExit("Table 1 Test support total does not equal sum of per-class supports")

    return {
        "downloaded": downloaded,
        "accepted": accepted,
        "cohort_total": cohort_total,
        "cohort_by_class": cohort_by_class,
        "split_counts": split_counts,
        "test_supports": test_supports,
    }


def _parse_results_prose(results_tex: str) -> dict[str, Any]:
    clean = _strip_tex_comments(results_tex)

    # Section 4.1 cohort headline counts (EN & ZH)
    en_cohort = re.search(
        r"The source query returned ([\d,]+) records\. Candidate filtering and exact deduplication "
        r"retained ([\d,]+); the frozen cohort contains (\d+) proteins\..*?"
        r"EC~2\.7 is the largest class \((\d+) proteins\)",
        clean,
        flags=re.DOTALL,
    )
    if en_cohort is None:
        raise SystemExit("failed to parse EN Section 4.1 cohort counts from 04_results.tex")
    zh_cohort = re.search(
        r"来源查询返回 ([\d,{}\s]+) 条记录。候选过滤与精确去重后保留 ([\d,{}\s]+) 条；"  # noqa: RUF001
        r"冻结队列有 (\d+) 条蛋白质。.*?EC~2\.7 是最大类别（(\d+) 条）",  # noqa: RUF001
        clean,
        flags=re.DOTALL,
    )
    if zh_cohort is None:
        raise SystemExit("failed to parse ZH Section 4.1 cohort counts from 04_results.tex")
    en_cohort_counts = [
        _parse_int(en_cohort.group(1)),
        _parse_int(en_cohort.group(2)),
        _parse_int(en_cohort.group(3)),
        _parse_int(en_cohort.group(4)),
    ]
    zh_cohort_counts = [
        _parse_int(zh_cohort.group(1).replace("{", "").replace("}", "")),
        _parse_int(zh_cohort.group(2).replace("{", "").replace("}", "")),
        _parse_int(zh_cohort.group(3)),
        _parse_int(zh_cohort.group(4)),
    ]

    # Section 4.1 strict components (EN & ZH)
    comp_match = re.search(
        r"The cohort forms \\hlblue\{(\d+)\}, \\hlblue\{(\d+)\}, and \\hlblue\{(\d+)\} "
        r"strict components at the 70\\%, 50\\%, and 30\\% thresholds",
        clean,
    )
    if comp_match is None:
        raise SystemExit("failed to parse EN strict component counts from 04_results.tex")
    strict_components = {
        "cluster70": int(comp_match.group(1)),
        "cluster50": int(comp_match.group(2)),
        "cluster30": int(comp_match.group(3)),
    }
    zh_comp_match = re.search(
        r"队列在 70\\%、50\\% 与 30\\% 阈值下分别形成 \\hlblue\{(\d+)\}、\\hlblue\{(\d+)\} "
        r"与 \\hlblue\{(\d+)\} 个严格分量",
        clean,
    )
    if zh_comp_match is None:
        raise SystemExit("failed to parse ZH strict component counts from 04_results.tex")
    zh_strict_components = {
        "cluster70": int(zh_comp_match.group(1)),
        "cluster50": int(zh_comp_match.group(2)),
        "cluster30": int(zh_comp_match.group(3)),
    }

    # Section 4.1 random exceedances (EN & ZH)
    exc_match = re.search(
        r"The random-split audit found \\hlpink\{(\d+)\} pairs with identity at least 30\\%, "
        r"of which \\hlpink\{(\d+)\} reach at least 50\\%, and none reaches 70\\%",
        clean,
    )
    if exc_match is None:
        raise SystemExit("failed to parse EN random-split exceedance counts from 04_results.tex")
    random_exceedances = {
        "0.30": int(exc_match.group(1)),
        "0.50": int(exc_match.group(2)),
        "0.70": 0,
    }
    zh_exc_match = re.search(
        r"随机划分审计发现 \\hlpink\{(\d+)\} 个一致性不低于 30\\% 的序列对，"  # noqa: RUF001
        r"其中 \\hlpink\{(\d+)\} 个不低于 50\\%，没有序列对达到 70\\%",  # noqa: RUF001
        clean,
    )
    if zh_exc_match is None:
        raise SystemExit("failed to parse ZH random-split exceedance counts from 04_results.tex")
    zh_random_exceedances = {
        "0.30": int(zh_exc_match.group(1)),
        "0.50": int(zh_exc_match.group(2)),
        "0.70": 0,
    }

    # Section 4.2 C30 ESM-2 highlights & per-class Test supports (EN & ZH)
    en_eval = re.search(
        r"\\hlblue\{(\d+\.\d+)\} for ESM-2 150M and \\hlblue\{(\d+\.\d+)\} for ESM-2 35M on C30"
        r".*?only (\d+) Test proteins, with per-class supports of "
        r"(\d+), (\d+), (\d+), (\d+), and (\d+)",
        clean,
        flags=re.DOTALL,
    )
    if en_eval is None:
        raise SystemExit("failed to parse EN Section 4.2 highlights from 04_results.tex")
    zh_eval = re.search(
        r"C30 上 ESM-2 150M 为 \\hlblue\{(\d+\.\d+)\}，ESM-2 35M 为 \\hlblue\{(\d+\.\d+)\}"  # noqa: RUF001
        r".*?每个划分只有 (\d+) 条测试蛋白质，各类别支持数为 "  # noqa: RUF001
        r"(\d+)、(\d+)、(\d+)、(\d+) 和 (\d+)",
        clean,
        flags=re.DOTALL,
    )
    if zh_eval is None:
        raise SystemExit("failed to parse ZH Section 4.2 highlights from 04_results.tex")

    # Section 4.3 replay counts (EN & ZH)
    v050_match = re.search(
        r"agreed on all \\hlblue\{(\d+)\} deterministic artifacts",
        clean,
    )
    if v050_match is None:
        raise SystemExit("failed to parse EN v0.5.0 replay artifact count from 04_results.tex")
    zh_v050_match = re.search(
        r"在 \\hlblue\{(\d+)\} 个确定性产物上完全一致",
        clean,
    )
    if zh_v050_match is None:
        raise SystemExit("failed to parse ZH v0.5.0 replay artifact count from 04_results.tex")

    v060_match = re.search(
        r"replayed all \\hlblue\{(\d+)\} deterministic files exactly \((\d+) mismatches\)",
        clean,
    )
    if v060_match is None:
        raise SystemExit("failed to parse EN v0.6.0 replay counts from 04_results.tex")
    zh_v060_match = re.search(
        r"精确重放了全部 \\hlblue\{(\d+)\} 个确定性文件（(\d+) 处不一致）",  # noqa: RUF001
        clean,
    )
    if zh_v060_match is None:
        raise SystemExit("failed to parse ZH v0.6.0 replay counts from 04_results.tex")

    return {
        "en_cohort_counts": en_cohort_counts,
        "zh_cohort_counts": zh_cohort_counts,
        "strict_components": strict_components,
        "zh_strict_components": zh_strict_components,
        "random_exceedances": random_exceedances,
        "zh_random_exceedances": zh_random_exceedances,
        "en_c30_esm": {
            "esm2-150m": float(en_eval.group(1)),
            "esm2-35m": float(en_eval.group(2)),
        },
        "zh_c30_esm": {
            "esm2-150m": float(zh_eval.group(1)),
            "esm2-35m": float(zh_eval.group(2)),
        },
        "en_test_supports": {
            "total": int(en_eval.group(3)),
            "by_class": [int(en_eval.group(i)) for i in range(4, 9)],
        },
        "zh_test_supports": {
            "total": int(zh_eval.group(3)),
            "by_class": [int(zh_eval.group(i)) for i in range(4, 9)],
        },
        "v050_replayed_artifacts": int(v050_match.group(1)),
        "zh_v050_replayed_artifacts": int(zh_v050_match.group(1)),
        "v060_replayed_files": int(v060_match.group(1)),
        "zh_v060_replayed_files": int(zh_v060_match.group(1)),
        "v060_replay_mismatches": int(v060_match.group(2)),
        "zh_v060_replay_mismatches": int(zh_v060_match.group(2)),
    }


def _parse_abstracts_and_kpi(
    abstract_en_tex: str, abstract_zh_tex: str, workflow_tex: str
) -> dict[str, Any]:
    en_clean = _strip_tex_comments(abstract_en_tex)
    zh_clean = _strip_tex_comments(abstract_zh_tex)
    wf_clean = _strip_tex_comments(workflow_tex)

    en_abs = re.search(
        r"\\hlblue\{(\d+)\} reviewed.*?contain \\hlblue\{(\d+)\} component crossings "
        r"and \\hlblue\{(\d+)\} matching-threshold.*?all \\hlpink\{(\d+)/(\d+)\}",
        en_clean,
        flags=re.DOTALL,
    )
    if en_abs is None:
        raise SystemExit("failed to parse headline numbers from 00_abstract.tex")

    zh_abs = re.search(
        r"\\hlblue\{(\d+)\} 条经审阅.*?（\\hlblue\{(\d+)\} 违规）.*?\\hlpink\{(\d+)/(\d+)\}",  # noqa: RUF001
        zh_clean,
        flags=re.DOTALL,
    )
    if zh_abs is None:
        raise SystemExit("failed to parse headline numbers from 00_abstract_zh.tex")

    kpi_cards: list[tuple[str, str, str, str, str]] = []
    search_pos = 0
    while True:
        idx = wf_clean.find(r"\hcmetriccard", search_pos)
        if idx == -1:
            break
        pos = idx + len(r"\hcmetriccard")
        args: list[str] = []
        for _ in range(5):
            while pos < len(wf_clean) and wf_clean[pos].isspace():
                pos += 1
            arg, pos = _extract_braced_arg(wf_clean, pos)
            args.append(arg)
        kpi_cards.append((args[0], args[1], args[2], args[3], args[4]))
        search_pos = pos

    if len(kpi_cards) != 4:
        raise SystemExit(
            f"expected 4 Figure 1 KPI cards in 03_workflow.tex, found {len(kpi_cards)}"
        )

    cohort_val, cohort_sub = kpi_cards[0][3], kpi_cards[0][4]
    kpi_cohort_zh = re.search(
        r"\\hcifzh\{5 类（([\d,{}\s]+)\$\\rightarrow\$([\d,{}\s]+)）\}",  # noqa: RUF001
        cohort_sub,
    )
    kpi_cohort_en = re.search(
        r"\\hcifen\{5 EC-2 classes \(([\d,]+)\$\\rightarrow\$([\d,]+)\)\}", cohort_sub
    )
    if kpi_cohort_zh is None or kpi_cohort_en is None:
        raise SystemExit(f"failed to parse Figure 1 cohort KPI card subtitle: {cohort_sub!r}")

    viol_val = int(kpi_cards[1][3].strip())

    replay_val, replay_sub = kpi_cards[2][3], kpi_cards[2][4]
    kpi_replay_zh = re.search(r"\\hcifzh\{v0\.5\.0 全一致 \+ (\d+) 项 v0\.6\.0\}", replay_sub)
    kpi_replay_en = re.search(r"\\hcifen\{v0\.5\.0 exact \+ (\d+) in v0\.6\.0\}", replay_sub)
    if kpi_replay_zh is None or kpi_replay_en is None:
        raise SystemExit(f"failed to parse Figure 1 replay KPI card subtitle: {replay_sub!r}")

    kpi_zero = re.match(r"^\s*(\d+)\s*/\s*(\d+)\s*$", kpi_cards[3][3])
    if kpi_zero is None:
        raise SystemExit(f"failed to parse Figure 1 zero-intervals KPI value: {kpi_cards[3][3]!r}")

    return {
        "abstract_en": [
            int(en_abs.group(1)),
            int(en_abs.group(2)),
            int(en_abs.group(3)),
            int(en_abs.group(4)),
            int(en_abs.group(5)),
        ],
        "abstract_zh": [
            int(zh_abs.group(1)),
            int(zh_abs.group(2)),
            int(zh_abs.group(3)),
            int(zh_abs.group(4)),
        ],
        "kpi_cohort_en": [
            _parse_int(cohort_val),
            _parse_int(kpi_cohort_en.group(1)),
            _parse_int(kpi_cohort_en.group(2)),
        ],
        "kpi_cohort_zh": [
            _parse_int(cohort_val),
            _parse_int(kpi_cohort_zh.group(1).replace("{", "").replace("}", "")),
            _parse_int(kpi_cohort_zh.group(2).replace("{", "").replace("}", "")),
        ],
        "kpi_violations": viol_val,
        "kpi_replay_en": [_parse_int(replay_val), int(kpi_replay_en.group(1))],
        "kpi_replay_zh": [_parse_int(replay_val), int(kpi_replay_zh.group(1))],
        "kpi_zero_intervals": [int(kpi_zero.group(1)), int(kpi_zero.group(2))],
    }


def _parse_table2(
    results_tex: str,
) -> tuple[dict[tuple[str, str], float], dict[str, list[float]]]:
    body = _extract_table_block(results_tex, "tab:macro-f1")
    rows = _split_table_rows(body)

    macro_f1: dict[tuple[str, str], float] = {}
    c30_gaps: dict[str, list[float]] = {}

    ci_pattern = re.compile(r"^([+-]?\d+\.\d+)\s*\[\s*([+-]?\d+\.\d+)\s*,\s*([+-]?\d+\.\d+)\s*\]$")

    for cells in rows:
        if len(cells) != 7:
            raise SystemExit(f"unexpected Table 2 column count ({len(cells)}): {cells!r}")
        method_label = cells[0]
        if method_label not in TABLE2_METHOD_MAP:
            raise SystemExit(f"unrecognized Table 2 method label: {method_label!r}")
        method = TABLE2_METHOD_MAP[method_label]

        for split_name, value_str in zip(SPLITS_ORDER, cells[2:6], strict=True):
            macro_f1[(method, split_name)] = _normalize_zero(float(value_str))

        ci_clean = cells[6].replace("$", "").strip()
        ci_match = ci_pattern.match(ci_clean)
        if ci_match is None:
            raise SystemExit(
                f"failed to parse Table 2 Delta(R-C30) cell for {method}: {cells[6]!r}"
            )
        c30_gaps[method] = [
            _normalize_zero(float(ci_match.group(1))),
            _normalize_zero(float(ci_match.group(2))),
            _normalize_zero(float(ci_match.group(3))),
        ]

    if set(c30_gaps) != set(METHODS_ORDER):
        raise SystemExit(f"Table 2 methods mismatch: {sorted(c30_gaps)} != {sorted(METHODS_ORDER)}")

    return macro_f1, c30_gaps


def _extract_braced_arg(text: str, open_brace_pos: int) -> tuple[str, int]:
    """Extract the balanced content inside `{...}` starting at ``open_brace_pos``."""
    if open_brace_pos >= len(text) or text[open_brace_pos] != "{":
        raise SystemExit(f"expected '{{' at index {open_brace_pos}")
    depth = 0
    for idx in range(open_brace_pos, len(text)):
        ch = text[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[open_brace_pos + 1 : idx], idx + 1
    raise SystemExit(f"unclosed '{{' starting at index {open_brace_pos}")


def _parse_fig_macro_f1(fig_tex: str) -> dict[tuple[str, str], float]:
    clean = _strip_tex_comments(fig_tex)
    plot_pattern = re.compile(
        r"\\addplot\[[^\]]*\]\s*coordinates\s*\{([^}]+)\};\s*\\addlegendentry(?=\{)",
        flags=re.DOTALL,
    )
    coord_pattern = re.compile(r"\(\s*(\d+)\s*,\s*([+-]?\d+(?:\.\d+)?)\s*\)")

    parsed: dict[tuple[str, str], float] = {}
    for match in plot_pattern.finditer(clean):
        coords_raw = match.group(1)
        legend_raw, _ = _extract_braced_arg(clean, match.end())
        legend = _extract_english_tex(legend_raw)
        if legend not in FIG_MACRO_METHOD_MAP:
            raise SystemExit(f"unrecognized fig_macro_f1 legend entry: {legend!r}")
        method = FIG_MACRO_METHOD_MAP[legend]

        coords = coord_pattern.findall(coords_raw)
        if len(coords) != 4:
            raise SystemExit(
                f"expected 4 coordinates for {method} in fig_macro_f1.tex, got {coords}"
            )
        for idx_str, val_str in coords:
            idx = int(idx_str)
            if idx not in (1, 2, 3, 4):
                raise SystemExit(f"unexpected split index {idx} in fig_macro_f1.tex")
            split_name = SPLITS_ORDER[idx - 1]
            parsed[(method, split_name)] = _normalize_zero(float(val_str))

    expected_keys = {(m, s) for m in METHODS_ORDER for s in SPLITS_ORDER}
    if set(parsed) != expected_keys:
        missing = sorted(expected_keys - set(parsed))
        raise SystemExit(f"fig_macro_f1.tex missing coordinates: {missing}")

    return parsed


def _parse_fig_gaps(
    fig_tex: str,
) -> tuple[bool, tuple[float, float], dict[tuple[str, str], list[float]]]:
    clean = _strip_tex_comments(fig_tex)

    xlim_match = re.search(
        r"xmin\s*=\s*([+-]?\d+(?:\.\d+)?)\s*,\s*xmax\s*=\s*([+-]?\d+(?:\.\d+)?)", clean
    )
    if xlim_match is None:
        raise SystemExit("failed to parse xmin/xmax from fig_gaps.tex")
    x_bounds = (float(xlim_match.group(1)), float(xlim_match.group(2)))

    coord_blocks = re.findall(r"coordinates\s*\{([^}]+)\}", clean, flags=re.DOTALL)
    if len(coord_blocks) != 3:
        raise SystemExit(f"expected 3 coordinate blocks in fig_gaps.tex, found {len(coord_blocks)}")
    uses_asymmetric_only = all("+-" not in block for block in coord_blocks)

    plot_pattern = re.compile(
        r"\\addplot\+\[([^\]]*)\]\s*coordinates\s*\{([^}]+)\};\s*\\addlegendentry\{([^}]+)\}",
        flags=re.DOTALL,
    )
    asym_minus_first = re.compile(
        r"^\(\s*([+-]?\d+(?:\.\d+)?)\s*,\s*([+-]?\d+(?:\.\d+)?)\s*\)\s*"
        r"-=\s*\(\s*([+-]?\d+(?:\.\d+)?)\s*,\s*0(?:\.0+)?\s*\)\s*"
        r"\+=\s*\(\s*([+-]?\d+(?:\.\d+)?)\s*,\s*0(?:\.0+)?\s*\)$"
    )
    asym_plus_first = re.compile(
        r"^\(\s*([+-]?\d+(?:\.\d+)?)\s*,\s*([+-]?\d+(?:\.\d+)?)\s*\)\s*"
        r"\+=\s*\(\s*([+-]?\d+(?:\.\d+)?)\s*,\s*0(?:\.0+)?\s*\)\s*"
        r"-=\s*\(\s*([+-]?\d+(?:\.\d+)?)\s*,\s*0(?:\.0+)?\s*\)$"
    )

    intervals: dict[tuple[str, str], list[float]] = {}
    for match in plot_pattern.finditer(clean):
        opts, coords_raw, legend_raw = match.group(1), match.group(2), match.group(3).strip()
        if "x dir=both" not in opts or "x explicit" not in opts:
            raise SystemExit(f"fig_gaps.tex plot {legend_raw!r} missing x dir=both / x explicit")
        if legend_raw not in FIG_GAPS_LEGEND_MAP:
            raise SystemExit(f"unrecognized fig_gaps.tex legend entry: {legend_raw!r}")
        split_name, expected_offset = FIG_GAPS_LEGEND_MAP[legend_raw]

        coord_lines = [line.strip() for line in coords_raw.splitlines() if line.strip()]
        if len(coord_lines) != 7:
            raise SystemExit(
                f"expected 7 coordinates for {split_name} in fig_gaps.tex, found {len(coord_lines)}"
            )

        for line in coord_lines:
            m_minus = asym_minus_first.match(line)
            m_plus = asym_plus_first.match(line)
            if m_minus is not None:
                x_val = float(m_minus.group(1))
                y_val = float(m_minus.group(2))
                dx_lo = float(m_minus.group(3))
                dx_hi = float(m_minus.group(4))
            elif m_plus is not None:
                x_val = float(m_plus.group(1))
                y_val = float(m_plus.group(2))
                dx_hi = float(m_plus.group(3))
                dx_lo = float(m_plus.group(4))
            else:
                raise SystemExit(
                    f"fig_gaps.tex coordinate does not use asymmetric -= / += syntax: {line!r}"
                )

            if dx_lo < 0 or dx_hi < 0:
                raise SystemExit(f"negative error bar magnitude in fig_gaps.tex: {line!r}")

            y_index = round(y_val)
            if y_index not in FIG_GAPS_Y_METHOD_MAP:
                raise SystemExit(f"unexpected y-coordinate {y_val} in fig_gaps.tex")
            if abs((y_val - y_index) - expected_offset) > 1e-6:
                raise SystemExit(
                    f"unexpected y-offset for {split_name} at y={y_val} "
                    f"(expected {expected_offset})"
                )

            method = FIG_GAPS_Y_METHOD_MAP[y_index]
            intervals[(method, split_name)] = [
                _round_clean(x_val, 4),
                _round_clean(x_val - dx_lo, 4),
                _round_clean(x_val + dx_hi, 4),
            ]

    expected_keys = {(m, s) for m in METHODS_ORDER for s in GAP_SPLITS_ORDER}
    if set(intervals) != expected_keys:
        missing = sorted(expected_keys - set(intervals))
        raise SystemExit(f"fig_gaps.tex missing intervals: {missing}")

    return uses_asymmetric_only, x_bounds, intervals


def check(label: str, expected: object, actual: object, checks: list[dict[str, Any]]) -> None:
    checks.append(
        {
            "claim": label,
            "expected": expected,
            "artifact_value": actual,
            "match": expected == actual,
        }
    )
    if expected != actual:
        raise SystemExit(f"verification failed: {label}: {expected!r} != {actual!r}")


def main() -> None:
    checks: list[dict[str, Any]] = []

    results_tex = _strip_tex_comments(
        (ROOT / "docs/paper/sections/04_results.tex").read_text(encoding="utf-8")
    )
    abstract_en_tex = (ROOT / "docs/paper/sections/00_abstract.tex").read_text(encoding="utf-8")
    abstract_zh_tex = (ROOT / "docs/paper/sections/00_abstract_zh.tex").read_text(encoding="utf-8")
    workflow_tex = (ROOT / "docs/paper/sections/03_workflow.tex").read_text(encoding="utf-8")
    fig_macro_tex = (ROOT / "docs/paper/figures/fig_macro_f1.tex").read_text(encoding="utf-8")
    fig_gaps_tex = (ROOT / "docs/paper/figures/fig_gaps.tex").read_text(encoding="utf-8")

    table1 = _parse_table1(results_tex)
    prose = _parse_results_prose(results_tex)
    headlines = _parse_abstracts_and_kpi(abstract_en_tex, abstract_zh_tex, workflow_tex)
    table2_macro_f1, table2_c30_gaps = _parse_table2(results_tex)
    fig_macro_f1 = _parse_fig_macro_f1(fig_macro_tex)
    fig_gaps_asymmetric, fig_gaps_xbounds, fig_gaps_intervals = _parse_fig_gaps(fig_gaps_tex)

    build = _load_json("data/manifests/pilot.build.json")
    check(
        "Table 1 source records downloaded",
        table1["downloaded"],
        build["counts"]["input_records"],
        checks,
    )
    check(
        "Table 1 accepted candidates",
        table1["accepted"],
        build["counts"]["retained_candidates"],
        checks,
    )

    cohort = _load_json("results/released/v0.2.0/pilot-v1.cohort.json")
    check(
        "Table 1 frozen cohort row count",
        table1["cohort_total"],
        cohort["artifacts"]["cohort_manifest"]["row_count"],
        checks,
    )
    selected = [row["selected_count"] for row in cohort["class_summaries"] if row["selected"]]
    check(
        "Table 1 selected per class (2.7, 3.1, 1.1, 2.1, 4.1)",
        table1["cohort_by_class"],
        selected,
        checks,
    )

    expected_cohort_prose = [
        build["counts"]["input_records"],
        build["counts"]["retained_candidates"],
        cohort["artifacts"]["cohort_manifest"]["row_count"],
        selected[0],
    ]
    check(
        "Section 4.1 EN prose cohort counts",
        prose["en_cohort_counts"],
        expected_cohort_prose,
        checks,
    )
    check(
        "Section 4.1 ZH prose cohort counts",
        prose["zh_cohort_counts"],
        expected_cohort_prose,
        checks,
    )

    for name in ("cluster70", "cluster50", "cluster30"):
        manifest = _load_json(f"results/released/v0.2.0/pilot-v1.{name}.json")
        check(
            f"{name} strict components (EN)",
            prose["strict_components"][name],
            manifest["counts"]["strict_component_count"],
            checks,
        )
        check(
            f"{name} strict components (ZH)",
            prose["zh_strict_components"][name],
            manifest["counts"]["strict_component_count"],
            checks,
        )

    split_summary = _load_json("results/released/v0.2.0/split_summary.json")
    for split_name, split in split_summary["splits"].items():
        check(
            f"Table 1 {split_name} split counts (train/validation/test)",
            table1["split_counts"],
            split["counts"],
            checks,
        )

    random_audit = _load_json("results/released/v0.2.0/random.audit.json")
    check(
        "random-split exceedance counts at 0.30/0.50/0.70 (EN)",
        prose["random_exceedances"],
        random_audit["counts"]["exceedance_counts"],
        checks,
    )
    check(
        "random-split exceedance counts at 0.30/0.50/0.70 (ZH)",
        prose["zh_random_exceedances"],
        random_audit["counts"]["exceedance_counts"],
        checks,
    )

    per_class = list(
        csv.DictReader((RELEASED / "v0.5.0/test_per_class.csv").open(encoding="utf-8", newline=""))
    )
    for split_name in SPLITS_ORDER:
        supports = {
            row["label"]: int(row["support"])
            for row in per_class
            if row["split"] == split_name and row["method"] == "majority"
        }
        check(
            f"Table 1 {split_name} test support per class (2.7, 3.1, 1.1, 2.1, 4.1)",
            table1["test_supports"],
            supports,
            checks,
        )
    expected_support_list = [
        table1["test_supports"][k] for k in ("2.7", "3.1", "1.1", "2.1", "4.1")
    ]
    expected_test_prose = {"total": sum(expected_support_list), "by_class": expected_support_list}
    check(
        "Section 4.2 EN prose test supports", prose["en_test_supports"], expected_test_prose, checks
    )
    check(
        "Section 4.2 ZH prose test supports", prose["zh_test_supports"], expected_test_prose, checks
    )

    summary_rows = list(
        csv.DictReader(
            (RELEASED / "v0.6.0/split_performance_summary.csv").open(encoding="utf-8", newline="")
        )
    )
    v060_macro: dict[tuple[str, str], dict[str, str]] = {}
    for row in summary_rows:
        if (
            row["stratum_id"] == "whole_test"
            and row["metric"] == "macro_f1"
            and row["reporting_status"] == "reportable"
        ):
            v060_macro[(row["method"], row["split_name"])] = row

    # Table 2 Macro-F1 (28 cells, parsed directly from 04_results.tex)
    for split_name in SPLITS_ORDER:
        for method in METHODS_ORDER:
            key = (method, split_name)
            row = v060_macro[key]
            check(
                f"Table 2 Macro-F1 {method} / {split_name}",
                table2_macro_f1[key],
                _round_clean(float(row["estimate"]), 3),
                checks,
            )

    # Table 2 Delta(R - C30) [95% CI] column (7 rows, parsed directly from 04_results.tex)
    for method in METHODS_ORDER:
        row = v060_macro[(method, "cluster30")]
        expected_ci = [
            _round_clean(float(row["difference"]), 3),
            _round_clean(float(row["difference_ci_lower"]), 3),
            _round_clean(float(row["difference_ci_upper"]), 3),
        ]
        check(
            f"Table 2 Delta(R-C30) [95% CI] {method}",
            table2_c30_gaps[method],
            expected_ci,
            checks,
        )

    # Section 4.2 prose C30 ESM-2 point estimates (EN & ZH)
    expected_c30_esm = {
        "esm2-150m": _round_clean(float(v060_macro[("esm2-150m", "cluster30")]["estimate"]), 3),
        "esm2-35m": _round_clean(float(v060_macro[("esm2-35m", "cluster30")]["estimate"]), 3),
    }
    check("Section 4.2 EN prose C30 ESM-2 Macro-F1", prose["en_c30_esm"], expected_c30_esm, checks)
    check("Section 4.2 ZH prose C30 ESM-2 Macro-F1", prose["zh_c30_esm"], expected_c30_esm, checks)

    # Figure fig_macro_f1.tex (28 plotted coordinates, parsed directly from PGFPlots)
    for split_name in SPLITS_ORDER:
        for method in METHODS_ORDER:
            key = (method, split_name)
            row = v060_macro[key]
            check(
                f"Figure fig_macro_f1 Macro-F1 {method} / {split_name}",
                fig_macro_f1[key],
                _round_clean(float(row["estimate"]), 4),
                checks,
            )

    # Figure fig_gaps.tex (asymmetric syntax + all 21 intervals against v0.6.0 CSV)
    check(
        "Figure fig_gaps uses asymmetric error-bar syntax (no symmetric +-)",
        True,
        fig_gaps_asymmetric,
        checks,
    )
    for split_name in GAP_SPLITS_ORDER:
        for method in METHODS_ORDER:
            key = (method, split_name)
            row = v060_macro[key]
            artifact_interval = [
                _round_clean(float(row["difference"]), 4),
                _round_clean(float(row["difference_ci_lower"]), 4),
                _round_clean(float(row["difference_ci_upper"]), 4),
            ]
            check(
                f"Figure fig_gaps R - {split_name} {method} [diff, lower, upper]",
                fig_gaps_intervals[key],
                artifact_interval,
                checks,
            )
    check(
        "Figure fig_gaps all 21 plotted intervals include zero",
        True,
        all(interval[1] <= 0.0 <= interval[2] for interval in fig_gaps_intervals.values()),
        checks,
    )
    check(
        "Figure fig_gaps all 21 plotted intervals lie within [xmin, xmax]",
        True,
        all(
            fig_gaps_xbounds[0] <= interval[1] and interval[2] <= fig_gaps_xbounds[1]
            for interval in fig_gaps_intervals.values()
        ),
        checks,
    )

    # Released v0.6.0 & v0.5.0 gap artifact consistency
    v060_gap_rows = [
        row
        for row in summary_rows
        if row["stratum_id"] == "whole_test"
        and row["metric"] == "macro_f1"
        and row["difference_direction"] == "random_minus_comparison"
    ]
    check("v0.6.0 prespecified Random-minus-cluster intervals", 21, len(v060_gap_rows), checks)
    check(
        "v0.6.0 all 21 intervals include zero",
        True,
        all(
            float(row["difference_ci_lower"]) <= 0.0 <= float(row["difference_ci_upper"])
            for row in v060_gap_rows
        ),
        checks,
    )

    v050_gaps = list(
        csv.DictReader(
            (RELEASED / "v0.5.0/generalization_gap.csv").open(encoding="utf-8", newline="")
        )
    )
    check("v0.5.0 prespecified Random-minus-cluster intervals", 21, len(v050_gaps), checks)
    check(
        "v0.5.0 all 21 intervals include zero",
        True,
        all(float(row["lower"]) <= 0.0 <= float(row["upper"]) for row in v050_gaps),
        checks,
    )

    replay_v050 = _load_json("results/released/v0.5.0/replay_report.json")
    check(
        "v0.5.0 replayed deterministic artifacts (EN)",
        prose["v050_replayed_artifacts"],
        replay_v050["compared_file_count"],
        checks,
    )
    check(
        "v0.5.0 replayed deterministic artifacts (ZH)",
        prose["zh_v050_replayed_artifacts"],
        replay_v050["compared_file_count"],
        checks,
    )
    check("v0.5.0 replay byte-identical", True, replay_v050["byte_identical"], checks)

    replay_v060 = _load_json("results/released/v0.6.0/replay_report.json")
    check(
        "v0.6.0 replayed deterministic files (EN)",
        prose["v060_replayed_files"],
        replay_v060["compared_file_count"],
        checks,
    )
    check(
        "v0.6.0 replayed deterministic files (ZH)",
        prose["zh_v060_replayed_files"],
        replay_v060["compared_file_count"],
        checks,
    )
    check(
        "v0.6.0 replay deterministic mismatches (EN)",
        prose["v060_replay_mismatches"],
        replay_v060["deterministic_mismatch_count"],
        checks,
    )
    check(
        "v0.6.0 replay deterministic mismatches (ZH)",
        prose["zh_v060_replay_mismatches"],
        replay_v060["deterministic_mismatch_count"],
        checks,
    )

    # Abstracts & Figure 1 KPI cards (EN & ZH)
    grouped_violations = sum(
        _load_json(f"results/released/v0.2.0/{name}.audit.json")["counts"][
            "threshold_violation_count"
        ]
        for name in GAP_SPLITS_ORDER
    )
    check(
        "Abstract EN headline counts (cohort, crossings, violations, 21/21)",
        headlines["abstract_en"],
        [cohort["artifacts"]["cohort_manifest"]["row_count"], 0, grouped_violations, 21, 21],
        checks,
    )
    check(
        "Abstract ZH headline counts (cohort, violations, 21/21)",
        headlines["abstract_zh"],
        [cohort["artifacts"]["cohort_manifest"]["row_count"], grouped_violations, 21, 21],
        checks,
    )
    expected_kpi_cohort = [
        cohort["artifacts"]["cohort_manifest"]["row_count"],
        build["counts"]["input_records"],
        build["counts"]["retained_candidates"],
    ]
    check("Figure 1 KPI cohort card (EN)", headlines["kpi_cohort_en"], expected_kpi_cohort, checks)
    check("Figure 1 KPI cohort card (ZH)", headlines["kpi_cohort_zh"], expected_kpi_cohort, checks)
    check(
        "Figure 1 KPI grouped violations", headlines["kpi_violations"], grouped_violations, checks
    )
    expected_kpi_replay = [
        replay_v050["compared_file_count"],
        replay_v060["compared_file_count"],
    ]
    check("Figure 1 KPI replay card (EN)", headlines["kpi_replay_en"], expected_kpi_replay, checks)
    check("Figure 1 KPI replay card (ZH)", headlines["kpi_replay_zh"], expected_kpi_replay, checks)
    check(
        "Figure 1 KPI intervals including zero", headlines["kpi_zero_intervals"], [21, 21], checks
    )

    manuscript_sha256 = {relative: _sha256(ROOT / relative) for relative in MANUSCRIPT_SOURCES}

    record = {
        "schema_version": 1,
        "record_type": "manuscript_number_verification",
        "manuscript": "docs/paper/main.tex",
        "manuscript_sources_sha256": manuscript_sha256,
        "checks": checks,
        "all_match": all(entry["match"] for entry in checks),
    }
    output = ROOT / "docs/attestations/manuscript-number-verification.json"
    output.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"verified {len(checks)} claims; record written to {output.relative_to(ROOT)}")
    for relative, digest in manuscript_sha256.items():
        print(f"  {relative} sha256={digest}")


if __name__ == "__main__":
    main()
