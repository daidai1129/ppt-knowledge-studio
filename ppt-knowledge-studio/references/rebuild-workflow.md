# Editable Image Rebuild Workflow

Use this route for screenshots, scans, raster pages, image PDFs, and image-based PPT/PPTX files.

## Required Order

1. Render multi-page inputs to one complete raster image per page without cropping or resizing.
2. Run `prepare-page` for every page.
3. Inspect `source.png` and fill `page_element_map.json` in three passes: visible text lines, basic geometry, then complex visuals.
4. Compile the map and inspect the numbered overlay and coverage audit.
5. Generate each prepared reference asset sheet exactly once with the returned prompt and reference image.
6. Record generated sheets through the routed controller.
7. Run `finish` to slice assets, build PPTX, render, calibrate text, compare, and validate.
8. Merge completed page directories in source order for multi-page output.

## Commands

```powershell
python {skill_root}/scripts/workflow_controller.py prepare-page <source.png> <page-dir>
python {skill_root}/scripts/workflow_controller.py rebuild compile <page-dir>
python {skill_root}/scripts/workflow_controller.py rebuild next-job <page-dir>
python {skill_root}/scripts/workflow_controller.py rebuild record <page-dir> <generated-sheet.png>
python {skill_root}/scripts/workflow_controller.py rebuild finish <page-dir>
python {skill_root}/scripts/workflow_controller.py rebuild merge <page-dir> ... --out <deck.pptx> --objects-out <page_objects.json>
```

Use `references/rebuild-page-element-map-schema.md` and `references/rebuild-ppt-pixel-contract.md` as the detailed contracts. Do not call lower-level rebuild scripts directly.
