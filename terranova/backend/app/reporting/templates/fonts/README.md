# Bundled report typefaces

These two files are why the customer-facing PDFs render in the typeface the
stylesheets ask for.

## Why they are committed

`report.css`, `quote.css` and `inspection_report.html` have always asked for
`Inter` and `JetBrains Mono`. Nothing ever provided them:

* the backend image installs exactly one font package — `fonts-dejavu`
  (`terranova/backend/Dockerfile`);
* there was no `@font-face` rule anywhere in either template directory;
* no font file shipped in the repo.

So every PDF this platform has ever produced rendered in **DejaVu Sans**, and
every tuned value in those stylesheets — `letter-spacing: -0.02em` on 28pt
headings, the 9pt table type, the four-up KPI grid widths — was chosen for
metrics production did not have. A missing font does not error; it silently
substitutes, and the document still renders. Nothing anywhere said the
typography was fictional.

## Why files rather than a Dockerfile package

`fonts-dejavu` in the Dockerfile fixes the container and nothing else. The same
templates are rendered outside it — by the test suite and by anyone running the
backend locally — and a font that exists only in the image is a document that
looks different depending on where it was produced, with no error either way.
Files next to the stylesheet render identically everywhere, and cost 80 KB.

### Scope: this covers the WeasyPrint documents only

The other PDF engine — headless Edge, behind `tnv.report` and
`tnv.screening_pdf` — is **not** fixed by these files, and does not need to be:
`templates/report.html.j2` asks for `"Segoe UI", Calibri, Arial`, all of which
exist on the Windows box it runs on. `templates/customer_portal.html.j2` does
name `Inter`, but behind a real fallback stack (`'Segoe UI'`, `-apple-system`,
`sans-serif`), so it degrades to a chosen face rather than an accidental one.
Neither is the silent-substitution defect described above.

Note also that any `@font-face` added to a stylesheet **shared** by both engines
must stay inside their intersection: Edge and WeasyPrint do not support the same
CSS, and the failure mode is a rule that renders nothing rather than an error.

## What they are

| File | Family | Upstream |
|---|---|---|
| `Inter-variable-latin.woff2` | Inter (variable, latin subset) | https://github.com/rsms/inter |
| `JetBrainsMono-variable-latin.woff2` | JetBrains Mono (variable, latin subset) | https://github.com/JetBrains/JetBrainsMono |

Both are **variable** fonts: one file covers every weight the stylesheets use,
which is why two files replace the six a static set would need.

## Licence

Both are licensed under the **SIL Open Font License, Version 1.1**, which
permits redistribution provided the licence travels with the files. It does:
`Inter-OFL.txt` and `JetBrainsMono-OFL.txt` are the upstream texts, unmodified.

Neither font is sold, and neither is distributed on its own — they are embedded
in the PDFs the platform generates, which the OFL expressly allows.
