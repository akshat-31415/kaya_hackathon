# STATUS.md (orchestrator memory; plan.md 12.6)

## Now
- **UTC:** 2026-12-05 17:20 · **Phase:** P0 → P1
- **Next action:** spawn WP-0 (opus, worktree wp-0) and WP-DATA (sonnet, worktree wp-data); wait; review; merge; G1.

## Clock
- Actual launch: 2026-12-05 17:09 UTC (2h09 later than the planned 15:00). G1 target = 21:40 UTC.
- Fixed: P2 hard stop Sun 06:00 · quota reset 08:00 · freeze 09:30 · eval done 10:30 · HANDOFF 12:30.

## Gates
- **G0 (17:20 UTC): PASSED.** Preflight READY (runs/preflight-20261205T163746Z.txt, 16:37 UTC).
  Cloud main = gemini-3.6-flash, light = gemini-3.5-flash-lite, backup = NVIDIA nemotron-3.5-super-vl-120b-a12b.
  OpenRouter/Groq keys not set (chain = Gemini → NVIDIA). Tavily OK; DuckDuckGo returned no results.
  Ollama now installed with qwen3:4b (preflight ran before; 9B not pulled; RAM 14 GiB, ~10 GiB available).
- G1: pending. G2: per WP. G3: 09:30. G4: 12:30.

## Work packages
| WP | State | Branch | Notes |
| --- | --- | --- | --- |
| WP-0 | queued | wp-0 | opus; cap 100 main requests |
| WP-DATA | queued | wp-data | sonnet; cap 20 main (uses light) |
| WP-HO1, A, B, C, P, HO2, F, D, E, G, H | queued (P2) | | |

## Quota
- Gemini main RPD unknown (api_check rpd null) → assume 1,000 per plan 12.3 until a 429 tells us otherwise.
- Caps: WP-0 100, each specialist WP 80, HO1/HO2/P 20 each, WP-DATA 20.

## Decisions
1. P0 downloads (BLS, UFGS unzip, SOURCES.md) delegated to WP-DATA, which owns `scripts/download_data.py`;
   P0 wrote `data/splits.yaml` and `config/pricing.yaml` (prices from the Gemini pricing page, 2026-12-05).
2. Launch 2h late: G1 moved to 21:40 UTC; P2 shortens accordingly (plan section 2). P3/P4 unchanged.
3. Python in .venv is 3.14.4 (preflight OK, requirements installed).
