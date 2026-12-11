"""Clean-base install tripwire (task 5.4, make-lancedb-default-and-isolate-chromadb).

Proves the base environment contains neither Chroma distribution, that the
installed project metadata keeps both packages behind the ``chroma`` extra
marker, and that the default runtime path (settings → compose → retrieval)
never loads a Chroma module. The whole module skips when the ``chroma``
extra IS installed — the Coverage CI job runs the complement suite.

The executed-count pin reads the passed count from the fast-suite JUnit report
named by ``OMRS_TRIPWIRE_JUNIT`` when it is set, as in ``scripts/local_ci.sh``
and CI. Without it, the module runs the fast suite itself in a subprocess.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from importlib import import_module, metadata
from importlib.util import find_spec
from pathlib import Path

import pytest
from tests._tripwire_report import junit_passed_count

_CHROMA_INSTALLED = find_spec("chromadb") is not None

pytestmark = pytest.mark.skipif(
    _CHROMA_INSTALLED,
    reason="chroma extra installed; this tripwire asserts the clean base install",
)

_CHROMA_DISTS = ("chromadb", "llama-index-vector-stores-chroma")

# ── Base-skip manifest (task 5.2) ─────────────────────────────────────
# The only sanctioned base skips are the named Chroma-gated files. These
# pinned counts come from a clean base install at
# make-lancedb-default-and-isolate-chromadb (commits 869105b..c73f9b4),
# measured via `uv sync --frozen` (the CI-equivalent base state); bump
# them only when the suite legitimately changes. The executed and
# skipped counts come from the self-ignored ``-rs`` run summary line.
# capability added the red-first core (15), compose (4), MCP transport
# (16), LM-free search guard (2), OpenAPI conformance (3) and the
# seven-tool discovery rename, plus five CLI transport cases for
# `omrs answer` (net +46; 2178 -> 2224). The slow golden-answer case
# is deselected by the not-slow marker, not skipped.
# Re-baselined at add-grounded-answer-synthesis-3 review remediation:
# the second review round added the MRTR split suite, filter-security
# fuzz corpus, citations/synthesis bounds, compose degradation, CLI
# stream/hybrid/no-evidence cases, conformance null-and-limits pins,
# and CLI failure-path coverage (2224 -> 2363), plus the similarity
# threshold finiteness case (2364).
# Re-baselined at add-claim-verification-stage: the injected judge,
# graceful-degradation, prompt-injection, profile/env precedence, compose,
# diagnostics, MRTR-prefetch, and transport-level judge-threading suites,
# plus the review round (trailing citations, delimiter escaping, CLI
# degradation) added 39 counted cases (2398 -> 2437).
# Re-baselined at make-omrs-a-standalone-framework-4 review remediation:
# the PR-85 review fixes added the engine-isolation suites — builder
# validation and resolver wiring (legacy-env, fail-closed Chroma,
# explicit-settings strategies, store/env snapshot), engine answer
# threading and LLM-failure propagation, verify degradation, close
# release/reject, profile-resolver store and env-snapshot cases,
# injected-model cache cases, the write-contract global-forbidden and
# adapter-close cases, the SearchRetriever forwarding case, and the
# rewritten settings-guard fixtures, and the decisive two-engine
# isolation suite (tasks 4.8/4.9) with engine-level profile-isolation
# cases (2468 -> 2508 executed, and the two new chroma-gated
# write-contract cases add 2 base skips: 127 -> 129).
# Reference counts assume historical ground truth and the Qwen tokenizer cache
# are present, and the optional OpenAI-like adapter is absent.
# Re-baselined at add-vector-store-label-to-knowledge-base: two registry label
# cases and three collection-list store cases add 5 executed tests (5142 -> 5147).
# Re-baselined at add-collection-display-name: the display name round-trip case,
# 16 route cases and one OpenAPI case add 18 executed tests (5147 -> 5165).
# Re-baselined at organise-backend-folders (2026-10-16): the folder-layout (11)
# and folder-guide (41) suites, 9 registry-string and import-detector cases, 3
# wheel-guide cases, 1 route-scan case and 3 contract-coverage cases for the new
# packages add 68 executed tests (5165 -> 5233). No test was removed.
# Re-baselined at unify-profiles-and-pipelines (2026-10-17): the profile store,
# service, upgrade, resolver, contract, Engine dispatch, route, MCP, CLI and
# watcher suites add 349 executed tests (5233 -> 5582). One test was removed:
# the old "runs on one Engine are serialised" case, replaced by the locking suite.
# Re-baselined at add-chat-history-and-canvas-view-controls (2026-10-18): migration 5 (4),
# chat repository (16) and chat route (14) cases add 34 executed tests (5741 -> 5775);
# the 14 route cases need the web extra.
# Two layout direction cases (GraphLayout model) add 2 more (5775 -> 5777 with the web extra).
# Five chat route error-branch cases (codecov patch gap) add 5 more (5784 -> 5789).
# Re-baselined at add-llm-provider-settings (2026-10-18): descriptor, value-source, keychain,
# engine-provider, redaction, connection and Chat settings route cases add 261 (5789 -> 6050).
# Re-baselined at the openai_compatible and anthropic providers (2026-10-18): 43 descriptor,
# value-source, redaction and Engine cases, 31 route cases (they need the web extra) and 62
# extra role-by-provider parameter cases add 136 (6050 -> 6186). The Anthropic build case uses
# a stub module, so it runs with or without the anthropic extra.
# 6197 = 6190 measured here + 3 tokenizer + 4 ground-truth cases that skip on a clean runner.
# The last four cases are the shared-prefix redaction and no-environment-key tests.
# +5 (2026-10-18, TDR-036): empty-reply and refine-swallow cases in test_answer_empty_reply.py.
# +52 (2026-10-18, user config folder): test_user_config.py and the key-route log test.
# +206 (2026-10-18, context windows and the managed llama.cpp server): settings, launch rules,
# lifecycle with a fake server, routes, Ollama call payloads.
# 6460 = 6453 measured with the web extra + 3 tokenizer + 4 ground-truth cases.
# +2 (2026-10-18): the own-group signal guard tests in test_llamacpp_server_lifecycle.py.
# +15 (2026-10-18, task 17.9): llama.cpp idle sleep rule, route, settings and lock cases.
# +1 (2026-10-18): status read during a timed-out start never says exited.
# +1 (2026-10-19): the fake llama-server answers without a reverse DNS lookup.
# -2 (2026-10-19): the two real-Uvicorn signal tests in test_launch_link.py are marked slow.
# +54 (2026-10-19, add-web-power-menu): admission count (4), power control argv and runner
# (15), power routes (26), launch wiring (2) and the `omrs web start` command (7).
# +499 (2026-10-19, move-settings-to-config-file): the settings-file source, JSONC editor and
# writer, key references, handover, restart snapshot, configuration route, `omrs config`
# commands and the file-backed settings routes. Measured with the web extra: 7162 executed
# against 6663 before (6670 less the 7 optional cases above).
# +2 (2026-10-19, fix/settings-file-test-isolation): a working-folder .env must not leak into
# tests, one case per leak path (os.environ at import, Settings env_file). No fastapi needed.
# +6 (2026-10-19, answer layout prompt): the layout and slack cases of test_answer_prompt_format.py.
# +9 (2026-10-20, profile preview): test_profile_contract_search_graph.py. No fastapi needed.
# +24 (2026-10-20, persistent-web-auth-token): test_web_page_secret.py covers the secret file,
# the page rule, restart acceptance and redaction. All 24 need fastapi.
# +3 (2026-10-20, fix/shell-key-test-isolation): a provider key exported in the shell must not
# leak into tests, one case per provider key. No fastapi needed.
# +48 (2026-10-20, add-judge-model-setting): judge lock unit, live judge fields, alias rule,
# handover guard and the judge settings routes. 32 of them need fastapi.
# +6 (2026-10-20, studio-full-settings): test_hybrid_shape_parity.py pins the Studio hybrid
# switch shape file to the search and answer templates. No fastapi needed.
# +106 (2026-10-20, document-reading-settings with studio-full-settings): the write rules (51),
# reading body (16), OCR engine options (6) and document-reading route (33) cases. Measured
# 7318 executed in the joined worktree with no ground truth and no tokenizer cache (+4 +3).
# Merge of v3 into add-judge-model-setting (2026-10-20): 7213 at the merge base, +48 +112.
# +52 (2026-10-21, fix-claim-splitter-non-claims): markdown-structure claim splitter cases
# in test_answer_verify.py (34 -> 86 collected). No fastapi needed.
# +63 (2026-10-21, add-answer-stage-progress): stage reporter (7), direct-path stages (12),
# Engine stages on both paths (29) and the streaming answer route (15). 15 need fastapi.
# +3 (2026-10-21, fix/answer-route-diagnostics): the answer route diagnostics cases in
# test_web_documents.py (2) and test_web_answer_stream.py (1). All 3 need fastapi.
# +2 (2026-10-22, OMRS rename): the no-old-identity guard. No fastapi needed. The rename
# itself adds and removes no test (7491 -> 7493).
# +9 (2026-10-23, chat folder order): migration 6 (1), the repository reorder cases (6)
# and the reorder routes in test_web_chats.py (2). The 2 route cases need fastapi.
# +245 (2026-10-23, add-chat-reasoning-and-usage): 243 new cases (reasoning settings 50,
# provider levels and reply readers 109, answer ledger 15, live reasoning update 3,
# connection extra 1, reasoning and credit routes 65), plus 2 the pin already lacked
# before the change (base measured 7504 against 7502). The 65 route cases need fastapi.
# +58 (2026-10-24, install-integrations-from-the-app): install environment (27), install
# job (10), install routes (20) and the power busy check for a running install (1).
# The 31 job, route and power cases need fastapi (measured 7798, pin 7805).
# +8 (2026-10-24, harden-integration-installs): install environment (3), install job (3)
# and install routes (2). The 5 job and route cases need fastapi (measured 7806, pin 7813).
# +87 (2026-10-24, edit-settings-from-configuration-page): editable keys (39), configuration
# rows (17) and the configuration save route (31). The 48 row and save cases need fastapi
# (measured 7893, pin 7900).
# +5 (2026-10-24, magika lookup next to the running Python): test_magika_binary_lookup.py.
# +1 (2026-10-24, PyTorch size caution): test_web_integration_install_routes.py.
# +6 (2026-10-24, base entries and torch installable): base checks in
# test_web_integration_install_environment.py (+7, one excluded-extra case dropped).
# +94 (2026-10-24, uninstall-integrations-from-the-app): test_web_integration_uninstall_plan.py
# (60, no fastapi), test_web_extras_modularity.py (7), test_web_integration_uninstall_routes.py
# (23) and test_web_integration_install_job.py (4) (see _WEB_EXTRA_CASES below).
# +22 (2026-10-24, uninstall design follow-up): test_web_integration_uninstall_plan.py
# (+21 net, no fastapi: gated edges and provider roles; 5 cases replaced) and
# test_web_integration_uninstall_routes.py (1).
# +16 (2026-10-24, folder guides): four new folders in test_agent_guides.py (4 cases each).
# +14 (2026-10-24, check-saved-profiles-before-uninstall):
# test_web_integration_uninstall_profiles.py (12, no fastapi) and
# test_web_integration_uninstall_routes.py (2).
# +14 (2026-10-24, speed-up-fast-test-suite): test_settings_factory_defaults.py (3),
# test_metadata_llm_guard.py (5) and test_tripwire_junit_report.py (6). No fastapi needed.
# +305 (2026-10-25, experiment-format-v1): test_experiment_records_*.py (258),
# test_cli_experiments.py (19), test_experiment_skill_drift.py (14),
# test_experiments_guide_links.py (9), test_experiment_run_record_lib.py (4) and
# one new contract in test_contract_coverage.py. No fastapi needed. The 13 schema
# parity cases need jsonschema, which mcp installs.
# +146 (2026-10-25, experiments-in-web-workspace): test_workspace_experiment_*.py (39, no
# fastapi) and test_web_experiment_*.py plus test_web_notebooks.py (107, need fastapi).
# +3 (2026-10-25, verification fixes): index-failure cases in test_web_experiment_create.py
# (need fastapi; one skips as root).
# +5 (2026-10-25, LanceDB exit crash, TDR-040): test_lance_child_helper.py (5).
# No fastapi needed.
# +151 (2026-10-26, open-experiment-in-marimo): test_plugin_*.py (57),
# test_workspace_experiment_editor*.py (59), test_process_launcher_editor.py (2),
# test_experiment_derived_files_ignored.py (4); no fastapi. test_web_experiment_editor.py
# (25) and test_notebooks_guide.py (4) need fastapi.
# +1 (2026-10-26, live-check fix): the no-dotenv-file case in test_plugin_editor.py.
# +3 (2026-10-26, verify fixes): test_web_experiment_editor_reasons.py (2) and one
# failed-launch case in test_web_experiment_editor.py (1); all need fastapi.
# +19 (2026-10-25, upgrade-lancedb-0-40, by test-ID diff): test_lance_filter_value_classes.py
# (17), test_lance_child_helper.py (+2: 3 new, 1 replaced) and test_lance_filter_security.py
# (0: 7 new, 7 Decimal/NaN/naive-datetime cases removed). No fastapi needed.
# +76 (2026-10-26, install-marimo-from-integrations, by test-ID diff, none removed):
# test_web_tool_environment.py (29, no fastapi); 47 need fastapi (see _WEB_EXTRA_CASES).
# +1 (2026-10-26, PR #132 review): the unreadable-receipt case in test_web_tool_environment.py.
# +70 (2026-10-26, edit-experiment-files-in-library, by test-ID diff): 71 new, 1 renamed
# in test_experiment_derived_files_ignored.py; 20 need fastapi (see _WEB_EXTRA_CASES).
# +84 (2026-10-27, reproducible-experiment-runtime, by test-ID diff, none removed):
# purpose, runtime block, publication check, llama.cpp check, run-record runtime (79);
# 5 need fastapi (see _WEB_EXTRA_CASES).
# +56 (2026-10-28, pdf-inspector-page-provenance, by test-ID diff): 64 new, 8 replaced
# (5 renamed full-scan cases, 3 old no-page pins). No fastapi needed.
# +85 (2026-10-28, integrations-show-runtime-components, by test-ID diff): 92 new,
# 7 removed (2 single-OCR-client pins, 1 read-only pin, 3 explicit worker-command
# cases and 1 renamed body case, design D7). 6 need fastapi (see _WEB_EXTRA_CASES).
# +3 (2026-10-28, PR #137 review): ~user folder, unreadable engines folder, loop thread.
# +3 (2026-10-28, llama.cpp embedder keeps line breaks, by test-ID diff, none removed):
# test_llamacpp_embed_keeps_newlines.py. No fastapi needed.
# +2 (2026-10-29, startup log names the active backend's model, by test-ID diff,
# none removed): test_compose.py. No fastapi needed.
# +4 (2026-10-29, --json output stays JSON only, by test-ID diff, none removed):
# test_cli_json_output_clean.py. No fastapi needed.
# +10 (2026-10-29, page labels of merged results, by test-ID diff, none removed):
# test_merged_page_labels.py (9) and test_cli.py (1). No fastapi needed.
# +339 (2026-10-29, add-model-search-and-download, by test-ID diff, none removed):
# model_sources (100), huggingface models, downloads and download_files (93),
# ollama_pull (25), descriptors and llamacpp rules (3), model_download_job (36)
# and web_model_downloads (82). The last 118 need fastapi (see _WEB_EXTRA_CASES).
# +2 (2026-10-29, review issues, by test-ID diff, 1 renamed): a given-revision read
# (no fastapi) and a start at the listed revision (needs fastapi).
# +3 (2026-10-29, Xet stall fix, by test-ID diff, none removed): download_files (2,
# no fastapi) and model_download_job (1, needs fastapi).
# +1 (2026-10-29, Xet progress from network bytes, by test-ID diff, 1 renamed):
# download_files network cap case. No fastapi needed.
# +71 (2026-10-29, separate-local-chat-and-classification, by test-ID diff, 85 added,
# 14 removed or replaced): roles, view, settings file, resolver, retired server model,
# judge, runtime list and descriptors (48, no fastapi); chat settings, chat test list,
# configuration save, connections and llama.cpp server routes (23, need fastapi).
# +225 (2026-11-01, managed-llamacpp-runtimes, by test-ID diff, 283 added, 58 removed):
# runtime package, fixtures, manifest runtime block, OCR host, settings and retired
# idle sleep (243 added, 51 removed, no fastapi: includes the 38 old lifecycle cases);
# lifecycle (14), shared Chat server (3), runtimes routes (14) and llama.cpp server
# routes (+9 -7) need fastapi (+33, see _WEB_EXTRA_CASES).
# +1 (2026-11-01, PR 160 macOS fix): test_llamacpp_fixtures.py gets a no-reverse-DNS case.
# No fastapi needed.
# +27 (2026-11-02, skip-blank-pages-before-worker, by test-ID diff, 27 added, 0
# removed): test_blank_pages.py (16), test_page_merge.py (3), test_page_unit_seam.py
# (4), test_ocr_identity_reingestion.py (4). No fastapi needed.
# +2 (2026-11-02, same change, PR review): test_blank_pages.py gains the two
# safe-failure guard tests (undecodable payload, unscoreable page). No fastapi.
# +1 (2026-11-02, same change, PR review): the one-pixel hairline limit pin.
# -36 (2026-11-03, page-routing-default, by test-ID diff, 112 removed, 76 added):
# the document unit, its gate and the three removed settings go; page-only tests,
# runtime-panic guards and removed-key refusals arrive. 3 of the net need fastapi
# (test_web_document_reading.py, -4 +7, see _WEB_EXTRA_CASES).
# +6 (2026-11-03, PR 163 review follow-ups, by test-ID diff, 6 added, 0 removed):
# EffectiveSettings unit check (3), identity after tier off (1), protocol-aware
# route choice (2). No fastapi needed.
# +1 (2026-11-03, same PR, review): the protocol warning names both routes.
# +9 (2026-11-03, fix-merged-chunk-maths-join, by test-ID diff, 9 added, 0 removed):
# test_merged_maths_join.py. No fastapi needed.
# +2 (2026-11-03, same change, review): fence lines that end in a space.
# +1 (2026-11-03, render-maths-in-web-workspace): no maths catalogue entry. No fastapi.
# +230 (2026-11-03, ordered-reader-and-ocr-lists, by executed count: a fresh
# worktree without the historical ground truth ran 9980 against 9750 before, web
# extra installed): the reading-list settings, reader chain, reader identity, OCR
# route list, read-step lists, PDF readers block and uninstall list tests arrive;
# the document-reading tests are rewritten for the five-key shape.
# +1 (2026-11-03, same PR): PDF readers sort by host list position.
# +73 (2026-11-04, non-latin-script-routing, by test-ID diff, 73 added, 0 removed):
# setting (19), detector (15), routing (24), identity (15). No fastapi needed.
# +10 (2026-11-04, same change, task 3.1, by test-ID diff, 10 added, 0 removed):
# Read document step option, identity, routing and fingerprint. No fastapi needed.
# +4 (2026-11-04, same change, PR 167 review, by test-ID diff, 4 added, 0 removed):
# local fallback for direct non-Latin pages the engine cannot read. No fastapi.
# +45 (2026-11-04, local-ocr-backends task 4.2, by test-ID diff, 45 added, 0 removed):
# test_experiment_46_local_ocr_backends.py. No fastapi needed.
# +31 (2026-11-04, local-ocr-backends group 1, by test-ID diff, 31 added, 0 removed):
# digest pins (6), key-list pins (7), page-routing golden snapshots (18). The
# catalogue row pin needs fastapi (see _WEB_EXTRA_CASES).
# +50 (2026-11-04, same change, group 2 and task 6.1, by test-ID diff, 50 added, 0
# removed): part descriptors (22), registry helper (21), descriptor pins (2), runtimes
# follow the engine list (5). No fastapi needed.
# +36 (2026-11-04, same change, group 3, by test-ID diff, 36 added, 0 removed): page
# rule pipeline (13), built-in rules (20), rule descriptor pins (2) and the contract
# coverage case for the new page_rules package (1). No fastapi needed.
# +82 (2026-11-04, same change, group 4, by test-ID diff, 82 added, 0 removed): local
# OCR backends (18), chain (19), output script (7), producers (6), backend list
# setting (11), cut override (9), backend identity (9), backend pins (2) and the
# contract coverage case for the local_ocr package (1). No fastapi needed.
# +117 (2026-11-04, same change, groups 5 and 6, by test-ID diff, 117 added, 0 removed):
# discovery (14), compose discovery (6), part options (22), backend list setting (13),
# discovered names in rules (5), single source (19), drift (10), health (18), catalogue
# (6), integrations route (1) and Settings save (3). The last 10 need fastapi (see
# _WEB_EXTRA_CASES).
# +19 (2026-11-04, same change, group 7, by test-ID diff, 19 added, 0 removed): Indra
# backend with a fake indra_ocr (17) and the one-part check (2). No fastapi needed.
# +4 (2026-11-04, same change, group 8 review, by test-ID diff, 4 added, 0 removed):
# registry-names audit of the local OCR backend and page rule blocks (2) and the Read
# step host facts for ocr_local_backends (2). No fastapi needed.
# +24 (2026-11-04, same change, follow-up fixes, by test-ID diff, 24 added, 0 removed):
# external rule hooks guarded (6), compose siblings discover (6), local backend identity
# resolved once per operation (4) and per graph run (3), discovered backends offered (5).
# No fastapi needed.
# +31 (2026-11-04, same change, PR 168 review fixes, by test-ID diff, 31 added, 0
# removed): external rule guards (13), broken named parts (6), Indra identity (5),
# clean health reasons (4), PP-OCRv6 probe only when listed (2) and the discovered
# part name in the contract (1, needs fastapi, see _WEB_EXTRA_CASES).
# +364 (2026-11-05, document-reading-routers, by test-ID diff against 2e877109, 366
# added, 2 removed): page-rule add hook (27), document_router rule, identity and
# one-part pins (56), page renderers (13), settings maps (74), decision models (111),
# judge wiring (7), decision runtime (6), Read step router (18), health and order
# pins (6), contract coverage (2) and router and decision model routes (46, need
# fastapi, see _WEB_EXTRA_CASES). Removed: two renamed built-in order cases.
# +16 (2026-11-05, same change, review fixes, by test-ID diff, 16 added, 0 removed):
# router runnable identity (9), decision check cache and locks (5) and unknown step
# router admission (2). No fastapi needed.
# +19 (2026-11-05, same change, second review fixes, by test-ID diff, 19 added, 0
# removed): fixed key reaches the router (3), malformed probe reply (3), failed read
# identity (7) and router stops and check errors (6). No fastapi needed.
# +1 (2026-11-05, same change, PR 169 CodeRabbit): the router check runs off the
# event loop. No fastapi needed.
# +108 (2026-11-05, dots-mocr-llamacpp-backend rebased on v3 and cut over, by test-ID
# diff against origin/v3 8f2acf3b, 118 added, 11 removed): the llama.cpp engine suites
# tests/test_ocr_dots_llamacpp_*.py (engine 32, fetch 14, host 3, manifest 18, parity 25,
# smoke 23), the new dots-mocr identity case, the no-PyTorch engine-lock case and the
# runtime-engine route-line case. Removed: 10 PyTorch engine cases (patches, code hash,
# PyTorch fetch, offline variables, identity) and the PyTorch lock case; the 11th, the
# real-model patch case, always skipped. No fastapi needed. The sandbox case needs macOS
# (below).
# +1 (2026-11-05, dots-mocr-llamacpp-backend, PR 172 review): an unclosed IPv6
# bracket in the runtime address is refused by name. No fastapi needed.
# +19 (2026-11-05, same change, PR 172 CodeRabbit review, by test-ID diff, 19 added,
# 0 removed): smoke harness checks (10), unrounded Dice (1), malformed chat
# completions (7) and the tar data filter (1). No fastapi needed.
# +9 (2026-11-05, fix-local-ocr-library-paths, issue 175, by test-ID diff, 9 added, 0
# removed): tests/unit/test_local_ocr_library_paths.py. No fastapi needed.
# +6 (2026-11-05, fix-managed-chat-classification, by test-ID diff, 6 added, 0 removed):
# test_llamacpp_runtime_clients.py (4), test_web_runtimes.py (1), test_compose_llamacpp_view.py (1).
# +2 (2026-11-05, fix-flaky-idle-stop-test, by test-ID diff, 2 added, 0 removed):
# test_llamacpp_runtime_locks_leave.py, close unlock (2). No fastapi needed.
# +7 (2026-11-05, fix-llamacpp-chat-endpoint, by test-ID diff, 7 added, 0 removed):
# tests/unit/test_llamacpp_chat_endpoint.py. No fastapi needed.
# +95 (2026-11-06, local-ocr-per-backend-cuts, by test-ID diff against v3 ba4a4795,
# 133 added, 38 removed): cuts setting (36), retired key (5), route cuts (22, need
# fastapi), Read step cuts (18), identity (17 + 7 re-ingest) and chain, Indra,
# script routing and pin cases. Removed: the old override (9), output_script (7)
# and replaced identity, chain and tier cases.
# +36 (2026-11-06, cuts-follow-ups, by test-ID diff against v3 4bf0c206, 36 added,
# 0 removed): example cut from the descriptor (4), retired key takes its comment (13)
# and the experiment operator option and warning (19). No fastapi needed.
# +703 (2026-11-06, one-llamacpp-router, by test-ID diff against v3 591e89af, 884 added,
# 181 removed): router settings, model list and presets, roles, fake router, runtime
# manager, locks, reload, crash restart, provisioning, install CLI, request-time refusal,
# live router maps, problems and web routes. Removed: per-role servers and their routes.
# +36 (2026-11-06, same change, by test-ID diff, 41 added, 5 replaced): first start
# waits for downloads (13), downloads-needed route (15), other-process holders (3).
# +8 (2026-11-06, same change): a failed download asks once per Start (needs fastapi).
# +23 (2026-11-07, PR 185 review fixes, by test-ID diff against f56e209c, 23 added,
# 0 removed): failed load, no re-ask, lock order, held reload, second crash, hashes.
# +43 (2026-11-07, page-routing-panel, by test-ID diff, 43 added, 0 removed): skip-blank
# setting (11), rule switch (4), identity (8), step option (9), API (5, needs fastapi),
# pypdfium2 install (4, needs fastapi), drift (1), single source (1).
# +393 (2026-11-09, pre-exp35-harness-and-answer-fixes, by test-ID diff against v3
# 28e875b7, 393 added, 0 removed): answer sampling and allowed hosts (206, 37 need
# fastapi), shared experiment harness (85), login item and router races (10, 1 needs
# fastapi), claim-judge strategies and Studio picker (87, 8 need fastapi), splitter
# reuse (5).
# +3 (2026-11-09, same change, review fixes): CLI host refusal (2), event-loop check (1).
# Net +4 (2026-11-09, ingest-per-file-overhead-reduction, by collect diff): the new
# test_magika_api_label_equality.py adds 6 (label equality, process cache, concurrent
# cold cache, symlink walk, empty dir, identify failure) and the Magika Python API
# rework removes 2 moot JSONL tests from parser_boundaries.
# +4 (2026-11-09, onnx-pod-thread-cap, by test-ID diff): CPU affinity ceiling and fallback.
# +4 (2026-11-09, post-merge review fixes): graph models built off the loop (2),
# Generation builds each lazy resource once (2).
# +1 (2026-11-09, drift found while pinning): one base case added without a pin
# bump after the CPU-affinity denial fix (a6ffbc39).
# +1 (2026-11-09, issue 204): judge-refused verification reports ran=False.
# +151 (2026-11-10, exp35 shared harness, by test-ID diff): 11 new files (150)
# and one router_env case. No fastapi needed.
# +3 (2026-11-10, reranker ONNX thread cap): test_reranker_thread_cap.py.
# +1 (2026-11-10, PR 205 review): a corpus sample without --limit is a smoke run.
# +1 (2026-11-10, smoke run): determinism exit fails only on retrieval.
# +2 (2026-11-11, FreshStack gold guard): missing gold files stop the run (2 cases).
# +3 (2026-11-11, answer query limit 16384): pasted-post queries 6185 and 13586 pass (2),
# HTTP answer body limit (1, needs fastapi).
# +1 (2026-11-11, PR 207 review): a failed GLM-5.3 call stops the judge stage
# (test_experiment35_stages.py).
# +1 (2026-11-11, PR 207 review): chat turn question limit 16384 (test_web_chats.py, fastapi).
# +3 (2026-11-11, PR 207): long question plus long draft fits a synthesis round
# (test_synthesis_long_query.py).
# +792 (2026-11-17, Exp 35 harness rebuild and app fixes (+793 tests), by test-ID
# diff against v3 2c8fb731, 862 added, 69 removed): one new case in
# test_native_sparse_prepare_at_ingest.py skips without the chroma extra. No fastapi.
# +53 (2026-11-17, Exp 35 review fixes (+53 tests), by test-ID diff against e38446a1,
# 56 added, 3 removed): every new case runs without the chroma extra. No fastapi.
# +5 (2026-11-17, returned-model record and smoke-join guard, by test-ID diff
# against cbc43952, 6 added, 1 removed): no new case needs chroma or fastapi.
# +1 (2026-11-17, score35 exit 2 on a missing data folder, by test-ID diff
# against 6b32cc39, 1 added, 0 removed): needs no extra.
# +8 (2026-11-17, PR 211 round 2 fixes and select35 command, by test-ID diff
# against a3864727, 8 added, 0 removed): no new case needs chroma or fastapi.
# +11 (2026-11-17, fixes for issues 213 to 220, by test-ID diff against
# 7c421f45, 11 added, 0 removed): no new case needs chroma or fastapi.
# +8 (2026-11-17, backend-owned reranker runtime status for issue 215, by
# test-ID diff against 230cff39, 8 added, 0 removed): no new case needs an extra.
# +2 (2026-11-18, reranker check reads both router model-list layouts, by
# test-ID diff against 0e3aec38, 2 added, 0 removed). The model_list.py case of
# test_llamacpp_server_lifecycle.py needs fastapi: see _WEB_EXTRA_CASES.
# +4 (2026-11-18, PR 222 review): malformed /models replies give unknown
# (test_runtime_components_reranker.py, 4 cases): needs no extra (floors CI ran it).
# +6 (2026-11-18, PR 222 Codecov patch): test_llamacpp_model_list.py, which
# imports only the integration module: needs no extra.
# +84 (2026-11-23, Exp 35 harness gaps, by test-ID diff against v3 9539f30c,
# 84 added, 0 removed): no extra needed; one case needs the cached tokenizer.
# +1 (2026-11-23, factorial35 keeps dropped family rows in Holm at p = 1): no extra.
# +4 (2026-11-23, Exp 35 answer host pin and P10 values in test_experiment35_arms.py): no extra.
# +5 -1 (2026-11-23, PR 223 review, by test-ID diff against HEAD): 5 regression cases
# (bounds, contamination, refusals classify x2, searchcost), and the two-process ingest case
# in test_experiment35_layout.py moves to slow because it boots subprocesses.
# +11 -2 (2026-11-23, Exp 35 classifier gate amendment, by test-ID diff against HEAD):
# precision mark and Wilson interval cases and the reasoning-none source guard added to
# test_experiment35_refusals.py; the two smoke-folder cases are replaced.
# +15 (2026-11-23, Exp 35 labelling page redesign, by test-ID diff): the new file
# test_experiment35_labelpage.py holds 15 cases; no case removed or renamed.
# +13 (2026-11-23, Exp 35 labelling page rebuilt on the Exp 34 review layout, by
# test-ID diff): 21 cases added, 8 removed or renamed (labelpage 18/7, refusals 3/1).
# +2 (2026-11-23, label page choice colours and labelled-card pill): needs no extra.
# +1 (2026-11-23, sticky judge column on the label page): needs no extra.
# +1 (2026-11-23, resizable and expandable answer and passage boxes): needs no extra.
# +1 (2026-11-23, Noted pill on the label page card header): needs no extra.
# +11 (2026-11-23, Instructions panel and bar button on the label page, by test-ID diff):
# 11 cases added, none removed (labelpage 31 to 42).
# +32 (2026-11-23, Exp 35 pre-freeze prep, by test-ID diff against HEAD): guideline
# files 21, plan pins 9, FreshStack manifest 1, token-aware chunking guard 1; none removed.
# +154 (2026-11-23, Exp 35 test pod prep, by test-ID diff against HEAD d3f8c992): 160 added
# (pod chain, stages, launch, setup, create, Mac watcher, reranker check, context host, idle
# repro, live router session, FreshStack repeats and hash pins, plan pins); 6 removed or renamed.
# +14 (2026-11-24, BM25 matches Anserini/Pyserini, a4e304a0): new file
# test_bm25_reference_parity.py, 10 added (not 9), 0 removed. 3 need rank_bm25:
# _HYBRID_EXTRA_CASES. The other 4 of the +14 were not itemised (PR 224 review).
# +8 (2026-11-24, BM25 calibration, aac6d933): new file test_bm25_calibration35.py, 8.
# +1 (2026-11-24, router_env capital quant tag, 3e13171c): 1 in test_experiment_lib_router_env.
# +5 (2026-11-24, Exp 35 reranker, seed, tokenizer and GLM pins, by test-ID diff against
# HEAD 5ad9e65a): 5 plan-pin cases added; 2 test_pod_setup35 cases renamed, 0 removed.
# +1 (2026-11-24, pdf-inspector OCR deadlock, by test-ID diff against HEAD 7fce7080):
# test_pp_ocrv6_reads_one_page_per_library_call added; 0 removed or renamed.
# +2 (2026-11-24, one-slot reranker pins and kept llama.cpp error text, by test-ID diff
# against HEAD 0bebdb1d): 1 plan-pin case, 1 reranker case added; 0 removed or renamed.
# +5 (2026-11-24, LanceDB fragment compaction, by test-ID diff against HEAD eb70e807):
# new file test_lancedb_compaction.py, 5 added, 0 removed or renamed; no extra needed.
# +2 (2026-11-24, Exp 35 ingest version cleanup, by test-ID diff against HEAD eb70e807):
# new file test_experiment35_ingest_versions.py, 2 added, 0 removed or renamed; no extra.
# +2 (2026-11-24, Exp 35 closed-book Ragas and claim-kinds fixes, by test-ID diff against
# HEAD bcd11389): test_the_judge_side_files_beside_the_verdicts_are_not_read and
# test_an_answer_without_passages_skips_the_three_passage_metrics; 0 removed. CI: +2 on all jobs.
# +23 (2026-11-24, Exp 35 fix check session through the chain, by test-ID diff against HEAD
# 6b6e8ede): new files test_verify35.py (6), test_verify_session_stages.py (6) and
# test_mac_watch35_verify.py (5); 6 test_session_stages.py cases now run as [test] and
# [verify] (6 renamed, 6 added); 0 removed. No extra needed.
# +1 (2026-11-24, G2 rebuild check in the fix check session, by test-ID diff against HEAD
# 17e9988f): test_verify_rebuilds_the_c1024_freshstack_index_and_compares_both_after_the_rate
# added; 0 removed or renamed. No extra needed.
# +9 (2026-11-24, work-disk check in pod setup, by test-ID diff against HEAD 6cd82f9c):
# test_the_disk_check_refuses_a_network_file_system (9 cases) added; 0 removed. No extra.
# +1 (2026-11-24, unpack copies the seal record, by test-ID diff against HEAD 3fdd151f):
# test_unpack_also_copies_the_seal_environment_the_answer_stages_read added. No extra.
# +43 (2026-11-24, Exp 35 P2 session prep, by test-ID diff against HEAD 02fbdd38): new
# files test_runpod_ssh35.py (22), test_mac_watch35_p2.py (7), test_p2_session_stages.py (7);
# 6 test_session_stages.py cases also run as [p2]; 1 chain tarball case. 0 removed. No extra.
# +9 (2026-11-24, Exp 35 classifier re-gate, by test-ID diff against HEAD afdb0d4e): new
# file test_experiment35_refusals_exclude.py (4); test_experiment35_plan_pins.py (2),
# test_experiment35_guidelines.py (1), test_p2_session_stages.py (2). 0 removed. No extra.
# +1 (2026-11-24, re-gate source widened, by test-ID diff against HEAD 60f2404f):
# test_a_repeated_folder_adds_a_second_source_for_one_dataset added. No extra.
# +3 (2026-11-24, classifier gate 2 fail fix, by test-ID diff against HEAD 0868c308):
# test_the_classifier_and_the_labeller_follow_the_three_gate2_fail_rules (guidelines),
# test_the_gate2_errors_are_worked_examples_with_the_owner_labels and
# test_the_third_gate_sample_has_its_own_seed_and_a_preregistration_row (plan pins).
# 0 removed or renamed. No extra.
# +2 (2026-11-25, compaction leaves full fragments alone, by test-ID diff against HEAD
# 19bb9968): test_compaction_leaves_full_fragments_and_results_alone and
# test_full_fragments_do_not_trigger_compaction (test_lancedb_compaction.py). 0 removed.
# +7 (2026-11-25, source-field scalar index, by test-ID diff against HEAD 2a86db11):
# new file test_lancedb_source_index.py (7). 0 removed or renamed. No extra.
# +6 (2026-11-25, stale-row scan reads only the attempt, by test-ID diff against HEAD
# 9d111476): test_the_stale_row_scan_reads_no_vectors_text_or_whole_metadata and five
# test_field_read_* cases in test_vectordb_contract.py (four lancedb, one default).
# 4 chroma cases skip without the extra. 0 removed or renamed. No extra.
# +11 (2026-11-25, Exp 35 OCR off and answer output cap, by test-ID diff against HEAD
# 541fbdc8): test_every_setup_writes_the_ocr_fallback_off (3 cases) and
# test_a_plan_without_the_ocr_pin_is_refused_by_key (arms), the OCR_FALLBACK_ENABLED case
# of test_an_environment_override_stops_before_any_call_and_names_the_setting (run_arms),
# test_the_plan_pins_the_ocr_fallback_off_and_the_real_setups_write_it (plan pins), and
# new file test_experiment35_output_cap.py (5). 0 removed or renamed. No extra.
# +8 (2026-11-25, PR 224 review fixes, by test-ID diff against HEAD 0c03f689): one case
# each in test_bm25_calibration35, test_pod_test_session_script,
# test_experiment35_idle_repro, test_experiment35_refusals_exclude, test_lancedb_compaction
# and test_lancedb_source_index, and two in test_mac_watch35. 0 removed or renamed.
# +25 (2026-11-25, PR 224 follow-up, by test-ID diff against HEAD ee0b8d6c): four cases of
# test_a_full_fragment_counts_once_over_10_percent_of_its_rows_are_deleted
# (test_lancedb_compaction), six of test_an_extra_input_named_like_a_generated_input_is_refused
# (test_mac_watch35_verify) and new file test_mac_watch35_stop.py (15). 0 removed or renamed.
# +3 (2026-11-25, Exp 35 freeze prep, by test-ID diff against HEAD 7d25cd14): new file
# test_experiment35_halves_pin.py (3). 0 removed or renamed.
# +1 (2026-11-25, Exp 35 budget A8 and P14, by test-ID diff against HEAD 07f124c9):
# test_evidence_recall_20k_has_the_tolerance_of_the_other_four_metrics (plan pins).
# 0 removed or renamed. No extra.
# +31 (2026-11-26, Exp 35 A13, RDY 16.3 and 16.4, by test-ID diff against HEAD ddfc0237):
# new files test_ingestion_file_type_routing.py (6) and test_experiment35_alphandcg.py (8);
# test_experiment35_arms (4), test_experiment35_unjudged (5),
# test_experiment35_report_tables (3), test_experiment35_stages (2),
# test_experiment35_plan_pins (1), test_experiment35_run_arms (1, the
# INGESTION__FILE_TYPE_ROUTING override case) and test_experiment35_scoring (1).
# 0 removed or renamed. No extra.
# +41 (2026-11-26, Exp 35 readiness-review fixes, by test-ID diff against HEAD 3abb78bb):
# 48 added: new files test_experiment35_analyse (6), _kindgate (12), _osf (4) and
# _report_extra (6); test_experiment35_rebuild (7), _determinism (6), _join_scores (2),
# _report_tables (2), _factorial (1), _labels (1) and _wiring (1). 7 removed or renamed:
# 5 in _determinism (G1 per run, no join), test_sesoi_and_mde_lines_per_row and the
# determinism-without-a-join case of _wiring. No extra.
# +28 (2026-11-26, Exp 35 freeze check, by test-ID diff against HEAD 0cf9b6c9): 29 added:
# new file prefreeze/test_freeze_check_stages (10); prefreeze/test_verify35 (7),
# prefreeze/test_session_stages (6, the freeze file in the shared checks) and
# test_experiment35_lengthcheck (6, the gate-3 guard). 1 renamed:
# test_pool_leaves_out_refusal_claims. No extra.
# +8 (2026-11-26, PR 227 review fixes, by test-ID diff against HEAD 85fde035): 8 added:
# test_experiment35_analyse (2), _kindgate (2), _lengthcheck (2), _determinism (1) and
# _rebuild (1). None removed or renamed. No extra.
# +2 (2026-11-26, empty claim-kinds file, by test-ID diff against HEAD 3f2c4a58): 2 added:
# test_experiment35_claimstage (1) and _kindgate (1). None removed or renamed. No extra.
# +18 (2026-11-26, Exp 35 Z.ai endpoint, claim-kind recheck and A16, by test-ID diff
# against HEAD dd890e82): 19 added: new files test_experiment35_zai_endpoint (7),
# prefreeze/test_mac_watch35_zai (5) and prefreeze/test_kinds_recheck35 (3);
# prefreeze/test_freeze_check_stages (1), _launch35_script (1), _run_glm_chat (1) and
# _pod_test_session_script (1, the base URL case). 1 renamed: the GLM values test of
# test_run_glm_chat; its new ID is one of the 19 and its old ID went, so net +18. No extra.
# +1 (2026-11-26, PR 229 review, by test-ID diff against HEAD ca5e655b): 1 added:
# prefreeze/test_kinds_recheck35 (per-kind weights). None removed or renamed. No extra.
# +7 (2026-11-26, freeze-check vram8-search fix, by test-ID diff against HEAD 077413e1): 7
# added: prefreeze/test_freeze_check_stages (1, G2 guard rule) and the 6 BOTH-parametrised
# prefreeze/test_session_stages checks of freeze_rerun_stages.txt. None removed. No extra.
# +101 (2026-11-26, Exp 35 pod disk layout and its review, by test-ID diff against HEAD
# 1d33edd7): 101 added: new files prefreeze/test_pod_stage_tarballs (35), _watch_stages35
# (26), _watch_resume35 (6) and _freeze_layout_stages (5); prefreeze/test_session_stages
# (12: the layout file's 6 BOTH checks and 6 no-/workspace cases), _pod_setup35 (7),
# _launch35_script (6), _create_pod35 (3) and _mac_watch35_stop (1). None removed. No extra.
# +86 (2026-11-27, Exp 35 resume commit check, Mac-away survival and R2 off-site copy, by
# test-ID diff against HEAD f2cc9b7f): 86 added: new files prefreeze/test_offsite35 (19),
# _resume_commit35 (18), _watch_offsite35 (13), _watch_modes35 (12) and _pod_survival35
# (11); prefreeze/test_watch_resume35 (9), _create_pod35 (3), _launch35_script (1).
# None removed or renamed. No extra.
# +22 (2026-11-27, PR 234 review, by test-ID diff against HEAD 14329e4d): 24 added (22 new
# in prefreeze/test_offsite35 (8), _watch_modes35 (7), _watch_offsite35 (5) and
# _resume_commit35 (2); 2 renamed in _mac_watch35, delete -> keep pod), 2 old IDs gone.
# +7 (2026-11-27, PR 234 review: stop only on an ok verdict, by test-ID diff against HEAD
# d97e5d01): 7 added in prefreeze/test_pod_survival35. None removed. No extra.
# +12 (2026-11-27, a signal only detaches the watcher, by test-ID diff against HEAD
# b7d1ff74): 12 added in the new file prefreeze/test_watch_detach35. None removed. No extra.
# +1 (2026-11-27, PR 234 review: an early STOP signal keeps the pod, by test-ID diff against
# HEAD aacf1ae3): 1 added in prefreeze/test_watch_detach35. None removed. No extra.
# +4 (2026-11-27, pod self-stop retries and logs each failure, by test-ID diff against HEAD
# 1482af8a): 4 added in the new file prefreeze/test_pod_stop35. None removed. No extra.
# +22 (2026-11-27, the Mac stops the pod through the API, by test-ID diff against HEAD
# 39c57adf): 22 added in the new file prefreeze/test_watch_podstop35. None removed. No extra.
# +21 (2026-11-27, a kept pod holds then stops; PR 234 review, by test-ID diff against HEAD
# 29102d52): 20 added in the new file prefreeze/test_pod_keephold35 and 1 in
# prefreeze/test_watch_podstop35. None removed. No extra.
# +35 (2026-11-27, A18 gate statistics, pooled H8 and report tables, by test-ID diff against
# HEAD 8d354480): 35 added in the new files test_experiment35_differential (10),
# test_experiment35_pooled (10), test_experiment35_a18_report (12) and
# test_experiment35_gate_reference (3). None removed. No extra.
# +46 (2026-11-27, A18 audit, label page aids and model copy, by test-ID diff against HEAD
# 8d354480): 16 in test_experiment35_audit, 29 in test_experiment35_labelaids and 1 in
# test_experiment35_labels. None removed. No extra.
# +5 (2026-11-27, PR 238 review, by test-ID diff against HEAD 3e357e1d): 9 added, 5 in
# test_experiment35_audit, 3 in test_experiment35_bootstrap and 1 in
# test_experiment35_differential; 4 node cases in test_experiment35_labelaids moved to slow.
# +13 (2026-11-27, task 16.20 and PR 239 review, by test-ID diff against v3 987a21be):
# 9 in test_experiment35_hosted_usage, 2 in test_experiment35_run_arms, 1 in
# test_experiment35_claimstage and 1 in test_experiment35_parallel_answers.
# +1 (2026-11-28, freeze-check finding, by test-ID diff): 1 in test_experiment35_factorial.
# +39 (2026-11-28, Exp 35 audit defects 1 to 7, by test-ID diff against v3 ddd3663a): 23 in
# test_experiment35_report_tables, 7 in _factorial, 3 in _parallel_answers, 2 in
# _refusal_report, 2 in _closedbook_oracle, 1 in _claimstage, 1 in _join_scores. None removed.
# +9 (2026-11-29, Exp 35 pre-freeze fixes and Option C layout, by test-ID diff against v3
# 06a9f6e0): +7 in test_experiment35_audit (Option 1 exact expected binary nDCG), +2 in
# _join_scores, +1 in _correct, +1 in new test_experiment35_judges, +1 in _select, +2 in
# _layout (canonical loader and Option C layout), and -5 in _claimkinds (-6 dead legacy
# claimkinds_stage tests removed, +1 absence test added).
# +49 (2026-12-07, PR 247 Exp 35 Phase 1 launch scripts, shutdown guards, Telegram wrapper):
# +41 in test_main_phase1_stages.py, +6 in test_watch_notify35.py, +1 in
# test_pod_test_session_script.py, +1 in test_pod_stage_tarballs.py.
# +10 (2026-12-08, Exp 35 Phase 1 search timeouts and --stages-local):
# +9 search-timeout assertions and +1 --stages-local test in test_main_phase1_stages.py.
# +1 (2026-12-08, Exp 35 watcher --no-stop): +1 test in test_main_phase1_stages.py.
# +50 (2026-12-10, Exp 35 Phase 2 answer stage files and Telegram milestones):
# +49 tests in test_main_phase2_stages.py, +1 test in test_watch_notify35.py.
# +8 (2026-12-11, Exp 35 JSONL U+2028/U+2029 line-splitting and base commit compat fix):
# +8 tests in test_experiment35_jsonl_and_commit_compat.py.
# +2 (2026-12-11, Exp 35 Ragas 4B embedder registration and A22 commit compat):
# +2 tests in test_experiment35_jsonl_and_commit_compat.py.
_BASE_EXECUTED = 14680
# Re-baselined check-embedding-stamp-before-dimension (2026-10-18): 10 new cases
# (store stamp-first tests and graph embed-step tests). Measured in two clean
# venvs: 5741 with the web extra, 5091 without; the web extra still adds 650.
# Re-baselined at ci-integration-core-web: the sse-starlette shutdown-flag isolation
# module adds 2 executed tests that need no fastapi (5582 -> 5584).
# Re-baselined at add-pdf-reader-step-setting (2026-10-17): the step reader, option
# availability, fingerprint, identity and Engine probe suites add 36 executed tests
# (5584 -> 5620).
# Re-baselined at add-profile-embedding-model (2026-10-18): the provider model
# override, store and retrieval identity, Engine embedder, workspace v4, lock,
# check-model, route and review-fix suites add 118 executed tests (5620 -> 5738).
# Re-baselined at add-web-allow-origin-option: the origin parser suite adds 23
# executed tests that need no fastapi, and the policy, MCP and launch cases add
# 10 that do (5109 -> 5142; see _WEB_EXTRA_CASES below).
# The working-directory .env check adds 2 executed tests (5107 -> 5109).
# Re-baselined at add-run-output-inspection-and-upload-limit: the run artefact
# route, node summary artefacts, the upload-limit setting, routes and launch
# option, and their contract checks add 49 executed tests (5058 -> 5107). 37 of
# them need fastapi, 36 in two new modules (see _WEB_EXTRA_CASES below).
# Re-baselined at redesign-web-workspace (backend tasks 5 to 7): the integration
# catalogue, experiment folders, provider connections and server log routes
# add 165 executed tests (4893 -> 5058). 70 of them are in four new
# fastapi-dependent modules (see _WEB_EXTRA_CASES below).
# Re-baselined at add-mcp-http-transport (2026-10-14): Engine client
# completion and redaction, the MCP factory and context, workspace settings
# and token storage, port selection, and the MCP-over-HTTP gate, end-to-end
# and contract tests add 117 executed tests (4776 -> 4893). Five of them are
# the Chroma Cloud redaction cases of test_mcp_tools.py, which now build an
# Engine with cloud credentials and no longer need the chroma extra: they ran
# as skips before (133 -> 128 skipped).
# Re-baselined after the add-local-web-pipeline-workspace verification gap
# fixes (2026-10-13): provenance, job events, experiment outputs, OCR
# ownership, import-contract, wheel-check and verification-gap tests add 87
# executed tests (4689 -> 4776); skips and deselections are unchanged.
# Re-baselined at add-local-web-pipeline-workspace (2026-10-13): graph
# contracts, runner, domain graph adapters and parity fixtures, workspace
# records and run service, web transport and OpenAPI conformance, plugin
# host, experiment contexts, starter notebook and guide tests add 1274
# executed tests (3415 -> 4689); skips are unchanged and one slow wheel
# test adds a deselection (19 -> 20).
# Re-baselined at repair-modular-core-boundaries (2026-10-13): registry
# dispatch, owning-store metadata, codebase cache-context and accessor-guard
# regressions add 102 executed tests (3313 -> 3415); skips and deselections
# are unchanged.
# Re-baselined at raise-local-ocr-min-confidence-to-0-9 (2026-10-07):
# below-cut, default-agreement and page/document identity cases add 4
# executed tests (3309 -> 3313); skips and deselections are unchanged.
# Re-baselined at modular-ocr-workers-dots-mocr (2026-09-30): the worker
# core, dots-mocr engine, route, maths-page and route-identity suites,
# plus the ported worker-loop and provisioning cases — +166 (3143 -> 3309).
# Re-baselined at the PR #101 review fix (2026-09-28): whitespace-only
# local OCR on an unresolved page keeps native text — +1 (3142 -> 3143).
# Re-baselined at the PR #100 review fix (2026-09-28): an entity-encoded
# query separator in a Markdown link destination — +1 (3141 -> 3142).
# Re-baselined at normaliser version 2 (2026-09-25, Experiment 36): an
# image-only block leaves no placeholder — +1 (3140 -> 3141).
# Re-baselined at the OCR worker per-page fix (2026-09-25, Experiment 34
# A9): page 1 keeps only its own text — +1 (3139 -> 3140).
# Re-baselined at reader-output normalisation (2026-09-25): fixture,
# rule, setting, chunker and index-identity regressions add 44 cases.
# Re-baselined at the LiteParse line join fix (2026-09-24, Experiment 34):
# words on one visual line, a superscript, a column gap, a right-to-left
# step and a kerning split — net +5 (3090 -> 3095).
# Re-baselined at page-level-ocr-routing review fixes (2026-09-18): the
# CodeRabbit pass hardened both protocol twins' ``make_success`` builder
# (8 parametrised cases), the worker failure envelopes' version echo (2),
# the protocol-1.0 page-request gate (1) and the local model identity
# cache scoping (2) — net +13 (3077 -> 3090).
# Re-baselined at page-level-ocr-routing tasks 4.4/4.5c/4.6 (2026-09-18):
# the page unit wired into the reader seam adds 11 cases — only flagged
# pages OCRed, the all-local backend, one-request escalation, the
# per-page attribution degradations, missing worker and missing local
# runtime, post-dispatch failure, the ADR-066 rescue fallback, and the
# document-unit regression (3066 -> 3077).
# Re-baselined at page-level-ocr-routing task 4.3 (2026-09-18): worker
# protocol 1.1 adds 61 cases — the twinned validation module, the pages
# request and pages_markdown response round trips and validation matrix
# on both copies, the minimum-version rule, the fingerprint supported-set
# acceptance, the client pages wire test, and the worker loop's version
# echo and per-page answer (3005 -> 3066).
# Re-baselined at page-level-ocr-routing task 4.2 (2026-09-18): the local OCR
# tier and its post-check escalation add 22 cases — the force-mode tier call
# and its settings mapping, the escalation matrix (empty, whitespace,
# below-cut, missing-confidence, missing-page, hosted, accumulating
# reasons, the injected cut), the resolved model identity probe and its
# cache, and the identity-payload scoping (2983 -> 3005).
# Re-baselined at page-level-ocr-routing (2026-09-18): the routing unit and its
# index-identity scoping add 35 cases — per-page evidence (5), the page merge
# (12), the never-shipped-alias tripwire (6), the unit-scoped exclusion keys and
# their emitted-document guard (9), and the routing-unit settings (3)
# (2948 -> 2983).
# Re-baselined at liteparse-reading-order (2026-09-18): the layout classifier
# adds 7 cases — two-column join order and its multi_column label, a full-width
# running head over two columns, single-column and table pages keeping library
# order, a sidebar failing the balance condition, and content preservation
# (2941 -> 2948).
# Re-baselined at fix-stale-cleanup-batching (2026-09-16): the batched
# stale-deletion regression adds 1 case (2927 -> 2928).
# Re-baselined for the PR-94 CodeRabbit remediation (2026-09-16): four
# new cases — computed-dynamic-import guard, duplicate-path-spelling and
# file-inside-directory smoke validation, and the binary-transition row
# removal regression (2928 -> 2932); the codecov patch follow-up adds the
# binary-cleanup failure-path case (2932 -> 2933).
# Re-baselined at full-page-ocr-evidence (2026-09-17): eight pdf-inspector
# full-scan evidence cases (2933 -> 2941).
# Re-baselined at pin-magika-detection (2026-09-16): the pinned detector
# added 28 regressions (3 base-install/smoke subprocess, 13 parser and
# boundary, 12 smoke-guard and comparison cases), measured 2923 executed
# in this environment (historical ground truth absent: -4; cached Qwen
# tokenizer present: -0). No skips were added or removed.
# Re-baselined 2026-09-15 from 2897 (thread-settings-through-magika-detection):
# the content-type detection fix adds 2 cases — the ingest-level regression
# (injected settings, no process-global default, no extension-routing
# fallback) and the _magika_binary unit pin.
# Re-baselined 2026-09-13 from 2891 (tiered-reader-fallback-chain): the
# liteparse-first fallback chain adds 6 cases — contradiction rescue,
# unavailable/failed-tier hand-over, extraction-only settings, bare
# adapter use without global settings, and the preserved configured
# LiteParse path.
# Re-baselined 2026-09-13 from 2888 (promote-ocr-fallback-defaults):
# two gate-level pins for the promoted packaged defaults
# (test_packaged_defaults_carry_the_promoted_gate,
# test_fully_flagged_text_based_routes_at_packaged_defaults) plus one
# seam-composition pin (test_packaged_default_composes_the_seam).
# Re-baselined 2026-09-13 from 2879 (pdf-reader-extraction-fallback):
# the Sloman guard adds 9 cases — 7 adapter-level contradiction, retry,
# evidence-correction and no-retry cases plus 2 seam-level routing cases
# at the promoted 0.5/0.10 thresholds.
# Re-baselined 2026-09-13 from 2858 (repeat-pdf-routing-study): the
# experiment 29 tooling suite adds 21 cases — collection discovery,
# private-leak refusal, pinned-baseline verification, synthetic routing
# replay, resume safety and the routing-code-clean guard.
# Re-baselined 2026-09-10 from 2774 (repair-fast-suite-regressions): the
# committed exp 26/27 verdict-validity suites add 38 cases (e5240d1) and
# the mixed-PDF threshold-routing regression tests add 4 (9bf4810). Both
# suites are committed and reviewed; the earlier objection to counting
# the routing tests applied only while the patch was unapproved.
# Re-baselined 2026-09-10 from 2816: the consolidation change added 20
# new tests — 6 mixed-PDF routing gate tests, 4 reader dispatch boundary
# tests, 4 unconditional-types identity tests, 3 exp26 verdict validity
# tests (missing file, negative latency, full-precision thresholds) plus
# 1 parametrize case, and 2 exp27 verdict validity tests (missing file,
# negative latency).
# Review amendment adds 22 synthetic cases: 21 summary safety cases and
# one combined-gate precision case. This expected delta requires a local
# tripwire run; it is not a newly measured CI result.
# The improve-rag-input-quality-5 branch added 259 base cases after
# the prior 2515 pin. Nine cases use the optional OpenAI-like adapter
# packages. The conditional adjustment below keeps the tripwire valid
# in either supported dependency set.
# Includes the 31 engine and public API cases added by PR 85,
# the login-watcher installer suite with security-audit, contention-warning,
# ANSI-stripping, different-label replacement (deferred removal + bootout
# probe), exact-path detection, and ExpatError-skip pins; the
# embedding-write-contract validator suite plus the Experiment 14
# harness regressions (validate-embedding-write-contract, ebc934b); the
# stable source/chunk lineage suites (add-stable-source-chunk-lineage);
# the CLI invalid-path regression (fix/cli-delete-invalid-path); the
# embedding norm-guard suite (guard-embedding-normalisation); the
# LanceDB path-component validation, layout-pin, registry honesty, and
# watcher write-lock suites (add-per-collection-persist-dirs); and the
# native sparse capability, FTS adapter lifecycle, locked-version
# contract, sparse-backend registry/composition validation, and hybrid
# native pipeline suites (implement-native-sparse-backend-strategy);
# the seven search-diagnostics MCP/CLI passthrough cases; the seven core and
# four transport orphaned-source visibility cases; plus 13 fast
# retrieval-quality metric, fixture, and baseline-schema cases;
# plus the force-basicConfig sheltering and closed-FileHandler detection
# regressions (fix-test-isolation-mcp-cli-order); plus the
# embedding-text composition, reader text-format, page-provenance, and
# profile-scoped-extension suites
# (fix-embedding-and-structure-fidelity-1).
# Re-baselined at fix-retrieval-freshness-and-context-assembly-2 stage 5:
# the count had drifted behind stages 1-4 (masked by the stage-1 red
# tests failing the subprocess returncode gate first) and now also
# includes the stage-1 red suites, stages 2-4 (durable data version,
# BM25 invalidation, lineage navigation) and the stage-5 context-assembly
# suite (38 cases) plus MCP/CLI expand-window passthrough (3 cases).
# Re-baselined at fix-retrieval-freshness-and-context-assembly-2 stage 7:
# stage 6 (watcher move handling + source-scoped stale selection) added
# four watcher-move cases after the stage-5 baseline was cut.
# Re-baselined for the CI ChromaDB fix: the $and-wrapping fix added
# four duck-typed where-translation cases to the vectordb contract
# suite (2174 -> 2178).
# Re-baselined at add-grounded-answer-synthesis-3: the answering
# capability added the red-first core (15), compose (4), MCP transport
# (16), LM-free search guard (2), OpenAPI conformance (3) and the
# seven-tool discovery rename, plus five CLI transport cases for
# `omrs answer` (net +46; 2178 -> 2224). The slow golden-answer case
# is deselected by the not-slow marker, not skipped.
# The exact skipped count is no longer pinned (see ``_base_suite_counts``): the
# count comes from a parallel run (the fast-suite report or the fallback inner
# run), and a parallel run reports one fewer skip than a serial run. A test that
# stops running still moves the exact executed count, and
# the Chroma skip sources are asserted statically below.
# +2 at modular-ocr-workers-dots-mocr: the real-eq01 detector case and the
# real dots.mocr patch case run only when OMRS_EQ01_PDF or
# OMRS_DOTS_MOCR_MODEL_DIR names a local copy (131 -> 133).
# Four historical-prefix cases need ignored ground truth. New safety
# regressions are synthetic and always run. Preserve both exact counts
# when that optional historical input is absent (as in a fresh checkout).
_HISTORICAL_GT = (
    Path(__file__).resolve().parents[1]
    / "experiments/22-raw-query-qwen4b-baseline-2026-09-07/output/ground-truth.json"
)
if not _HISTORICAL_GT.exists():
    _BASE_EXECUTED -= 4
# The pin counts the real-eq01 case in test_maths_pages.py as a skip. It runs
# when the gitignored Experiment 34 copy (or OMRS_EQ01_PDF) is on disk, as in
# the v3 worktree (2026-10-20).
_EQ01_COPIES = (
    Path(os.environ.get("OMRS_EQ01_PDF", "/nonexistent")),
    Path(__file__).resolve().parents[1]
    / "experiments/34-worker-sample-review-2026-09-19/corpus/eq01.pdf",
)
if any(path.is_file() for path in _EQ01_COPIES):
    _BASE_EXECUTED += 1
# The sandbox-exec case in test_ocr_dots_llamacpp_smoke.py skips off macOS, so a Linux run
# passes one case fewer (dots-mocr-llamacpp-backend, 2026-10-31).
if sys.platform != "darwin" or not shutil.which("sandbox-exec"):
    _BASE_EXECUTED -= 1
# The nine Exp25 installed-adapter cases always run now:
# the OpenAI-like packages moved into the base dependencies (ADR-083), so the
# pin below includes them and there is no conditional adjustment.
# Three model-token chunking cases use a cached Qwen3-Embedding-4B tokenizer
# when it is present in the HuggingFace hub cache. They skip on a clean CI
# runner, so both supported environments keep an exact, documented manifest.
# Measured 2026-09-11 by running the base suite with $HOME pointed at an empty
# dir (tokenizer absent, historical ground truth still present): executed
# dropped 2858 -> 2855, skipped rose 131 -> 134. The prior value of 2 was
# latent — the count assertion was unreachable until the docs-reference gate
# stopped failing the subprocess returncode check first.
# 3 -> 4 (2026-11-23, Exp 35 task 13.5b): the four-dataset Qwen3 token-count
# case in test_experiment35_datasets.py skips without the cached tokenizer.
_CACHED_TOKENIZER_CASES = 4
_HF_CACHE = Path.home() / ".cache" / "huggingface" / "hub"
_has_qwen_tokenizer = bool(
    list(_HF_CACHE.glob("models--Qwen--Qwen3-Embedding-4B/snapshots/*/tokenizer.json"))
)
if not _has_qwen_tokenizer:
    _BASE_EXECUTED -= _CACHED_TOKENIZER_CASES
# Cases that skip without rank_bm25 (the hybrid extra): 3 in test_bm25_reference_parity.py,
# 1 in the Exp 35 prefreeze test_bm25_calibration35.py.
_HYBRID_EXTRA_CASES = 4
if find_spec("rank_bm25") is None:
    _BASE_EXECUTED -= _HYBRID_EXTRA_CASES
# The reference counts assume the optional ``web`` extra (FastAPI) is
# installed, as in the CI ``test`` job. Without it, each web test module
# skips at import through ``pytest.importorskip("fastapi")``: its cases do
# not run, and pytest reports one skip per module, not one per case. The
# floors matrix and the extras jobs install no ``web`` extra.
# Measured 2026-10-13 by hiding fastapi behind an import shim and running
# the 28 fastapi-dependent files with and without it: 344 cases run with
# the extra; without it each of the 28 modules reports one skip.
# Re-measured at add-mcp-http-transport: six new fastapi-dependent modules add 58
# cases (402 with the extra; 34 module skips without it).
# Re-measured at redesign-web-workspace: four new fastapi-dependent modules
# (integrations, experiment folders, connections, logs) add 70 cases (472
# with the extra; 38 module skips without it).
# Re-measured at add-run-output-inspection-and-upload-limit: two new
# fastapi-dependent modules (run artefacts, upload limit) add 36 cases and the
# MCP conformance module adds 1 (509 with the extra; 40 module skips without it).
# Re-measured at add-web-allow-origin-option: new cases in three existing
# fastapi-dependent modules add 10 (519 with the extra; still 40 module skips).
# Re-measured at ci-integration-core-web: CI had not run on integration/core-web,
# so the count drifted unseen while the profiles, pipelines and Studio changes
# landed. The floors job (no web extra) ran 4951 executed tests against 5056
# pinned, so the fastapi-dependent cases are 105 more (624 with the extra).
# Re-measured at add-profile-embedding-model (2026-10-18) in two clean venvs:
# 5731 executed with the web extra, 5081 without, so 26 more (650).
# add-chat-history-and-canvas-view-controls: the 14 chat route cases need fastapi (664).
# Re-measured at the openai_compatible and anthropic providers: 31 route cases (700).
# Re-measured 2026-10-18 on a base install with no web extra (floors, Python 3.12): the provider
# settings routes, Chat settings, llama.cpp server, config folder and key-route cases all need
# fastapi, so 5771 expected vs 5488 run gave 283 more (983).
# Re-measured at add-web-login-item (2026-10-19) from the CI logs of PR #119: the
# test job ran 6590 executed with the web extra and the floors job ran 5587
# without it, so 20 of the 118 new cases need fastapi (1003).
# +7 executed after the PR #119 review (2026-10-19): install and restart race cases and the
# link-renewal retry; 2 of them need fastapi (1005).
# +14 executed after the restart and link-file fixes (2026-10-19): 8 restart cases and 6
# link-file cases; the 6 link-file cases need fastapi (1011).
# -2 (2026-10-19): the two signal tests moved to the slow suite (1009).
# +47 (2026-10-19, add-web-power-menu): every new case except the 7 `omrs web start`
# cases needs fastapi (1056).
# +75 (2026-10-19, move-settings-to-config-file): measured by hiding fastapi behind an
# import shim, 6031 executed without it against 7162 with it (1131).
# +24 (2026-10-20, persistent-web-auth-token): test_web_page_secret.py has a module-level
# importorskip of fastapi (1155).
# +32 (2026-10-20, add-judge-model-setting): test_web_judge_settings.py (29) and three
# cases in test_web_configuration.py and test_web_settings_file.py.
# +33 (2026-10-20, document-reading-settings): test_web_document_reading.py has a module-level
# importorskip of fastapi.
# Merge of v3 into add-judge-model-setting (2026-10-20): 1155 at the merge base, +32 +33 (1220).
# +15 (2026-10-21, add-answer-stage-progress): test_web_answer_stream.py (10) and
# test_web_answer_stream_live.py (5) import fastapi at module level (1235).
# +3 (2026-10-21, fix/answer-route-diagnostics): test_web_documents.py (2) and
# test_web_answer_stream.py (1) import fastapi (1238).
# Re-measured at the OMRS rename (2026-10-22, PR #125): CI had never run on v4 or on the
# local v3 commits it carries, so the count drifted unseen. The floors job (no web extra)
# ran 6229 executed against 6248 pinned. A collect-only count with fastapi hidden gave the
# same total on the base commit and the branch (plus the 2 guard tests), so the 19 cases
# came in with v3 work, not with the rename (1257).
# +2 (2026-10-23, chat folder order): the reorder route cases in test_web_chats.py (1259).
# +65 (2026-10-23, add-chat-reasoning-and-usage): test_web_reasoning_levels.py (21),
# test_web_reasoning_settings.py (28) and test_web_usage_credit.py (16) skip without
# fastapi (1324).
# +31 (2026-10-24, install-integrations-from-the-app): test_web_integration_install_job.py
# (10), test_web_integration_install_routes.py (20) and test_web_power.py (1) (1355).
# +5 (2026-10-24, harden-integration-installs): test_web_integration_install_job.py (3)
# and test_web_integration_install_routes.py (2) (1360).
# +48 (2026-10-24, edit-settings-from-configuration-page): test_web_configuration_rows.py (17)
# and test_web_configuration_save.py (31) (1408).
# +1 (2026-10-24, PyTorch size caution): test_web_integration_install_routes.py (1409).
# +34 (2026-10-24, uninstall-integrations-from-the-app): test_web_extras_modularity.py (7),
# test_web_integration_uninstall_routes.py (23) and test_web_integration_install_job.py (4) (1443).
# +1 (2026-10-24, uninstall design follow-up): the pending restart case in
# test_web_integration_uninstall_routes.py (1444).
# +2 (2026-10-24, check-saved-profiles-before-uninstall): saved-profile route cases (1446).
# +107 (2026-10-25, experiments-in-web-workspace): test_web_experiment_library.py (23),
# test_web_experiment_files.py (26), test_web_notebooks.py (20),
# test_web_experiment_create.py (10), test_web_experiment_library_hardening.py (27)
# and the conformance case (1) (1553). Three permission cases skip as root.
# +3 (2026-10-25, verification fixes): index-failure cases in test_web_experiment_create.py (1556).
# +29 (2026-10-26, open-experiment-in-marimo): test_web_experiment_editor.py (25) and
# test_notebooks_guide.py (4) (1585).
# +3 (2026-10-26, verify fixes): test_web_experiment_editor_reasons.py (2) and one case in
# test_web_experiment_editor.py (1) (1588).
# +47 (2026-10-26, install-marimo-from-integrations): test_web_integration_tools.py (26),
# test_web_install_job_tool.py (9), test_web_plugins_tool_executable.py (7),
# test_notebooks_guide.py (3) and test_web_experiment_editor_tool_job.py (2) (1635).
# +20 (2026-10-26, edit-experiment-files-in-library): test_web_experiment_file_write.py (14)
# and test_web_experiment_files.py (6) (1655).
# +5 (2026-10-27, reproducible-experiment-runtime): test_web_experiment_library_purpose.py (1660).
# +6 (2026-10-28, integrations-show-runtime-components): test_web_integrations_runtime.py.
# +118 (2026-10-29, add-model-search-and-download): test_model_download_job.py (36)
# and test_web_model_downloads.py (82).
# +1 (2026-10-29, review issues): test_web_model_downloads.py (83).
# +1 (2026-10-29, Xet stall fix): test_model_download_job.py (37).
# +19 (2026-10-29, separate-local-chat-and-classification, measured by the floor job,
# which ran 4 of the 23 new route cases without fastapi).
# +33 (2026-11-01, managed-llamacpp-runtimes): test_llamacpp_server_lifecycle.py (14,
# now skips without fastapi), test_web_llamacpp_server_shared.py (3),
# test_web_runtimes.py (14) and test_web_llamacpp_server.py (+9 -7).
# Re-measured from the CI logs of PR #160 (2026-11-01): the test job ran 9733 executed with
# the web extra and the floors job ran 7880 without it, so 15 more managed-llamacpp-runtimes
# cases need fastapi than the 33 first counted (1853).
# +3 (2026-11-03, page-routing-default): test_web_document_reading.py, -4 +7.
# +23 (2026-11-03, ordered-reader-and-ocr-lists, measured by the floor job of PR 166:
# 8099 executed without fastapi against 8122 expected): the PDF readers route,
# list-valued document-reading and configuration-save tests.
# +1 (2026-11-04, local-ocr-backends group 1): the extras catalogue row pin.
# +10 (2026-11-04, same change, group 6): catalogue (6), integrations route (1) and
# Settings save (3).
# +1 (2026-11-04, same change, PR 168 review): the discovered part name in the contract.
# +46 (2026-11-05, document-reading-routers, measured with fastapi blocked):
# test_web_document_routers.py (22), test_web_decision_models.py (20),
# test_web_document_reading.py (3) and test_web_runtimes_decision.py (1).
# +1 (2026-11-05, fix-managed-chat-classification): one case in test_web_runtimes.py.
# +22 (2026-11-06, local-ocr-per-backend-cuts): test_document_reading_cuts.py.
# +106 (2026-11-06, one-llamacpp-router, measured with fastapi blocked): 236 added in
# the router, install, problems, live-map and runtime web routes; 130 removed with the
# per-role llama.cpp server routes.
# +33 (2026-11-06, same change, measured with fastapi blocked): first start and
# downloads-needed route cases.
# +8 (2026-11-06, same change): test_llamacpp_router_download_failure.py.
# +11 (2026-11-07, PR 185 review fixes): failed-state panel and no-re-ask route cases.
# +19 (2026-11-07, correction): the 19 test_keychain.py cases need keyring, which only
# the web extra installs; the router re-pins blocked fastapi alone and missed them.
# 2137 is measured in a real base install at the floors (PR 185 CI).
# +9 (2026-11-07, page-routing-panel): the API (5) and pypdfium2 install (4) cases.
# +46 (2026-11-09, pre-exp35-harness-and-answer-fixes): test_web_sampling_settings.py
# (37), test_web_judge_settings.py (6), test_web_verify_judge_save.py (2) and
# test_llamacpp_router_download_failure.py (1).
# +1 (2026-11-09, same change, review fix): router status during start (fastapi).
# +1 (2026-11-09, post-merge review fixes): clef_flash reports judge sampling
# values as ignored (test_web_judge_settings.py, fastapi).
# +1 (2026-11-11, answer query limit 16384): HTTP answer body boundary
# (test_web_answer_stream.py, fastapi).
# +1 (2026-11-11, PR 207 review): chat turn question limit 16384 (test_web_chats.py).
# +1 (2026-11-18, PR 222): the model_list.py case of the runtime process scan
# (test_llamacpp_server_lifecycle.py, fastapi); floors CI measured 11258.
_WEB_EXTRA_CASES = 2197
if find_spec("fastapi") is None:
    _BASE_EXECUTED -= _WEB_EXTRA_CASES
# test_experiment_stats_d6.py compares the copy with the s-experiment skill
# file. CI runners have no skill folder, so those 2 cases skip there.
_SKILL_STATS_CASES = 2
if not (Path.home() / ".agents/skills/s-experiment/references/stats.py").exists():
    _BASE_EXECUTED -= _SKILL_STATS_CASES
# -m "not slow": existing 14, four quality gates and the profile latency check (2026-10-17)
# +2 (2026-11-01, managed-llamacpp-runtimes): the 60 s request and 20 s lock-order
# cases in test_llamacpp_runtime_lease_busy.py are slow. No fastapi needed.
# +1 (2026-11-06, one-llamacpp-router): the 20 s router lock-order stress case in
# test_llamacpp_router_locks.py is slow. No fastapi needed.
# +4 (2026-11-27, PR 238 review, by test-ID diff against HEAD 3e357e1d): the 4 node
# subprocess cases in test_experiment35_labelaids.py are slow. No fastapi needed.
# +1 (2026-12-11, PR 257 review): the bash subprocess case in
# test_experiment35_jsonl_and_commit_compat.py is slow. No fastapi needed.
_BASE_DESELECTED = 30
# +1 (2026-11-23, PR 223 review): the two-process ingest case in test_experiment35_layout.py.
# +2 (2026-10-19): the two signal tests in test_launch_link.py are slow. That module
# needs fastapi (module-level importorskip), so a run without it never collects them.
if find_spec("fastapi") is not None:
    _BASE_DESELECTED += 2
# plus the golden-answer gate (add-grounded-answer-synthesis-3 task 7.1)
# plus the marimo-manifest wheel check (add-local-web-pipeline-workspace).
_CHROMA_GATED_FILES = frozenset(
    {
        "test_chroma_cloud.py",
        "test_chunk_lineage_navigation.py",
        "test_compose.py",
        "test_embedding_write_contract.py",
        "test_experiment_storage.py",
        "test_hybrid_retrieval.py",
        "test_lancedb_store.py",
        "test_metadata_extractor.py",
        "test_native_sparse_backend.py",
        # 2026-11-17, Exp 35 rebuild: the Chroma prepare case skips without the extra.
        "test_native_sparse_prepare_at_ingest.py",
        "test_vectordb_contract.py",
    }
)


def _scrub_chroma_modules() -> list[str]:
    """Remove chromadb and its submodules from sys.modules; return names."""
    import sys

    names = [name for name in sys.modules if name == "chromadb" or name.startswith("chromadb.")]
    for name in names:
        del sys.modules[name]
    return names


def test_installed_distributions_exclude_chroma() -> None:
    """A base install must contain neither Chroma distribution."""
    installed = {dist.metadata["Name"].lower() for dist in metadata.distributions()}
    for dist in _CHROMA_DISTS:
        assert dist not in installed, f"{dist} is installed in the base environment"


def test_project_requires_keep_chroma_behind_extra_marker() -> None:
    """Built-package metadata must not declare Chroma as unconditional Requires-Dist.

    The wheel-level check (task 1.3) inspects the built artefact directly;
    this tripwire inspects the *installed* distribution metadata, which is
    what a fresh ``pip install omrs`` environment resolves against.
    """
    requires = metadata.requires("omrs") or []
    for req in requires:
        normalised = req.lower().replace("_", "-")
        assert not normalised.startswith("chromadb(") or "extra ==" in req, (
            f"unconditional chromadb requirement: {req}"
        )
        assert not normalised.startswith("llama-index-vector-stores-chroma") or (
            "extra ==" in req
        ), f"unconditional chroma-vector-store requirement: {req}"
    # And the extra-marked entries must exist.
    marked = [r for r in requires if "chromadb" in r.lower() and "extra ==" in r]
    assert marked, "expected a chromadb requirement behind the chroma extra marker"


def test_default_runtime_loads_no_chroma_modules() -> None:
    """Importing the default runtime path must not load any Chroma module."""
    _scrub_chroma_modules()
    import_module("omrs.compose")
    import_module("omrs.core.retrieval")
    import_module("omrs.core.ingestion")

    import sys

    leaked = [name for name in sys.modules if name == "chromadb" or name.startswith("chromadb.")]
    assert not leaked, f"default runtime imported chroma modules: {leaked}"


def test_base_default_search_runs_without_chroma() -> None:
    """A search against an empty default collection returns [] with Chroma absent.

    Exercises the settings → store resolution → dense query path end to
    end (no results expected — the store is empty), proving the base
    install's default path is functional without the chroma extra.
    """
    _scrub_chroma_modules()
    from omrs.core.retrieval import search

    results = search("tripwire query", top_k=3, hybrid=False)
    assert results == []

    import sys

    leaked = [name for name in sys.modules if name == "chromadb" or name.startswith("chromadb.")]
    assert not leaked, f"search imported chroma modules: {leaked}"


def _pytest_args(*extra: str) -> list[str]:
    """Return the inner pytest command, ignoring this module to avoid recursion."""
    return [
        sys.executable,
        "-m",
        "pytest",
        "-m",
        "not slow",
        "-q",
        "--ignore=tests/test_clean_base_tripwire.py",
        *extra,
    ]


def _base_suite_counts() -> tuple[int, int]:
    """Return ``(passed, deselected)`` for the fast base suite in this environment.

    Two modes give the passed count. When ``OMRS_TRIPWIRE_JUNIT`` names the JUnit
    report of a fast-suite run in the same environment (``scripts/local_ci.sh``
    and CI set it), the count comes from that report and the suite does not run
    again. The report must exist, record no failure or error, and be newer than
    every ``*.py`` file under ``src/`` and ``tests/``. When the variable is not
    set, a subprocess runs the suite with the running interpreter, in parallel
    when pytest-xdist is installed (``--dist loadfile`` comes from
    ``pyproject.toml``). The deselected count always comes from a separate
    collection-only run: the report does not hold it, and a parallel summary
    line has no deselected count. That run takes seconds.
    """
    root = Path(__file__).resolve().parent.parent
    report = os.environ.get("OMRS_TRIPWIRE_JUNIT")
    if report:
        passed = junit_passed_count(Path(report), (root / "src", root / "tests"))
    else:
        passed = _run_base_suite(root)

    collect = subprocess.run(
        _pytest_args("--collect-only"),
        cwd=root,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert collect.returncode == 0, f"collection failed:\n{collect.stdout}\n{collect.stderr}"
    collected = re.search(r"tests? collected(?: \((\d+) deselected\))?", collect.stdout)
    assert collected, f"unparseable collection summary:\n{collect.stdout[-500:]}"
    return passed, int(collected.group(1) or 0)


def _run_base_suite(root: Path) -> int:
    """Run the fast base suite in a subprocess and return its passed count."""
    parallel = ("-n", "auto", "--maxprocesses=8") if find_spec("xdist") is not None else ()
    run = subprocess.run(
        _pytest_args(*parallel),
        cwd=root,
        capture_output=True,
        text=True,
        timeout=1800,
    )
    assert run.returncode == 0, f"base suite failed:\n{run.stdout}\n{run.stderr}"
    summary = re.search(r"(\d+) passed", run.stdout)
    assert summary, f"unparseable base suite summary:\n{run.stdout[-500:]}"
    return int(summary.group(1))


def test_base_skip_manifest_is_exact() -> None:
    """The clean-base suite pins its executed and deselected counts and Chroma guards.

    Task 5.2: the only sanctioned base skips are the named Chroma-gated
    files, and every one of those cases must run in the Coverage CI
    job (which fails if anything skips with the ``chroma extra not
    installed`` reason). The exact executed count catches a test that stops
    running, and the deselected count catches a test that gains or loses the
    ``slow`` mark. The exact skipped count is not pinned: a parallel run
    reports one fewer skip than a serial run, and a skip adds nothing the
    other checks miss. The Chroma-skip sources are asserted statically,
    because module-level ``importorskip`` output differs across invocation
    contexts and is not reliably parseable.
    """
    passed, deselected = _base_suite_counts()

    assert passed == _BASE_EXECUTED, f"base executed count drifted: {passed}"
    assert deselected == _BASE_DESELECTED, f"base deselected count drifted: {deselected}"

    # Static guard check: every declared chroma-gated file must carry its
    # Chroma guard, and no other test file may name the Chroma skip
    # reason (a mis-scoped guard would leak that string elsewhere).
    tests_dir = Path(__file__).parent
    guarded: set[str] = set()
    for path in tests_dir.glob("test_*.py"):
        if path.name == Path(__file__).name:
            continue  # this manifest file mentions the reason in prose
        text = path.read_text(encoding="utf-8")
        if "chroma extra not installed" in text:
            guarded.add(path.name)
    missing = _CHROMA_GATED_FILES - guarded
    assert not missing, (
        f"declared chroma-gated files no longer carry their guard: {sorted(missing)}"
    )
    unexpected = guarded - _CHROMA_GATED_FILES
    assert not unexpected, (
        f"chroma-gated skip reason found outside the allowed files: {sorted(unexpected)}"
    )
