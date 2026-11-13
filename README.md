# Agentic KYC/AML: project docs

eKYC onboarding and anti-money-laundering investigation, with an AI agent that plans, asks and explains but never decides.

**6-week window (W1 Monday = 2026-11-16), done in 5.5 weeks · team of 4 · everything the brief names, plus six proof items (PRD §4.4).**

**Code:** setup and commands are in [AGENTS.md](AGENTS.md) and [CONTRIBUTING.md](CONTRIBUTING.md). Run `make install` and `make hooks` once, then `make check`.

**Start here:** [Brief](docs/product/brief.md) (source of truth) → [PRD](docs/product/prd.md) → [Roadmap](docs/team/roadmap.md) → [Architecture](docs/tech/architecture.md) → [Eval plan](docs/tech/eval-plan.md)

## Product
| Doc | What it's for |
|---|---|
| [Brief](docs/product/brief.md) | The PM's requirement, verbatim (VI) + our translation. **Wins any disagreement.** |
| [PRD](docs/product/prd.md) | Scope, flows, success metrics, brief → feature → test traceability |

## Tech
| Doc | What it's for |
|---|---|
| [Architecture](docs/tech/architecture.md) | System diagram, LangGraph flow, checks, contracts, policy, safety mechanisms |
| [Data](docs/tech/data.md) | Datasets (licences), synthetic generators, L2 applicant set, PII |
| [Model & prompt registry](docs/tech/model-prompt-registry.md) | What model / prompt runs where, licence, threshold, cost |
| [Eval plan & results](docs/tech/eval-plan.md) | Final checkpoint: L1 benchmarks, L2 end-to-end, L3 safety |
| [Risk & safety register](docs/tech/risk-safety-register.md) | AI failure modes, guardrails, compliance |

## Team
| Doc | What it's for |
|---|---|
| [Roadmap](docs/team/roadmap.md) | Phases, weekly sprints, checkpoints G0–C6, week-by-week plan per person |
| [RACI](docs/team/raci.md) | Who owns each area |
| [Team roster](docs/team/team-roster.md) | Names, contact, availability |
| [Action tracker](docs/team/action-tracker.md) | Every action item, one place |
| [Status update](docs/team/status-update.md) | Weekly update to the PM |

## Logs
| Log | What goes in |
|---|---|
| [Decision log](docs/logs/decision-log.md) | What was decided, by whom, why |
| [Experiment log](docs/logs/experiment-log.md) | Each model / prompt run: config, data version, scores |
| [Change log](docs/logs/change-log.md) | What shipped to the deployed URL |
| [Incident log](docs/logs/incident-log.md) | What broke, impact, fix |
| [Risk & blocker log](docs/logs/risk-blocker-log.md) | Delivery risks and blockers |
| [Meeting log](docs/logs/meeting-log.md) | One row per meeting |

## Meetings
Templates are in [`meetings/templates/`](meetings/templates/). Filled notes go in `meetings/notes/YYYY-MM-DD-<type>.md`.

| Template | When |
|---|---|
| [Standup](meetings/templates/standup.md) | Daily, 15 min (async is fine) |
| [Weekly sync](meetings/templates/weekly-sync.md) | Fridays = sprint review, with a demo on the deployed URL |
| [Sprint planning](meetings/templates/sprint-planning.md) | Every Monday, 30 min |
| [Retro](meetings/templates/retro.md) | End of W3, and a short one after the W5 freeze |
| [Demo / stakeholder review](meetings/templates/demo-stakeholder-review.md) | Checkpoints with the PM |
| [Tech design review](meetings/templates/tech-design-review.md) | Contracts freeze (W1) and before big components |
| [Incident postmortem](meetings/templates/incident-postmortem.md) | Within 48 h of a Sev1/2 |

## The flow
```
meeting notes ──► decision log ──► action tracker ──► meeting log
experiment ──► experiment log ──► eval results ──► model & prompt registry ──► change log
incident ──► incident log ──► postmortem ──► action tracker (+ new L3 test case)
```
