"""Shared test fixtures for the OMRS test suite.

Provides:
- Deterministic tmp-path LanceDB default store (task 5.3) plus matching
  effective settings, so every test runs on the backend that ships in the
  base install without depending on fixture-order accidents
- EphemeralClient monkeypatch (no disk I/O for ChromaDB) — active only when
  the optional ``chroma`` extra is installed
- Mock embedding model (no llama.cpp router or Ollama server required)
- MCP server fixture built by the factory over a test Engine
- Helper context manager for in-memory MCP client sessions
"""

from __future__ import annotations

import math
import os
import sys
import tempfile
from collections.abc import Iterator
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from llama_index.core import Settings
from llama_index.core.embeddings import MockEmbedding
from mcp.client import Client

# ── Provider environment for test execution ───────────────────────────
# Runtime-startup tests need a complete local provider configuration. Imports
# and collection must not initialise a runtime. Every value equals the shipped
# default (tests/test_conftest_matches_shipped_defaults.py checks this), so a
# test sees the configuration a fresh install has. Ollama is opt-in: a test that
# needs it requests the ``ollama_backend`` fixture below.
LOCAL_ENV = {
    "EMBED_PROVIDER": "local",
    "LOCAL_BACKEND": "llamacpp",
    "METADATA_LLM_PROVIDER": "local",
    "LLAMACPP_EMBED_MODEL": "Qwen/Qwen3-Embedding-4B-GGUF:Q8_0",
    "LLAMACPP_CHAT_MODEL": "Qwen/Qwen3-4B-GGUF:Q8_0",
}
for _name, _value in LOCAL_ENV.items():
    os.environ.setdefault(_name, _value)
# ────────────────────────────────────────────────────────────────────────

# ── Constants ──────────────────────────────────────────────────────────────

FIXTURES_DIR = Path(__file__).parent / "fixtures"


class _UnitNormMockEmbedding(MockEmbedding):
    """MockEmbedding normalised to emit unit-norm vectors.

    The embedding norm guard (guard-embedding-normalisation) enforces the
    unit-norm contract production providers honour; the stock mock's
    constant ``[0.5] * dim`` vector (norm ~9.8 at dim=384) would fail the
    guard on every ingest. Normalising preserves the constant-vector
    property, so pairwise distances, scores, and rankings are unchanged.
    """

    def _get_vector(self) -> list[float]:
        vector = super()._get_vector()
        norm = math.sqrt(math.fsum(x * x for x in vector))
        return [x / norm for x in vector] if norm else list(vector)


