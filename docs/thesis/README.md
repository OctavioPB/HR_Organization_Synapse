# Thesis

An academic-style review of the system, in the OPB Reference Series format (21 Letter pages). It covers
the repository as of 2026-12-22, after PR #9.

| Language | PDF | Source |
|---|---|---|
| English | [Thesis.pdf](Thesis.pdf) | [Thesis.html](Thesis.html) |
| Español | [Thesis-esp.pdf](Thesis-esp.pdf) | [Thesis-esp.html](Thesis-esp.html) |

The two versions have the same structure: an abstract, 18 chapters and references. Every figure comes
from the repository: the validation suites in [tests/validation/](../../tests/validation/), the CI, and
the documents in [docs/](../). The organizations in the tests and screenshots are synthetic; the
real-data results use the public SNAP email-Eu-core network, which is fetched at test time and not
committed.

## Rebuilding the PDFs

The HTML files are self-contained apart from web fonts and the screenshots in
[../screenshots/](../screenshots/). Print them from any Chromium browser (paper size Letter, margins none,
background graphics on), or from the command line:

```bash
msedge --headless --no-pdf-header-footer --print-to-pdf=Thesis.pdf Thesis.html
msedge --headless --no-pdf-header-footer --print-to-pdf=Thesis-esp.pdf Thesis-esp.html
```

A script at the end of each HTML file fills in the page numbers and the index. To check that no page
overflows, open a file with `?check` appended to its URL: the script adds a line `OVERFLOW[...]` at the
end of the document that lists any page whose content runs into the footer.
