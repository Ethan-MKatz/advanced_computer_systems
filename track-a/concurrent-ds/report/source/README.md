Source of the report PDF. `report.html` holds the text (figures referenced as `PLOTS/<file>`);
`build_docx.py` turns it into the .docx (needs `python-docx` and `beautifulsoup4`), and
LibreOffice converts that to PDF:

```bash
python build_docx.py report.html ../../results/plots "../ACS Report 7_ Concurrent Data Structures and Memory Coherence.docx"
soffice --headless --convert-to pdf "../ACS Report 7_ Concurrent Data Structures and Memory Coherence.docx" --outdir ..
```
The .docx can also be uploaded to Google Drive and opened as a Google Doc for editing.
