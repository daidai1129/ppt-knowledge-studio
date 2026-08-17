# Routing And Project Contract

Choose one route before retrieval, page reconstruction, or slide generation.

## Routing Rules

- Brief, outline, report, or topic → `knowledge-generate`.
- Image, scan, image PDF, or image-based PPT/PPTX without requested knowledge → `image-rebuild`.
- Reference image/deck plus requested knowledge enrichment → `knowledge-rebuild`.
- An ambiguous PDF defaults to `image-pdf`; use `--input-kind report` when it is source material rather than a visual reference.

Do not query private knowledge merely because a visual reference exists. The user must request knowledge enrichment or the task must explicitly require private knowledge.

## Project Layout

```text
project/
├── studio_project.json
├── workflow-state.json
├── knowledge/
│   ├── knowledge_request.json
│   ├── retrieval_results.jsonl
│   ├── evidence_pack.json
│   └── source_manifest.json
├── pages/
│   └── page_001/
│       ├── source.png
│       ├── page_element_map.json
│       ├── speaker-notes.txt
│       └── page.pptx
├── content_binding.json
├── origin_image/
├── prompts/
└── final/
```

`studio_project.json` fixes the route and output model. Never store API keys or signed source URLs in it.

## Output Models

- `knowledge-generate` uses a complete generated slide image for each page.
- `image-rebuild` and `knowledge-rebuild` use native text, shapes, lines, paths, and isolated complex PNG assets.
- Do not mix output models within one page. A hybrid knowledge workflow still uses the editable rebuild compiler.
