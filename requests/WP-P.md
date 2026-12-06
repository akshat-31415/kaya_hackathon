# Requests from WP-P

1. spec_requirements_extractor (owner WP-0, finished; edited by WP-P for the private path only): on qwen3:4b on this CPU a
   private run exceeds the 1,800 s run limit because the model writes one JSON item per requirement (about 3 to 4 tokens/s).
   Options for the orchestrator before the held-out private run: lower `spec_requirements_extractor.batch_tokens_private`
   in config/settings.yaml (currently 2500), or raise `private.run_timeout_s`, or accept needs_review/failed rows and say so.
2. Every other specialist: private runs allow 2 model calls (`private.max_llm_calls`); a specialist needing more fails with
   "private profile allows at most 2 model calls". None of the 7 active specialists measured here exceeded it.
3. Held-out private run: use `KAYA_MODEL_PRIVATE_OVERRIDE=kaya-private-fast` (qwen3:4b) unless `free -g` shows 9 GB free; run
   one model at a time (`curl localhost:11434/api/generate -d '{"model":"<alias>","keep_alive":0}'` unloads one). Use a fresh
   KAYA_CACHE_DIR for held-out runs, because the LLM cache ignores the think flag and can replay old answers.
   Report with: scripts/private_vs_cloud.py --split heldout --tier 1 --label "..."
