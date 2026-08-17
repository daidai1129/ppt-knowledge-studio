# Knowledge Retrieval

Read this before querying Alibaba Bailian or creating knowledge-backed content.

## Required Bailian Setup

Use a published Alibaba Bailian Knowledge Search service, not a Knowledge Chat answer endpoint. The service should bind the intended knowledge bases and own query rewriting, hybrid retrieval, reranking, thresholds, filters, and result limits.

Required values:

- `DASHSCOPE_API_KEY`: secret API key. Never place it in deck files or chat.
- `BAILIAN_WORKSPACE_ID`: workspace id used to build the service URL.
- `BAILIAN_KNOWLEDGE_AGENT_ID`: published Knowledge Search service `agent_id`. Internally call it `knowledge_service_id` to avoid collision with slide-subagent ids.
- `BAILIAN_KNOWLEDGE_BASE_URL`: optional complete workspace base URL override.

The default private config location is `${PPT_KNOWLEDGE_STUDIO_HOME:-~/.ppt-knowledge-studio}/knowledge.env`.

Configure locally:

```bash
python3 {skill_root}/scripts/knowledge/knowledge_runtime.py config \
  --api-key "your-private-key" \
  --workspace-id "llm-..." \
  --service-id "aid-..."
```

Do not ask the user to paste an API key into chat. Prefer environment variables or let the user run the local config command.

Check configuration without an API call:

```bash
python3 {skill_root}/scripts/knowledge/knowledge_runtime.py doctor
```

Run one live search only when troubleshooting or after the user authorizes live retrieval:

```bash
python3 {skill_root}/scripts/knowledge/knowledge_runtime.py doctor \
  --check-api \
  --query "测试知识库连接"
```

## Query Plan

Create `knowledge_request.json` before retrieval. Generate a template with:

```bash
python3 {skill_root}/scripts/knowledge/retrieve_knowledge.py \
  --write-template {deck_dir}/knowledge_request.json
```

Required structure:

```json
{
  "mode": "full_deck",
  "topic": "Topic",
  "audience": "Audience",
  "goal": "Decision or understanding the deck should enable",
  "citation_policy": "speaker_notes",
  "queries": [
    {
      "query_id": "q_01",
      "query": "One focused question",
      "purpose": "background, comparison, evidence, risk, or recommendation",
      "slide_numbers": [2, 3],
      "images": []
    }
  ]
}
```

For one slide, use 3-5 complementary questions: definition/context, capability or mechanism, evidence/result, differentiation, and risk or next step. For a deck, generate queries by section or slide group. Avoid one broad query for the entire deck.

Do not put sensitive source excerpts into the query unless necessary. Queries may be logged by the external service.

Validate without a network call:

```bash
python3 {skill_root}/scripts/knowledge/retrieve_knowledge.py \
  --request {deck_dir}/knowledge_request.json \
  --out-dir {deck_dir} \
  --dry-run
```

## Retrieve And Normalize

Run:

```bash
python3 {skill_root}/scripts/knowledge/retrieve_knowledge.py \
  --request {deck_dir}/knowledge_request.json \
  --out-dir {deck_dir}
```

This writes:

- `retrieval_results.jsonl`: normalized raw fragments, one result per line.
- `knowledge_run.json`: provider, query count, hit counts, and retrieval time. It must not contain secrets.

Then build the review surface:

```bash
python3 {skill_root}/scripts/knowledge/build_evidence_pack.py \
  --results {deck_dir}/retrieval_results.jsonl \
  --out-dir {deck_dir}
```

This writes:

- `evidence_pack.json`: deduplicated evidence candidates with `unreviewed` status.
- `source_manifest.json`: document and provider metadata.

`retrieval_results.jsonl` is raw run evidence. Do not hand-edit it. Re-run retrieval with `--force` when the query plan changes. Review and annotate `evidence_pack.json` instead.

## Failure Rules

- Missing config: stop and report the missing variable names; never request the key value in chat.
- HTTP 401/403: stop and report workspace, service publication, API-key ownership, or permission as likely causes.
- HTTP 429 or transient server error: the adapter retries with bounded backoff. Report failure after attempts are exhausted.
- Empty results: record a knowledge gap. Do not invent an answer.
- Missing page/location metadata: cite document title and source/chunk id, and report that precise page citation is unavailable.
- Knowledge service unavailable: stop before producing knowledge-backed final content unless the user explicitly chooses a source-free workflow.
