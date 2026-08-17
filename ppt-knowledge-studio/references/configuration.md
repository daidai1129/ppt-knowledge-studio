# Configuration

The fused skill keeps its private runtime separate from all source skills.

## Paths

- Runtime home: `${PPT_KNOWLEDGE_STUDIO_HOME:-~/.ppt-knowledge-studio}`
- Bailian knowledge config: `<runtime-home>/knowledge.env`
- Optional image API fallback config: `<runtime-home>/.env`
- Pinned editable-PPT Node package: the installed skill root `package.json`

## Configure Bailian

```powershell
python {skill_root}/scripts/workflow_controller.py knowledge-config `
  --api-key "..." `
  --workspace-id "llm-..." `
  --service-id "aid-..."
```

The config file is intentionally outside the Skill folder and must not be included in a ZIP or repository.

## Explicit Migration

Copy an existing configuration only when intended:

```powershell
python {skill_root}/scripts/workflow_controller.py migrate-config `
  --from-path ~/.codex-ppt-skill/knowledge.env
```

This leaves the source file unchanged. It refuses to overwrite the new config unless `--force` is supplied.

## Checks

```powershell
python {skill_root}/scripts/workflow_controller.py doctor
python {skill_root}/scripts/workflow_controller.py knowledge-doctor
python {skill_root}/scripts/workflow_controller.py knowledge-doctor --check-api
```

Never place `knowledge.env`, `.env`, `node_modules`, generated PPTX files, or retrieval output inside a distributable Skill package.
