---
description: Build an interview prep packet (or run a mock round) for a scheduled interview
argument-hint: <Company> [round] [interviewers] [--dry-run | --mock]
---

## Arguments

The user invoked this with: $ARGUMENTS

## Instructions

This is a thin entry point to the `interview-prep` skill in this plugin
(`skills/interview-prep/SKILL.md`). Do not reimplement its logic here; invoke it.

- A company name, optionally followed by the round and interviewer names → a prep packet for
  that interview.
- `--dry-run` → write the packet under `runs/` and print the Notion payload instead of sending.
- `--mock` → run a practice round instead of building a packet (the mock round is offered
  after every packet anyway; a second round at the same company owes its own mock).

If no company is given, ask which interview the candidate means.
