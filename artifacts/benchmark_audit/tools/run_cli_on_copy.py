"""Run scripts/run_retrieval_benchmark.py against the COPY of the vector store.

Usage (from backend/): python run_cli_on_copy.py <chroma_copy> <whitespace|current> -- <CLI args...>
"whitespace" restores the pre-change lexical tokeniser in this process only
(lexical_index.tokenize), to record the "before" configuration with the
real runner; no source file is modified.
"""
import runpy, sys

chroma_copy, tok = sys.argv[1], sys.argv[2]
cli_args = sys.argv[sys.argv.index("--") + 1:]
sys.path.insert(0, ".")
from app.core.config import settings  # noqa: E402

settings.CHROMA_PERSIST_DIRECTORY = chroma_copy
from app.services.ai import embedding_service, lexical_index  # noqa: E402

embedding_service._get_chroma_client.cache_clear()
assert settings.CHROMA_PERSIST_DIRECTORY == chroma_copy
if tok == "whitespace":
    lexical_index.tokenize = lambda text: text.lower().split()
# KEY=VALUE settings overrides between the tokenizer and "--" (this process only).
overrides = [x for x in sys.argv[3:sys.argv.index("--")] if "=" in x]
for o in overrides:
    k, v = o.split("=", 1)
    cur = getattr(settings, k)
    setattr(settings, k, type(cur)(v))
print(f"store: copy ({chroma_copy}); lexical tokeniser: {tok}; overrides: {overrides}", flush=True)
sys.argv = ["scripts/run_retrieval_benchmark.py", *cli_args]
runpy.run_path("scripts/run_retrieval_benchmark.py", run_name="__main__")
