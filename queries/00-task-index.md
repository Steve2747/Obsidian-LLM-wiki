---
title: Task Index (lookup table)
created: 2026-11-28
updated: 2026-11-28
type: query
tags: [framework, template]
sources: []
summary: Maps common tasks to the wiki pages to read before acting.
---

# Task Index (lookup table)

> For anything not listed here, run `retrieve-wiki.py "your question" --top 5` — it
> ranks the relevant pages and returns the paths + a one-line summary for each.

## AI & computer

| Task                            | Read first                                                              |
| ------------------------------- | ----------------------------------------------------------------------- |
| "set up a local LLM"            | [[ollama-setup]], [[local-llm-config]], [[computer-hardware-reference]] |
| "configure an agent"            | [[ai-agent-config]]                                                     |
| "laptop hardware specs"         | [[computer-hardware-reference]]                                         |
| "quantization / context window" | [[local-llm-config]]                                                    |
| "AI agent + Obsidian"           | [[ai-agent-config]], [[ollama-setup]]                                   |

## Finance & hedging

| Task | Read first |
|---|---|
| "read a quarterly report" | [[quarterly-report-2026-q3-template]], [[earnings-quality]], [[fcf-conversion]] |
| "read an annual report (10-K)" | [[annual-report-2025-template]], [[balance-sheet-strength]] |
| "earnings quality / accruals" | [[earnings-quality]] |
| "free cash flow conversion" | [[fcf-conversion]] |
| "balance sheet / leverage" | [[balance-sheet-strength]] |
| "corporate quarterly analysis" | [[quarterly-report-2026-q3-template]], [[balance-sheet-strength]] |
| "hedge a position" | [[hedge-journal-entry-template]], [[vix-hedging-glossary]], [[protective-put-vs-covered-call]] |
| "VIX options hedging" | [[vix-hedging-glossary]], [[vix-term-structure]] |
| "put-spread vs collar" | [[put-spread-vs-collar]], [[protective-put-vs-covered-call]] |
| "calendar / vertical spread" | [[calendar-spread]], [[synthetic-position]] |
| "VIX term structure signal" | [[vix-term-structure]], [[iv-vs-real-vol]] |

## Sailboat

| Task | Read first |
|---|---|
| "boat power system" | [[power-management]], [[sailboat-electronics]] |
| "electronics / navigation gear" | [[sailboat-electronics]], [[nav-software]] |
| "navigation software / charts" | [[nav-software]] |
| "boat battery & inverter" | [[power-management]], [[boat-diy]] |
| "periodic maintenance" | [[maintenance-checklist]], [[boat-log-template]] |
| "boat DIY / repairs" | [[boat-diy]] |
| "log my maintenance work" | [[boat-log-template]], [[maintenance-checklist]] |

## How to use this
1. Pick the row matching your task above.
2. Open the pages named in "Read first" (in order).
3. If your task isn't covered, run `retrieve-wiki.py "your question"`.
