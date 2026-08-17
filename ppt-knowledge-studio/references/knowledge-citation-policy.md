# Citation Policy

Read this before writing slide copy, speaker notes, a sources appendix, or the final report.

## Default Mode: Speaker Notes

Keep slide images visually clean and put full citations in `speech.md` under the corresponding `Slide N` heading. After the talk track, add a short source section containing source title, location when available, and source/chunk id.

Example:

```markdown
## Slide 3: Product Results

Presenter talk track...

Sources:
- Internal Product Review 2026, page 12, source `file_x`, chunk `chunk_y`
```

The assembly script writes this text into PowerPoint speaker notes.

## Visible Footnotes

Use visible `[1]`, `[2]` markers only when the user requests professional or strict citation mode. Provide the exact visible citation text in the slide prompt; image models may render small text unreliably, so inspect every marker and source line.

## Sources Appendix

For research, compliance, investment, or formal reporting decks, add one or more native deck pages that list sources. Keep the appendix evidence-backed and assign source ids to the claims on earlier pages.

## Limitations

If Bailian metadata does not include page or section location, cite the document title and stable source/chunk ids. Do not fabricate a page number. Report this limitation in the final response.
