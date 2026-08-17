# Workflow Gates And Progress

Read this before creating downstream artifacts, advancing between phases, or reporting progress.

## Full-Deck Gates

Phase order:

1. Request scope and knowledge-search scope
2. Knowledge retrieval and evidence review
3. Outline and slide-to-evidence mapping confirmation
4. Visual style confirmation
5. Image backend confirmation
6. One sample slide approval
7. Full slide generation
8. QA, citations, speaker notes, and PPT assembly

Do not advance until the previous phase is approved, unless the user explicitly asks to skip that confirmation.

Hard rules:

- Before live retrieval, confirm scope when the query could search sensitive or unrelated knowledge.
- Before evidence review, do not treat retrieved fragments as trusted slide facts.
- Before content approval, do not create final `deck_spec.json`, `speech.md`, prompt jobs, slide images, or `.pptx` files.
- Internal pre-approval artifacts must use `.draft.` filenames, except raw retrieval artifacts and the reviewable `evidence_pack.json`.
- Every used factual claim must keep source ids from retrieval through outline, deck spec, slide job, and citation output.
- If required source images are used, stop at content confirmation and ask the user to verify slide-to-image mapping.

## Single-Slide Gates

Phase order:

1. Request and knowledge-search scope
2. Retrieval and evidence review
3. One-page content specification confirmation
4. Visual style and image backend confirmation
5. Final page generation and review
6. Speaker notes/citations and optional one-page PPTX assembly

Do not generate a separate sample followed by the same final page. The confirmed page is the single final slide.

## Visible Progress

For a non-trivial knowledge-backed deck, keep one active step:

1. Scope request and knowledge queries.
2. Retrieve and review evidence.
3. Confirm content, style, and image backend.
4. Generate and approve one sample slide.
5. Prepare slide jobs and slide state.
6. Dispatch slide subagents and record results.
7. QA, citations, notes, and PPT assembly.

Completion evidence:

- Retrieval: `retrieval_results.jsonl` and `knowledge_run.json` exist.
- Evidence review: `evidence_pack.json` and `source_manifest.json` exist; used items are reviewed; gaps and conflicts are explicit.
- Content: `outline.md` or a single-slide content spec is approved and maps evidence to pages.
- Sample: an approved final-named `origin_image/slide_XX.png` exists for a full deck.
- Jobs: `prompts/slide_XX.json`, `slide_jobs.json`, and `slide_run_state.json` exist.
- Results: generated slides are recorded through `record_slide_result.py`; approved sample slides are accepted.
- Final: expected images exist, citations and notes are final, and the `.pptx` exists.

Do not mark a step complete from chat alone. Use files, reviewed evidence, and script-recorded state.
