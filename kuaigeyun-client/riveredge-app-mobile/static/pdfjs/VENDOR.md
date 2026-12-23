# PDF.js vendor assets

- Library: pdfjs-dist 4.8.69
- Source: `riveredge-frontend/node_modules/pdfjs-dist`
- License: Apache License 2.0, see `PDFJS-LICENSE`
- Included runtime files: `pdf.min.mjs`, `pdf.worker.min.mjs`
- Included data: complete `cmaps/` and complete `standard_fonts/` directories, so Chinese CID font mapping is not reduced to a subset.
- Local viewer: `viewer.html`, `viewer.js`, `viewer.css`. The viewer renders PDF pages only into canvas elements and does not create a text layer.

These files are application static assets. They are intentionally independent of the React build output.
