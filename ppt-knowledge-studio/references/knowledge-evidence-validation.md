# Evidence Validation

Read this after `evidence_pack.json` is created and before final content planning.

## Review Contract

The generated pack contains retrieval candidates, not automatically trusted facts. For every item used in the presentation:

1. Check that the fragment directly supports the intended statement.
2. Check title, document id, chunk id, score, and location metadata.
3. Deduplicate repeated wording from the same source.
4. Compare numbers, dates, names, scope, units, and versions across sources.
5. Assign one claim type:
   - `fact`: explicitly supported by one or more source fragments.
   - `inference`: reasoned from named supporting sources but not stated directly.
   - `proposal`: a recommended action or framing, not a historical fact.
   - `discarded`: irrelevant, duplicated, stale, contradictory without resolution, or too weak.
6. Change used items from `unreviewed` to `reviewed` and preserve source ids.

Do not advance while any item selected for the outline remains `unreviewed`.

## Conflicts

Record conflicting evidence in `evidence_pack.json` with the competing evidence ids, conflicting values, likely cause, and resolution status. Resolve only with an explicit rule such as newest authoritative source, agreed measurement scope, or user choice.

If no justified resolution exists, show the disagreement in the content or ask the user. Never silently select the value that fits the narrative.

## Gaps

Record unanswered queries, missing metrics, absent source locations, and weak coverage under `gaps`. A gap may result in:

- another focused retrieval query;
- a clearly labeled inference;
- a source-free proposal;
- removal of the unsupported content;
- a user question.

## Slide Assignment

After review, create concise slide claims. Do not copy large raw fragments into slide jobs. A slide claim contains statement, claim type, source ids, source titles, optional location, and confidence.

Factual claims require source ids. Inferences should include all supporting source ids. Proposals may omit sources, but the wording must remain a recommendation.
