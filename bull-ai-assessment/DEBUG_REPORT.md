# Debug report: JSW Energy Q2 FY26 regression

## Finding

Information was not lost in PDF parsing. The 49-page JSW Energy source produced 49 page records, 116 tables, 49 detected headings, and 204 image references. It was lost later in the pipeline.

The original run’s saved financial-agent response contains Total Revenue, EBITDA, PAT, Cash PAT, Net Debt, and multiple period values. The response ended while emitting a later trend field, so strict `json.loads` failed and the old pipeline discarded the **entire** response. This is why all financial tables in the PDF became “Not disclosed.”

Retrieval was also too restrictive: each agent received one 700-token chunk. The management query retrieved a sustainability page, so the report contained ESG metrics but missed strategic updates and capacity information.

## Fixes

- Added a persistent `debug_runs/<timestamp>/` artifact directory for each report.
- Changed default chunks to 1,800 tokens with 180-token overlap, preserving complete pages and tables.
- Logs chunk IDs, page ranges, section titles, queries, and similarity scores for every agent retrieval.
- Saves raw responses before parsing; raw agent output is retained even when parsing or validation fails.
- Recovers only complete top-level fields from a response truncated mid-JSON. No values are invented or synthetically repaired.
- Normalizes table-shaped financial trends and quarterly rows into the typed report schema without dropping their periods.
- Treats `N/A`, `Not disclosed`, and empty containers as empty merge values so they cannot replace useful information.
- Generates summary sections from already extracted facts rather than requiring presentation headings such as “Investment Thesis.”

## Before vs. after

| Stage | Before | After |
|---|---|---|
| Financial JSON truncation | Entire response discarded | Complete fields such as Revenue, EBITDA, PAT, Cash PAT retained |
| Retrieval auditability | No evidence trail | Query, chunk ID, score, pages, and section stored |
| Merge | Placeholder strings could block facts | Placeholders are empty; nested lists/dictionaries merge |
| Validation | Failure returned 502 with little inspection data | Raw payload and final validation error are persisted |

## Inspecting a run

Open the newest folder in `debug_runs/`. It contains `01_parsed_document.json`, `02_chunks.json`, `03_embeddings.json`, `04_retrieved_chunks.json`, raw/parsed agent output under `05_agent_outputs/`, `06_merged_output.json`, and `07_final_reportdata.json`.

For JSW regression checks, verify `Total Revenue`, `EBITDA`, `Profit After Tax`, `Cash Profit After Tax`, strategic highlights, and risks in the raw financial/highlights/management artifacts, then compare the same items in the final report JSON and PDF.