# ── Session-scoped patches ─────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _no_real_uv_tool_detection(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the marimo card detection away from the real ``uv`` and ``~/.local``.

    A web runtime's default ``ToolDetector`` looks up ``find_uv`` when it runs.
    Here ``uv`` is not found, so the card reports ``unknown`` and ``uv tool dir``
    never runs. A test that checks detection injects its own ``find``
    and ``runner`` (install-marimo-from-integrations, ADR-101).
    """
    from omrs.transports.api import tool_environment

    monkeypatch.setattr(tool_environment, "find_uv", lambda: None)


# Shared by `_isolate_env` (which exports them as env vars) and
# `_install_default_effective_settings` (which puts them in the injected
# settings). Defined once so the two fixtures cannot drift apart.
_TEST_PERSIST_DIR = os.path.join(
    tempfile.gettempdir(),
    f"test_chroma_omrs_{os.getpid()}",
)
_TEST_COLLECTION = "test_documents"


@pytest.fixture(autouse=True)
def _local_ocr_tier_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """Start every test with the local OCR tier on.

    A runtime panic switches the tier off for the process (change
    page-routing-default); a real-fixture test can trigger one, so the
    switch must not leak into the next test.
    """
    local_ocr_registry = sys.modules.get("omrs.integrations.pdf.local_ocr.registry")
    if local_ocr_registry is not None:  # never import it just to reset it
        local_ocr_registry.BACKENDS.reset_off()


@pytest.fixture(autouse=True)
def _reset_default_store() -> None:
    """Reset the process-wide default store before each test.

    Every test must compose or explicitly install its own store; a leaked
    instance from a previous test would share generation counters and
    cached tables across test boundaries. The composition-root setup
    flag is reset with it so a CLI/server entry point that calls
    ``ensure_runtime_setup`` recomposes against this test's pinned
    environment instead of skipping setup with a cleared store.
    """
    from omrs.compose import reset_runtime_setup
    from omrs.core.vectordb import reset_default_store

    reset_runtime_setup()
    reset_default_store()


@pytest.fixture(autouse=True)
def _patch_chromadb(monkeypatch: pytest.MonkeyPatch) -> None:
    """Replace PersistentClient with a singleton EphemeralClient globally.

    Active only when the optional ``chroma`` extra is installed (task 5.1:
    the shared conftest must not import chromadb at module level). In the
    base install this fixture is a no-op — the default test store is the
    tmp-path LanceDB database installed by ``_isolate_env``.

    This ensures no ``chroma_db/`` directory is created on disk and each
    test gets a fresh in-memory vector store that is shared across all
    calls within the same test (so ingest and search use the same store).

    A wrapper function is used because PersistentClient accepts a ``path``
    kwarg that EphemeralClient does not.

    NOTE: ChromaDB's EphemeralClient shares in-memory state across
    instances (same default tenant/database).  We delete all existing
    collections so each test starts with a truly empty store.
    """
    try:
        import chromadb
    except ImportError:
        return  # base install: no chromadb, nothing to patch

    _original_ephemeral = chromadb.EphemeralClient
    _shared_client = _original_ephemeral()

    # Clear any leftover data from previous tests.  EphemeralClient
    # instances share the same in-memory backend, so a new instance
    # still sees collections created by earlier tests.
    for coll in _shared_client.list_collections():
        _shared_client.delete_collection(coll.name)

    def _ephemeral_singleton(**kwargs):
        """Return a shared EphemeralClient, ignoring the ``path`` argument."""
        return _shared_client

    monkeypatch.setattr(chromadb, "PersistentClient", _ephemeral_singleton)
    monkeypatch.setattr(chromadb, "EphemeralClient", _ephemeral_singleton)


@pytest.fixture(autouse=True)
def _clear_registry_caches() -> None:
    """Clear all strategy registry caches before each test.

    The chunking, metadata, retrieval, embeddings, and LLM registries
    cache resolved strategy callables.  When a test patches a strategy
    function at its source module, the cached reference would still point
    at the original.  Clearing the caches ensures each test sees the
    patched function (task 3.7/3.9).
    """
    from omrs.core.chunking import registry as _chunking
    from omrs.core.community import registry as _community
    from omrs.core.ingestion.backends import registry as _docbackend
    from omrs.core.metadata import registry as _metadata
    from omrs.core.providers.embeddings import registry as _embed
    from omrs.core.providers.llm import registry as _llm
    from omrs.core.retrieval import registry as _retrieval
    from omrs.core.vectordb import registry as _vectordb
    from omrs.integrations.pdf import registry as _pdf

    for reg in (
        _chunking,
        _metadata,
        _retrieval,
        _embed,
        _llm,
        _community,
        _pdf,
        _vectordb,
        _docbackend,
    ):
        reg._cache.clear()


# Metadata strategy names that make no LLM call (speed-up-fast-test-suite D2).
_NO_LLM_METADATA_STRATEGIES = frozenset({"disabled", "keyword"})


@pytest.fixture(autouse=True)
def _guard_unplanned_metadata_llm(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> None:
    """Fail a test that dispatches an LLM metadata strategy without the marker.

    LLM strategies fall back without a sign when no server answers, so an
    unplanned call only shows as a slow test (network retries). The guard
    wraps the strategy lookup in ``omrs.core.metadata.extractor``, the module
    that looks the name up, and fails before the strategy runs. A test that
    means to call an LLM strategy carries ``@pytest.mark.metadata_llm``.
    """
    if request.node.get_closest_marker("metadata_llm") is not None:
        return

    from omrs.core.metadata import extractor

    real_get = extractor._metadata_get

    def _guarded_get(name: str):
        if name not in _NO_LLM_METADATA_STRATEGIES:
            pytest.fail(
                f"Unplanned LLM metadata strategy {name!r} dispatched through "
                "omrs.core.metadata.extractor. It would wait on a real LLM call. "
                "Fix: build the settings with the effective_settings factory, "
                'which sets extraction_mode="disabled" (or pass '
                'metadata=MetadataBlock(extraction_mode="disabled")). If the '
                "test means to call the strategy, mark it "
                "@pytest.mark.metadata_llm and mock the LLM."
            )
        return real_get(name)

    monkeypatch.setattr(extractor, "_metadata_get", _guarded_get)


# ── EffectiveSettings factory fixture (task 4.1) ─────────────────────


@pytest.fixture
def effective_settings():
    """Return a factory that builds a valid ``EffectiveSettings`` with overrides.

    Usage::

        def test_something(effective_settings):
            settings = effective_settings(top_k=20)
            assert settings.retrieval.top_k == 20

    Builds a frozen :class:`EffectiveSettings` with sensible defaults so
    later test migrations are one-line changes (task 4.1). The factory
    pins the empty tokenizer identity, ``metadata.extraction_mode="disabled"``
    and ``metadata.classify_max_attempts=1``. Dotted and flat overrides win
    over these defaults; a whole block passed by the caller is kept as given.
    """
    from omrs.core.settings import (
        ChunkingBlock,
        EffectiveSettings,
        EmbeddingBlock,
        IngestionBlock,
        MetadataBlock,
        RetrievalBlock,
    )

    blocks = {
        "chunking": ChunkingBlock,
        "ingestion": IngestionBlock,
        "embedding": EmbeddingBlock,
        "retrieval": RetrievalBlock,
        "metadata": MetadataBlock,
    }
    # Reverse index: leaf field name → owning block, so flat overrides like
    # ``top_k=20`` route to ``retrieval.top_k`` instead of being silently
    # swallowed by EffectiveSettings (which has no extra="forbid" and whose
    # ``top_k`` is a read-only property, not a field).
    field_owner: dict[str, str] = {}
    for block_name, block_cls in blocks.items():
        for field in block_cls.model_fields:
            field_owner.setdefault(field, block_name)

    # ADR-063 promotion (task 5.5): the packaged tokenizer default is the
    # evaluated Qwen identity, and resolving it depends on the local
    # Hugging Face cache. Tests pin the empty legacy identity so chunking
    # behaviour is identical on machines with and without the cache; a test
    # that wants the model-token path passes the tokenizer fields
    # explicitly (as test_model_token_markdown_chunking does).
    #
    # speed-up-fast-test-suite D1: metadata extraction is off and one
    # classify attempt is allowed. The class defaults ("llamaindex", 3
    # attempts) make an ingesting test wait on real LLM retries and then
    # fall back without a sign. A test that wants a strategy passes it
    # (``**{"metadata.extraction_mode": "keyword"}`` or a whole
    # ``metadata=MetadataBlock(...)``) and, for an LLM strategy, carries the
    # ``metadata_llm`` marker.
    factory_block_defaults: dict[str, dict] = {
        "embedding": {"tokenizer_model": "", "tokenizer_revision": ""},
        "metadata": {"extraction_mode": "disabled", "classify_max_attempts": 1},
    }

    def _factory(**overrides) -> EffectiveSettings:
        kwargs: dict = {}
        nested: dict[str, dict] = {}

        for key, value in overrides.items():
            if "." in key:
                # Dotted notation: "retrieval.top_k" → nested override.
                block, field = key.split(".", 1)
                if block not in blocks:
                    raise TypeError(
                        f"effective_settings: unknown block {block!r} in "
                        f"{key!r}. Valid blocks: {sorted(blocks)}"
                    )
                nested.setdefault(block, {})[field] = value
            elif key in EffectiveSettings.model_fields:
                kwargs[key] = value
            elif key in field_owner:
                # Flat leaf name → route into its owning block.
                nested.setdefault(field_owner[key], {})[key] = value
            else:
                # Never silently discard an override — that is the exact
                # failure mode this change exists to eliminate (design D9).
                raise TypeError(
                    f"effective_settings: unknown override {key!r}. It is "
                    f"neither an EffectiveSettings field nor a field of any "
                    f"block ({', '.join(sorted(blocks))}). Note that "
                    f"convenience properties such as 'top_k' on the root "
                    f"model are read-only — use the block field instead."
                )

        for block_name, block_cls in blocks.items():
            # A caller-supplied whole block wins verbatim; defaults merge
            # only when the factory itself constructs the block.
            if block_name in kwargs:
                continue
            defaults = factory_block_defaults.get(block_name, {})
            if block_name in nested or defaults:
                kwargs[block_name] = block_cls(**{**defaults, **nested.get(block_name, {})})

        return EffectiveSettings(**kwargs)

    return _factory


@pytest.fixture(autouse=True)
def _plain_cli_help_output(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep Typer help output free of ANSI styling, whatever the runner sets.

    Typer reads ``GITHUB_ACTIONS``, ``FORCE_COLOR`` and ``PY_COLORS`` once, at
    import, into ``typer.rich_utils.FORCE_TERMINAL``. On GitHub Actions that
    constant is true, so ``--help`` text gains escape codes and help-text
    assertions fail there while they pass on a laptop. Setting the constant
    off makes the output the same everywhere. Deleting the environment
    variables inside a test would not work, because the read is already done.
    """
    monkeypatch.setattr("typer.rich_utils.FORCE_TERMINAL", False, raising=False)


