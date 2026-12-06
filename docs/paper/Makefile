# SPDX-License-Identifier: CC-BY-4.0

.PHONY: all xelatex check preview clean

BUILD_DIR := build
PDF := $(BUILD_DIR)/main.pdf
SOURCES := main.tex style/healthcard.sty bib/references.bib $(wildcard sections/*.tex) $(wildcard figures/*.tex)

# Default: pure pdfLaTeX (matches lang=en, 100% Type 1 arXiv-safe)
all: $(PDF)

$(PDF): $(SOURCES)
	@mkdir -p $(BUILD_DIR)
	latexmk -pdf main.tex

# Recommended when compiling with lang=zh or lang=bilingual (uses TeX Live Fandol CJK fonts)
xelatex: $(SOURCES)
	@mkdir -p $(BUILD_DIR)
	latexmk -xelatex main.tex

check: all
	@test -s $(PDF)

preview: $(PDF)
	@mkdir -p $(BUILD_DIR)/preview
	pdftoppm -png -r 180 $(PDF) $(BUILD_DIR)/preview/page

clean:
	latexmk -C
	rm -rf $(BUILD_DIR)
