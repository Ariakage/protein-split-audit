<!-- SPDX-License-Identifier: CC-BY-4.0 -->

# Methods paper (LaTeX / AkaTechReport `theme=apple`)

This directory contains the single-source multilingual LaTeX manuscript of the
ProteinSplitAudit methods paper, built with the
[AkaTechReport template](https://github.com/Ariakage/tech-report-template) using
`theme=apple` (`style/healthcard.sty`).

## Layout

- `main.tex` — entry point configured with `\usepackage[theme=apple, lang=en]{style/healthcard}`,
  PDF/XMP metadata (`\hcsetup`), Independent Researcher affiliation, resource pills, and section includes.
- `style/healthcard.sty` — template style package (`theme=apple`, single-source `lang=en|zh|bilingual`).
- `sections/` — single-source English and Chinese content (`00_abstract.tex`, `00_abstract_zh.tex`,
  `01_introduction.tex` through `06_discussion_conclusion.tex`).
- `figures/` — pure-TikZ logos (`logos.tex`), 12-stage workflow diagram (`fig_workflow.tex`), and
  native PGFPlots figures (`fig_macro_f1.tex`, `fig_gaps.tex`) plotted directly from the immutable
  `results/released/v0.6.0/split_performance_summary.csv` aggregate artifact.
- `bib/references.bib` — BibTeX bibliography formatted with `ACM-Reference-Format`.
- `latexmkrc` & `Makefile` — isolated builds into the ignored `build/` directory (no `-shell-escape`).

## Build

Run from the repository root:

```bash
# Default: Pure English (lang=en, pdfLaTeX, 100% Type 1 arXiv-safe)
make -C docs/paper clean all

# Pure Chinese or Bilingual (after setting lang=zh or lang=bilingual in main.tex)
make -C docs/paper xelatex
```

Outputs are written to `docs/paper/build/main.pdf` (ignored by Git). Run
`make -C docs/paper preview` to render 180 DPI PNG pages into `docs/paper/build/preview/`.

## Verification and claim boundary

Every numerical claim in `sections/` and `figures/` matches the immutable released artifacts in
`results/released/` and `data/manifests/` and is cross-checked by
`scripts/verify_manuscript_numbers.py` (132 matching checks logged in
`docs/attestations/manuscript-number-verification.json`). Do not add unpublished exploratory
results or reopen the frozen Test set while editing the manuscript.