@pytest.fixture(autouse=True)
def _reset_sse_shutdown_flag() -> Iterator[None]:
    """Clear sse-starlette's process-wide shutdown flag around every test.

    ``AppStatus.should_exit`` latches true once uvicorn's ``handle_exit`` runs
    and never resets. Any later streamed response in the same worker then ends
    at once, so MCP calls return a cut-off body. Which tests share a worker
    depends on the worker count, so the failure shows on CI and not locally.
    """
    from sse_starlette.sse import AppStatus

    AppStatus.should_exit = False
    yield
    AppStatus.should_exit = False


@pytest.fixture(autouse=True)
def _install_default_effective_settings(_isolate_env, _reset_default_store, tmp_path: Path):
    """Install a composition-root default EffectiveSettings for every test.

    Production installs this in ``compose.ensure_runtime_setup()``. Tests that
    call a core entry point without passing ``effective_settings`` need the
    same default present, and each test gets a fresh instance so no state
    leaks between them.

    Task 5.3: the deterministic test store is embedded LanceDB under the
    per-test ``tmp_path``, matching the ``LANCEDB_URI`` exported by
    ``_isolate_env``. Both fixtures derive the path from ``tmp_path``
    directly, so agreement does not depend on fixture ordering. The
    explicit dependency on ``_reset_default_store`` pins reset-then-install
    (pytest orders dependency-free autouse fixtures alphabetically, which
    would otherwise reset the store AFTER this fixture installs it).
    """
    from omrs.core.settings import (
        EffectiveSettings,
        EmbeddingBlock,
        MetadataBlock,
        reset_default_effective_settings,
        set_default_effective_settings,
    )

    # This must mirror the deterministic environment `_isolate_env` sets, not
    # the class defaults. In particular metadata extraction MUST be disabled:
    # the class default is "llamaindex", which would make every ingestion test
    # perform real LLM calls and hang on network timeouts.
    #   - extraction_mode="disabled" -> no auto-categorisation (was patched
    #     onto the settings singleton before v2.0.0)
    #   - pdf_reader="pypdf"         -> deterministic PDF path (gotcha #6)
    #   - tokenizer fields empty     -> legacy chunking path regardless of
    #     the Hugging Face cache (ADR-063 promotion made the packaged
    #     default the Qwen identity; cache-dependent resolution would make
    #     test behaviour differ between machines)
    effective = EffectiveSettings(
        metadata=MetadataBlock(extraction_mode="disabled"),
        embedding=EmbeddingBlock(tokenizer_model="", tokenizer_revision=""),
        pdf_reader="pypdf",
        collection_name=_TEST_COLLECTION,
        chroma_persist_dir=_TEST_PERSIST_DIR,
        vector_store="lancedb",
        lancedb_uri=str(tmp_path / "lancedb"),
    )
    set_default_effective_settings(effective)
    # Task 2.3: get_default_store() is injected-only now, so the test
    # harness composes explicitly through the production registry path —
    # the same construction compose.ensure_runtime_setup performs. The
    # store is built directly from the EffectiveSettings above (the
    # factories read only attribute names both models expose) so this
    # fixture never resolves — and therefore never caches — the flat
    # Settings singleton: a test that overrides provider env vars inside
    # a CliRunner.invoke() must still hit fresh validation.
    from omrs.core.vectordb import registry as vectordb_registry
    from omrs.core.vectordb import set_default_store

    backend = os.environ.get("VECTOR_STORE", "lancedb")
    set_default_store(vectordb_registry.get(backend)(effective))
    yield
    reset_default_effective_settings()


