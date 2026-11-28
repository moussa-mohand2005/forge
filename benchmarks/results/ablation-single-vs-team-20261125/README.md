# Ablation: single agent vs 3-agent team (25/11/2026)

Forge as deployed: llama-server b10999 (CPU, Q4_K_M) + V3 LoRA applied per agent (code-review,
debugging; code-analysis on the base model), backend `/api/agents/run` vs `/api/agents/team`
(team = code-analysis + code-review + debugging). Same 2 test items per agent
(`backend/benchmark_real.py --sample-size 2`), all requests completed, none truncated.

| Agent items | Mode | Seconds / item | Prompt tokens | Completion tokens | Reference overlap* |
|---|---|---|---|---|---|
| code-analysis | single | 138 | 1,854 | 146 | 0.50 |
| | team | 403 | 5,832 | 153 | 0.92 |
| code-review | single | 27 | 437 | 27 | 0.04 |
| | team | 139 | 1,623 | 227 | 0.34 |
| debugging | single | 176 | 767 | 618 | 0.21 |
| | team | 293 | 3,089 | 500 | 0.19 |

\* share of reference words found in the answer: it rises with answer length, and a team answer
concatenates three agents, so a higher overlap is not evidence of a better answer.

Reading: the team costs 1.7–5.2× the time and 3–4× the prompt tokens of one agent on this CPU; with
n = 2 no quality difference can be claimed (debugging, the only agent where length does not inflate
the metric, is unchanged). Single-agent routing stays the default; the team is for explicit
multi-perspective reviews. Raw answers: `single-agent.json`, `multi-agent.json`, `comparison.json`.
