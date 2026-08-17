# Hybrid Content Binding

Use `knowledge-rebuild` when a visual reference supplies the layout and reviewed knowledge supplies replacement content.

## Preconditions

- Every target page has a reviewed `page_element_map.json`.
- `knowledge/evidence_pack.json` has top-level status `reviewed` or `approved`.
- Every used evidence item has `review_status=reviewed|approved` and is not discarded.
- The user has approved the proposed replacement content and source assignment before `binding apply`.

## Contract

Create `content_binding.json` from `content_binding.template.json`:

```json
{
  "schema_version": 1,
  "mode": "knowledge-rebuild",
  "status": "draft",
  "pages": [
    {
      "page_dir": "pages/page_001",
      "speaker_notes": "Presenter talk track.",
      "bindings": [
        {
          "element_id": "text_001",
          "replacement_text": "One visible replacement line",
          "claim_type": "fact",
          "evidence_ids": ["ev_001"],
          "source_ids": ["file_x"],
          "fit_policy": "preserve-box"
        }
      ]
    }
  ]
}
```

Rules:

- Bind only `source-text-only` text elements.
- Keep one visible line per element; replacement text must contain no line break.
- Preserve element id, `box_px`, z-order, and style by default.
- Facts and inferences require evidence and source ids. Proposals may be source-free but must remain proposals.
- If the new text does not fit the existing box, revise the wording or explicitly approve a layout change. Do not hide the issue with global shrink-to-fit.

`binding validate` checks target existence, evidence review state, source consistency, single-line fit, and page-map validity. `binding apply` creates `page_element_map.pre-content-binding.json`, updates the text elements, preserves knowledge provenance in each element, and writes `speaker-notes.txt` with `[Sources]`.