@pytest.fixture(autouse=True)
def _patch_embed_model(monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> None:
    """Replace the llama.cpp embedder with MockEmbedding for tests that use runtime setup.

    The shared LlamaIndex global remains mocked for the whole suite. CLI
    tests additionally exercise the real composition-root startup path,
    so their selected ``llamacpp`` registry factory is redirected to this mock.
    Provider/settings validation still runs unchanged; only the networked
    concrete embedding construction is replaced.

    The mock emits UNIT-NORM vectors: the embedding norm guard
    (guard-embedding-normalisation) fails closed on non-unit storage
    vectors, and the stock MockEmbedding's constant ``[0.5] * dim``
    vector has norm ~9.8 for dim=384. Normalising keeps the vector
    constant, so every pairwise distance — and therefore every score and
    ranking asserted elsewhere in the suite — is unchanged.
    """
    _patch_embed_model._mock = _UnitNormMockEmbedding(embed_dim=384)
    Settings.embed_model = _patch_embed_model._mock

    if request.node.path.name in ("test_cli.py", "test_answer_transport_cli.py"):
        _redirect_embedding_provider(monkeypatch, "llamacpp")


def _redirect_embedding_provider(monkeypatch: pytest.MonkeyPatch, provider: str) -> None:
    """Make the embedding registry hand out the mock for *provider*."""
    from omrs.core.providers.embeddings import registry as embed_registry

    real_get = embed_registry.get

    def _get_for_test(name: str):
        if name == provider:
            return lambda _settings: _patch_embed_model._mock
        return real_get(name)

    monkeypatch.setattr(embed_registry, "get", _get_for_test)


@pytest.fixture
def ollama_embed_model(monkeypatch: pytest.MonkeyPatch) -> None:
    """Opt in to the Ollama embedding model name, which Ollama settings require.

    For a test that picks the Ollama backend itself (by argument or in a file).
    Request it with ``@pytest.mark.usefixtures("ollama_embed_model")``.
    """
    monkeypatch.setenv("EMBED_MODEL", "nomic-embed-text")


@pytest.fixture
def ollama_backend(monkeypatch: pytest.MonkeyPatch, ollama_embed_model: None) -> None:
    """Opt in to the Ollama backend for one test.

    Sets the Ollama environment that the shipped defaults no longer carry and
    redirects the ``ollama`` embedding provider to the mock. Request it with
    ``@pytest.mark.usefixtures("ollama_backend")``.
    """
    monkeypatch.setenv("LOCAL_BACKEND", "ollama")
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://localhost:11434")
    monkeypatch.setenv("METADATA__OLLAMA_CLASSIFY_MODEL", "qwen3:0.6b")
    _redirect_embedding_provider(monkeypatch, "ollama")


@pytest.fixture(autouse=True)
def _no_real_keychain(monkeypatch: pytest.MonkeyPatch) -> None:
    """Point ``keyring`` at the fail backend so no test reads the real keychain.

    Tests that need a keychain install their own backend with
    ``keyring.set_keyring``; this patch is undone after each test.
    """
    try:
        import keyring.core
        from keyring.backends import fail
    except ImportError:
        return
    monkeypatch.setattr(keyring.core, "_keyring_backend", fail.Keyring())
    # The adapter detects a backend once per process; that would replace the
    # fail backend with the real keychain.
    from omrs.integrations import keychain

    monkeypatch.setattr(keychain, "_BACKEND_READY", True)


@pytest.fixture(autouse=True)
def _isolated_user_config_dir(monkeypatch: pytest.MonkeyPatch, tmp_path_factory) -> None:
    """Point the user config folder at an empty temporary folder.

    No test may read the real ``~/.config/omrs``. Tests of the folder itself
    set ``OMRS_CONFIG_DIR`` again.
    """
    monkeypatch.setenv("OMRS_CONFIG_DIR", str(tmp_path_factory.mktemp("omrs-config") / "omrs"))


@pytest.fixture(autouse=True)
def _isolated_state_dir(monkeypatch: pytest.MonkeyPatch, tmp_path_factory) -> None:
    """Point the runtime state root at an empty temporary folder.

    No test may read or write the real ``~/.local/state/omrs``. The runtime
    manager writes ``server.json`` and lock files there (design D3), so an
    unpatched run would touch the operator's live runtime state.
    """
    monkeypatch.setenv("OMRS_STATE_DIR", str(tmp_path_factory.mktemp("omrs-state")))


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Set deterministic environment variables for every test.

    Monkeypatches the shared ``config`` module's constants so that
    both ``ingestion.py`` and ``retrieval.py`` (which import from
    config) always agree on the same collection name and persist
    directory.

    We only patch modules that are *already* loaded (via ``sys.modules``)
    to avoid triggering side-effectful module-level code (e.g.
    ``Settings.embed_model = OllamaEmbedding(...)``) during fixture
    setup.  Modules not yet loaded will pick up the env vars at their
    first import.

    Task 5.3: every test runs on an explicit tmp-path LanceDB store so
    the base install (no chroma extra) exercises the full pipeline.
    """
    import sys

    from omrs.config import Settings as OmrsSettings
    from omrs.config import provenance

    # A developer's .env reaches a test two ways, so close both
    # (tests/unit/test_dotenv_isolation.py): ``omrs.config`` copied it into
    # os.environ at import, and ``Settings()`` reads ``.env`` from the working
    # folder each time it is built. Tests that need a .env pass ``_env_file``.
    for name in provenance.DOTENV_KEYS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setitem(OmrsSettings.model_config, "env_file", None)
    # A provider key exported in the developer's shell would make "no key"
    # tests fail locally while CI, which has none, passes. Tests that need a
    # key set a fake one themselves.
    for name in [name for name in os.environ if name.endswith("_API_KEY")]:
        monkeypatch.delenv(name)
    # The local OCR backend exports these two library paths itself (issue #175).
    # setenv then delenv makes monkeypatch remove whatever a test leaves behind.
    for name in ("PDFIUM_LIB_PATH", "ORT_DYLIB_PATH"):
        monkeypatch.setenv(name, "")
        monkeypatch.delenv(name)

    monkeypatch.setenv("VECTOR_STORE", "lancedb")
    monkeypatch.setenv("LANCEDB_URI", str(tmp_path / "lancedb"))
    monkeypatch.setenv("CHROMA_PERSIST_DIR", _TEST_PERSIST_DIR)
    monkeypatch.setenv("COLLECTION_NAME", _TEST_COLLECTION)
    for name, value in LOCAL_ENV.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("METADATA__EXTRACTION_MODE", "disabled")  # no auto-categorisation in tests
    monkeypatch.setenv("METADATA__KEYWORD_RULES", "")
    # Keep retry behaviour out of the default test path so existing
    # tests don't pay 1+2+...=O(2^n) seconds of backoff.  Retry-specific
    # tests opt back in by setting this to 2+.
    monkeypatch.setenv("METADATA__CLASSIFY_MAX_ATTEMPTS", "1")
    monkeypatch.setenv("METADATA__CLASSIFY_TIMEOUT", "5.0")
    # Deterministic PDF reader (gotcha #6) — also keeps the compose
    # resolver's "PDF_READER=auto resolved to ..." INFO line out of
    # captured CLI output, which the --json parsers must own entirely.
    monkeypatch.setenv("PDF_READER", "pypdf")

    # NOTE: this fixture used to also monkeypatch legacy module constants
    # (config.CHROMA_PERSIST_DIR …) and then the resolved Settings singleton,
    # because consumers read one or the other depending on how far migration
    # had got. Both are gone in v2.0.0: the constants with the PEP 562 shim
    # (task 9.1) and the singleton with task 5.7. Setting the environment is
    # now sufficient — get_settings() resolves from it, and compose derives
    # the EffectiveSettings every layer receives.
    #
    # Clear any cached Settings so the env above is picked up per test.
    config_mod = sys.modules.get("omrs.config")
    if config_mod is not None:
        monkeypatch.setattr(config_mod, "_settings", None, raising=False)


# ── FastMCP server fixture ─────────────────────────────────────────────────


def build_mcp_engine(effective=None, **engine_kwargs):
    """Return an Engine over this test's default store and settings.

    The store, settings and mock embedder come from the autouse fixtures
    above. ``effective`` replaces the default settings (pass
    ``profile_resolver_factory=None`` with it so they are used as given);
    ``engine_kwargs`` (for example ``answer_llm_factory``) override or
    extend the constructor arguments.
    """
    from omrs import compose
    from omrs.core.settings import get_default_effective_settings
    from omrs.core.vectordb import get_default_store
    from omrs.engine import Engine

    store = get_default_store()
    kwargs = {
        "store": store,
        "embed_model": _patch_embed_model._mock,
        "profile_resolver_factory": lambda: compose.build_profile_resolver(store=store),
    }
    kwargs.update(engine_kwargs)
    return Engine(effective or get_default_effective_settings(), **kwargs)


def direct_ctx(server_or_context, session=None):
    """Return a request-context stand-in for calling a handler directly.

    Args:
        server_or_context: A server from :func:`build_mcp_server` or an
            ``McpContext``.
        session: Value for ``ctx.session`` (the legacy sampling seam).
    """
    from types import SimpleNamespace

    context = getattr(server_or_context, "test_context", server_or_context)
    return SimpleNamespace(
        request_context=SimpleNamespace(lifespan_context=context, session=session),
        session=session,
    )


def build_mcp_server(engine=None, *, paths=None, admit=None, effective=None, **engine_kwargs):
    """Build the real MCP server over a test lifespan (no process defaults).

    Args:
        engine: A ready Engine; built from ``engine_kwargs`` when omitted.
        paths: ``PathPolicy`` (defaults to allow-all, as on stdio).
        admit: Admission hook (defaults to the no-op stdio hook).
        effective: Settings for the Engine (see :func:`build_mcp_engine`).
        **engine_kwargs: Passed to :func:`build_mcp_engine`.
    """
    from omrs.transports.mcp import create_mcp_server
    from omrs.transports.mcp.context import McpContext, PathPolicy, no_admission

    context = McpContext(
        engine if engine is not None else build_mcp_engine(effective, **engine_kwargs),
        paths or PathPolicy.allow_all(),
        admit or no_admission,
    )

    @asynccontextmanager
    async def lifespan(_server):
        yield context

    server = create_mcp_server(lifespan)
    server.test_context = context  # type: ignore[attr-defined]
    return server


@pytest.fixture
def mcp_server():
    """Return a real MCP server built by the factory over a test Engine.

    The LanceDB store and embedding patches are applied via autouse
    fixtures above, so the server uses a tmp-path store and mock
    embeddings. Tools read the Engine from the lifespan context, never a
    process default.
    """
    return build_mcp_server()


@asynccontextmanager
async def connected_client(mcp_server):
    """Create an in-memory MCP Client connected to the server.

    This is an async context manager, not a fixture, to avoid teardown
    issues with pytest-asyncio and anyio task groups.

    Uses the v2 ``mcp.client.Client`` (replaces the v1
    ``create_connected_server_and_client_session`` helper).
    """
    async with Client(mcp_server) as client:
        yield client


def extract_tool_result(result):
    """Extract the data payload from an MCPServer CallToolResult.

    Handles both structured_content (v2) and TextContent (older fallback)
    response formats.
    """
    import json

    from mcp.types import TextContent

    if hasattr(result, "structured_content") and result.structured_content:
        return result.structured_content.get("result", result.structured_content)
    if result.content and isinstance(result.content[0], TextContent):
        return json.loads(result.content[0].text)
    return result


async def ingest_fixture_docs(client, fixtures_dir: Path) -> None:
    """Ingest the test fixtures through an MCP client."""
    await client.call_tool("ingest_documents", {"path": str(fixtures_dir)})


# ── Fixture file paths ─────────────────────────────────────────────────────


@pytest.fixture
def fixtures_dir() -> Path:
    """Return the path to the test fixtures directory."""
    return FIXTURES_DIR


@pytest.fixture
def sample_txt(fixtures_dir: Path) -> Path:
    """Return path to the sample text fixture."""
    return fixtures_dir / "sample.txt"


@pytest.fixture
def sample_md(fixtures_dir: Path) -> Path:
    """Return path to the sample markdown fixture."""
    return fixtures_dir / "sample.md"


@pytest.fixture
def empty_txt(fixtures_dir: Path) -> Path:
    """Return path to the empty text fixture."""
    return fixtures_dir / "empty.txt"


@pytest.fixture
def dir_with_docs(fixtures_dir: Path) -> Path:
    """Return path to the directory containing multiple documents."""
    return fixtures_dir / "dir_with_docs"


@pytest.fixture
def pdf_dir(fixtures_dir: Path) -> Path:
    """Return path to the directory containing 5 PDF fixtures."""
    return fixtures_dir / "pdf_dir"


@pytest.fixture
def corrupt_dir(fixtures_dir: Path) -> Path:
    """Return path to the directory with a corrupt PDF and a good TXT."""
    return fixtures_dir / "corrupt_dir"


_PREWARM_TREE_SITTER_LANGUAGES: tuple[str, ...] = (
    "python",
    "typescript",
    "javascript",
    "go",
    "rust",
)


def pytest_configure(config: pytest.Config) -> None:
    """Pre-warm tree-sitter grammars on the xdist controller before workers spawn.

    ``tree-sitter-language-pack`` 1.x downloads and caches grammars lazily on
    first use behind a shared cache lock. Under ``pytest -n auto`` on a cold
    CI runner, parallel workers can race on that cache lock and fall back from
    ``CodeSplitter`` to ``SentenceSplitter`` on the first code-chunking test.
    Warming the test languages once on the controller avoids that race while
    adding no cost to serial single-file runs.
    """
    if hasattr(config, "workerinput"):
        return
    if not getattr(config.option, "numprocesses", None):
        return
    try:
        from tree_sitter_language_pack import get_parser
    except ImportError:
        return
    import logging

    log = logging.getLogger(__name__)
    for lang in _PREWARM_TREE_SITTER_LANGUAGES:
        try:
            get_parser(lang)
        except Exception as exc:  # pragma: no cover - best-effort cache warm-up
            log.debug("Skipped tree-sitter pre-warm for %s: %s", lang, exc)
