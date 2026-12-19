# Orion agent workflow — checkpoint & recovery

Agents run out of tokens/context mid-task. Recovery is designed, not improvised: state lives in artifacts, never only in an agent's context.

## Rules
1. **Small issues.** Each issue is sized to finish in one agent session. If it can't, split it before starting.
2. **Branch + WIP commits.** Work happens on a branch; commit early and often, WIP commits welcome. Uncommitted work is unrecoverable work.
3. **Task state file.** Each active issue has `tasks/<issue>.md` in the repo: goal, acceptance criteria, checklist with done/next, decisions made, dead ends tried, files touched. Agent updates it as it goes — this is the resume point.
4. **Handoff note.** Before ending a session (or when context runs low), agent writes current state into the task file: what's done, what's next, what it's unsure about. Same fields as PR template.
5. **Resume = fresh agent + artifacts.** A new session (same or different provider) reads SPEC, the task file, the branch diff, and test results, then continues. No reliance on chat history.
6. **Tests as ground truth.** CI status on the branch tells the resuming agent exactly what works, without trusting the previous agent's claims.
7. **Orchestrator checks.** Thufir verifies branch/task-file state before reassigning; a stalled agent's work is reassigned from its last checkpoint, not restarted.

## Failure modes covered
- Token/context exhaustion mid-task → resume from task file + last WIP commit.
- Agent dies or provider outage → different provider picks up same branch.
- Agent goes down a wrong path → dead-ends section prevents the next agent repeating it; branch can be abandoned without losing the task record.

## Automated orchestration (August, Dec 19)
August wants work to continue without him until check-in, including resuming after Codex 5-hour token windows refresh. Thufir orchestrates.

Loop: scheduled check (cron) → read task files/branches/PRs/CI → assign next issue to available agent → agent works from artifacts → checkpoint commits + task-file updates → cross-provider review → Thufir merges or rejects with reasons → report at check-in / standup, interrupt only for architecture decisions, spend, or blocked-on-August.

Token-window handling: when an agent hits its limit, task file + WIP commits are the checkpoint; orchestrator schedules resume at window refresh (fresh session reads artifacts) or reassigns to another provider if the task is urgent.

Hard limits (stated plainly):
- Thufir cannot shell on the Mac or directly launch Claude/Codex sessions under August's subscriptions; agent execution needs a runner August authorizes: Duncan/Hermes queue on Mac, GitHub Actions with API keys (spend = August's yes), or August launching sessions from briefs.
- No spend, no public repo creation, no outbound comms without August's yes.
- Architecture decisions wait for August; routine implementation/review/merge proceeds.
