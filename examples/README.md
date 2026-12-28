# Sanitized Showcase Examples (`examples/`)

This folder contains **two thoroughly sanitized real-world outputs** produced by `social-tool-lab` (all personal machine names, local paths, handles, private repositories, and third-party screenshots have been stripped or replaced with placeholders):

| Example | Mode | Category | Grade | What It Demonstrates |
| :--- | :---: | :---: | :---: | :--- |
| [`tool_arke-rust-explorer/`](./tool_arke-rust-explorer/REPORT.md) | `tool` | `ops` | 🟡 **B** | Debunking viral social-media benchmark claims & misattributed author, running SLSA attestation + Authenticode verification, 1+2 competitor comparison (`Arke` vs `Files` vs `Yazi`), real 100k-item benchmark tests, and writing [`REFACTOR_NOTES.md`](./tool_arke-rust-explorer/REFACTOR_NOTES.md). |
| [`playbook_vibe-loading-states/`](./playbook_vibe-loading-states/REPORT.md) | `playbook` | `ui` | 🟡 **B** | Distilling a UI micro-interaction guide into a reusable [`PLAYBOOK.md`](./playbook_vibe-loading-states/PLAYBOOK.md), verifying 10 claims against Tier 1 standards (`NN/g`, `Material Design 3`, `WCAG 2.3.3`, `React`, `TanStack Query`) via [`claims.jsonl`](./playbook_vibe-loading-states/02_research/claims.jsonl), catching missing accessibility guards & misleading ETA rules, and running a read-only micro-MVP auditor. |

## Try Them Right Now

### 1. Run the deterministic 5-tier claims gate

```bash
python scripts/claims_gate.py \
  --file examples/playbook_vibe-loading-states/02_research/claims.jsonl \
  --strict
```

### 2. Run the reusable read-only loading-state & A11y auditor on your own frontend repo

```bash
python examples/playbook_vibe-loading-states/03_verify_mvp/audit_loading_states.py \
  --target my-app=/path/to/your-frontend-repo:analytics-workbench
```
