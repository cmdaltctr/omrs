# Experiment 35 Shareable Example Set

This folder holds a small, self-contained example of Experiment 35 inputs and outputs for the public release (task 3.4, design D10). It contains no corpus passage text and no personal identifiers.

## Attribution and Licence

- Source dataset: BioASQ (`enelpol/rag-mini-bioasq`, test split), licensed under **CC BY 2.5**.
- Included items: three pre-freeze smoke questions (`4043`, `1372`, `604`, all in Half B). They were recorded from the 2026-11-28 pre-freeze check (`e4b-c1024-r0.6b-hon`, run 1) and are declared in `preregistration.md` section 5 as pre-freeze smoke items that are never scored as results and feed no selection step or analysis.
- Only question metadata, gold PubMed passage IDs, ranked chunk IDs, numeric scores, and one search trace appear here. No PubMed abstract text is included.

## Files and How to Read Them

### `input/questions.jsonl`
Each line is a JSON object for an example question. The fields are:
- `qid`: question identifier in BioASQ.
- `dataset`: dataset name (`"bioasq"`).
- `half`: pre-registered split half (`"A"` or `"B"`).
- `text`: question text.
- `relevant`: list of gold PubMed passage IDs.

### `expected_output/search.jsonl`
This file holds the top 10 retrieved chunks per question from setup `e4b-c1024-r0.6b-hon` (4B embedder, 1,024-token chunks, 0.6B reranker on, BM25 hybrid on). The fields are:
- `qid`: question identifier.
- `chunks`: ranked list of `{chunk_id, score, stem, page_label, tokens}` entries. On BioASQ, `stem` is the PubMed passage ID that is used for unit scoring.

### `expected_output/scores.jsonl` and `expected_output/scores-summary.json`
These files hold illustrative retrieval scores computed offline from `expected_output/search.jsonl` with the pure helper functions `score_question` and `summarise` in `analysis/scoring35.py`, not written through the guarded main-run `write_scores` path (which stays gated by `require_half_b`). The fields are:
- `units`: top 10 unique passage IDs in rank order.
- `ndcg_at_10`: binary nDCG@10 (primary retrieval metric).
- `recall_at_10`: share of gold passages found in the top 10 units.
- `mrr_at_10`: reciprocal rank of the first gold passage in the top 10.
- `evidence_recall_20k`: share of gold passages inside the evidence window (top 10 chunks here).
- `unmapped_chunks`: count of retrieved chunks that did not map to a corpus unit (`0` here).

### `expected_output/trace.jsonl`
This file holds one search-stage trace record (`qid` `4043`, with the top 10 retrieved entries shown). It illustrates the trace schema: `benchmark_revision`, `run_id`, `arm`, `repetition`, `dataset`, `question_id`, `stage`, `effective_settings`, `model_identities`, `retrieved`, `durations_s`, `status`, and `error`.

## Verification

Run the release checker against a local corpus folder (for example the BioASQ corpus text). It confirms that the example pack has zero corpus-text leaks and zero personal identifiers:

```bash
uv run --no-sync python experiments/_lib/release_check.py \
  experiments/35-full-rag-benchmark-2026-11-01/examples \
  --corpus <path-to-corpus-text-dir>
```

The expected exit code is `0` (`release check: 0 finding(s)`).
