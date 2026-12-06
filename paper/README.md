# Manuscript source

`paper.md` is a venue-neutral methods/software-paper draft. It deliberately keeps the scientific
claim boundary narrow and cites the released v0.6.0 pilot as a bounded demonstration.

The JOSS draft is not yet eligible to submit. All foundational metadata, declarations, AI-use
disclosure review, independent clean-checkout reproduction (GitHub issue #7), Zenodo archival
(DOI `10.5281/zenodo.22164608`), and automated manuscript number verification are now completed and
recorded in `paper/readiness.yaml`. On 2026-08-30 the maintainer selected the Journal of Open
Research Software (JORS) as the first journal submission venue (`paper/jors/`), alongside the
single-source LaTeX companion preprint (`docs/paper/`). `paper/paper.md` remains prepared for
possible later JOSS submission once the six-month public-history requirement (after 2027-01-14) and
adoption evidence documented in `docs/venue_assessment.md` are met.

Do not add unpublished exploratory results or regenerate the frozen Test analysis while editing
the manuscript. The authoritative claim boundary is `docs/methods_paper_scope.md`.

## Render the draft

The venue-neutral preview requires Pandoc with Citeproc and Typst:

```bash
cd paper
make check
```

This creates ignored `paper/build/paper.html` and `paper/build/paper.pdf` files. The PDF is a
review copy, not a journal template. The checked draft currently renders as five pages with the
bibliography resolved. Run `make clean` to remove local previews.
