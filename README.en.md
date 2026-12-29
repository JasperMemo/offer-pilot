# OfferPilot

**English** · [简体中文](README.md)

> **Local-First, Human-in-the-Loop AI Job Search OS & Dashboard**
> Zero third-party Python dependencies. Fact-traceable, privacy-isolated, and pluggable into any AI workflow.

## 3-Minute Synthetic Demo (Zero Dependencies)

Requires **Python 3.11+** only (no `pip install`, no Node.js runtime):

```bash
python -B scripts/run_demo.py
```

This generates an ephemeral **36-job 100% synthetic workspace** covering all 7 job states, all 4 JD states (including conflict comparison), high-risk reschedule/cancel confirmation proposals, agency risk flags, and synthetic resume drafts, then opens `http://127.0.0.1:19626/`.

## Core Design Pillars

1. **Human-in-the-Loop & Platform Compliance**: Organizes, deduplicates, screens, and drafts — **never auto-applies, never auto-messages recruiters, and never bypasses CAPTCHAs or login walls**.
2. **E1–E4 Fact Verification**: Resume facts and quantified claims must link back to verified primary sources; AI is prohibited from fabricating metrics.
3. **Hybrid Dual-Track Local Storage**: Transactional board state lives in `<WORKSPACE>/board/tracker.sqlite3` (SQLite WAL), while human/agent-friendly notes (profile, resumes, interview reviews, handbook) live as plain Markdown/JSON outside the repo.
4. **Pilot Steward + 7 Orthogonal Thin Skills**: Beginners chat with a single `pilot-steward` (`SOUL.md` + `AGENTS.md` + automatic context compaction); power users can run all 7 domain skills in parallel over the same workspace.
5. **Three Compliant AI Access Channels (No Built-in Reverse Proxy)**:
   - **Clipboard Two-Way Handoff**: Zero-config, zero-API-cost workflow for any web chat AI via fault-tolerant `OFFER_PILOT_RESULT` fenced JSON blocks + explicit preview confirmation.
   - **Standard OpenAI-Compatible API**: Custom `base_url` + `model`, with API keys isolated strictly in environment variables or `<WORKSPACE>/.env`.
   - **Cross-Harness Integration**: Built-in stdlib JSON-RPC `stdio` MCP server (`offer-pilot mcp` with lazy loading & `OFFER_PILOT_MONITOR_ONLY=1`), local `sync pull/ack` queue, and sandboxed `local_cli` presets.
6. **Zero-Runtime Loopback Dashboard**: Strictly binds `127.0.0.1`, enforces Host/Origin/HMAC token guards and `Content-Security-Policy: default-src 'self'`, with light/dark themes and a 3-step cold-start onboarding wizard.

## Quick Commands

```bash
python -B -m core init   --workspace /path/to/my-workspace --preset general_tech
python -B -m core serve  --workspace /path/to/my-workspace
python -B -m core import ./jobs.csv --workspace /path/to/my-workspace --dry-run
python -B -m core mcp    --workspace /path/to/my-workspace
python -B -m core backup --workspace /path/to/my-workspace --out /path/to/backup-01
```

Or install locally via `pip install -e .` to use the unified `offer-pilot` CLI directly. Non-technical users can grab prebuilt Windows/macOS portable `.zip` bundles from GitHub Releases (`.github/workflows/release-portable.yml`).

## Verification & Privacy Gate

```bash
python -B -m unittest discover -s tests -v
python -B scripts/privacy_guard.py
```

## Documentation

- Architecture & ADRs: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · [docs/TECH_SPEC.md](docs/TECH_SPEC.md)
- Methodology (7 guides): [methodology/README.md](methodology/README.md)
- Pilot Steward & 7 Skills: [skills/README.md](skills/README.md)
- Cross-Harness Setup Templates: [integrations/README.md](integrations/README.md)

## License

[MIT](LICENSE)
