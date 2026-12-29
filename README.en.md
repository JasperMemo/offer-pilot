# OfferPilot (职引)

**English** · [简体中文](README.md) · [Getting Started Guide (CN)](docs/GETTING_STARTED.md)

> **Local-First, Human-in-the-Loop AI Job Search OS & Dashboard**
> Zero third-party Python dependencies. Fact-traceable, privacy-isolated, adaptable from students/interns to multi-agent power users.

## 3-Minute Synthetic Demo (Zero Dependencies)

Requires **Python 3.11+** only (no `pip install`, no Node.js runtime):

```bash
python -B scripts/run_demo.py
```

Launches `http://127.0.0.1:19626/` with **36 100% synthetic jobs** covering all 7 states, all 4 JD states (including conflict comparison), high-risk reschedule/cancel proposals, risk flags, and synthetic resume placeholders.

## Pick Your Complexity Tier (`lite` / `standard` / `pro`)

- **Lite (`lite`)**: Ideal for students, interns, or simple single-resume searches — Excel/CSV/screenshot import, board tracking, and zero-cost clipboard AI checks (skips E1–E4 ledger, per-job tailoring, and knowledge distillation).
- **Standard (`standard`)**: General job seekers — adds basic fact checks, targeted resume drafts, and post-interview reviews.
- **Pro (`pro`)**: Full E1–E4 evidence ledger, Pilot Steward (`SOUL.md` + `AGENTS.md` + automatic context compaction), 7 orthogonal skills, knowledge distillation, and local MCP/CLI orchestration.

## Core Capabilities & Compliance Boundaries

1. **Web-First Standalone + Optional AI Steward**: Upload native **`.xlsx` Excel** (zero-dep stdlib parser), CSV, Markdown, JSONL, paste links, or use screenshot transcription right from the topbar — and manage facts, master/tailored resumes, and drafts inside the 3-panel Materials workbench.
2. **Three Compliant AI Channels (No Built-in Reverse Proxy)**:
   - **Clipboard Two-Way Handoff**: Zero-API-cost `OFFER_PILOT_RESULT` fenced JSON workflow for any web chat AI + explicit preview confirmation.
   - **Standard OpenAI-Compatible API**: Custom `base_url` + `model`, with API keys isolated strictly in env vars or `<WORKSPACE>/.env`.
   - **Automated Cross-Harness Setup**: Frontend auto-fills real workspace paths for 1-click copy, plus safe `offer-pilot setup-agent --target codex|claude|cursor|opencode --apply` (creates `.bak` backup before writing).
3. **Non-Negotiable Redlines**: Never auto-applies, never auto-messages recruiters, never scrapes government portals or bypasses login walls/CAPTCHAs, and keeps all personal data strictly outside the repository.

## Quick Commands

```bash
python -B -m core init        --workspace /path/to/my-workspace --tier lite --preset general_tech
python -B -m core serve       --workspace /path/to/my-workspace
python -B -m core import      ./jobs.xlsx --workspace /path/to/my-workspace --dry-run
python -B -m core setup-agent --target codex --workspace /path/to/my-workspace
python -B -m core mcp         --workspace /path/to/my-workspace
python -B -m core backup      --workspace /path/to/my-workspace --out /path/to/backup-01
```

## Verification & Privacy Gate

```bash
python -B -m unittest discover -s tests -v
python -B scripts/privacy_guard.py
```

## License

[MIT](LICENSE)
