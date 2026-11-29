---
name: spawn
description: Launch parallel background agents for concurrent task execution
usage: /spawn <task-description> [--status] [--collect] [--max=N (1-5)]
args:
  task-description:
    description: Natural language description of the task to spawn
    required: true
  status:
    description: Show status of all spawned agents
    required: false
  collect:
    description: Collect and merge results from completed agents
    required: false
  max:
    description: Maximum concurrent agents (default 5; hard cap 5)
    required: false
    default: "5"
---

# /spawn - Parallel Agent Launcher

Launch background agents to work on tasks concurrently. Each spawned agent runs independently and reports results to a shared registry.

## Agent Type Auto-Detection

The agent type is automatically determined from the task description:

| Keywords in Task | Agent Type | Description |
|------------------|------------|-------------|
| test, spec, coverage | `tester` | Writes and runs tests |
| fix, bug, error, issue | `debugger` | Diagnoses and fixes bugs |
| review, audit, check | `code-reviewer` | Reviews code quality |
| refactor, clean, improve | `refactor-cleaner` | Restructures code |
| document, docs, readme | `docs` | Writes documentation |
| security, vulnerability, CVE | `security-scanner` | Security analysis |
| performance, optimize, speed | `performance-optimizer` | Performance optimization |
| deploy, ship, release | `gitOps` | Deployment operations |
| general (no match) | `coordinator` | General-purpose agent |

## Effort scaling

| Task shape | Agents |
|------------|--------|
| One simple, self-contained task | 1 |
| Comparison or independent options | 2-4 |
| Hard ceiling (worktree cap) | 5 |

## Brief Contract

Every spawned agent gets a brief with `## Objective`, `## Done when`, `## Scope` and
`## Report` headings. The Report section says: reply at most 300 words (conclusion,
file:line refs, key facts); anything longer goes to a scratchpad file and the reply gives
its path.

## Actions

### Default: Spawn a New Agent

**Algorithm:**
1. Parse the task description.
2. Auto-detect the agent type from keywords.
3. Check current agent count against max limit (default 5).
4. If at limit, report error and list running agents.
5. Generate agent ID: `agent-<type>-<timestamp>-<random4>`.
6. Create agent work branch: `spawn/<agent-id>`.
7. Launch the agent as a background Claude Code session with:
   - Task description as the prompt
   - Work branch checked out
   - Agent type persona applied
   - Output redirected to `.claude/spawn-logs/<agent-id>.log`
8. Record in `.claude/spawn-registry.json`:
   ```json
   {
     "id": "agent-test-1710000000-a1b2",
     "type": "tester",
     "task": "Write unit tests for src/auth/",
     "status": "running",
     "branch": "spawn/agent-test-1710000000-a1b2",
     "started_at": "2026-03-17T14:30:00Z",
     "completed_at": null,
     "result": null,
     "log_file": ".claude/spawn-logs/agent-test-1710000000-a1b2.log"
   }
   ```
9. Report: agent ID, type, branch, and how to check status.

### `--status`: Check Agent Status

**Algorithm:**
1. Read `.claude/spawn-registry.json`.
2. For each registered agent, check if the process is still running.
3. Update status: `running`, `completed`, `failed`, `timeout`.
4. Display a status board (columns: ID, Type, Status, Duration, Task).
5. Show summary: total, running, completed, failed.

### `--collect`: Collect Results

**Algorithm:**
1. Read `.claude/spawn-registry.json`.
2. Find all agents with status `completed`.
3. For each completed agent:
   a. Read the agent's log file for results.
   b. Check if the agent's branch has commits.
   c. Generate a diff summary of changes on the branch.
4. Present a unified results report: per agent its ID, type, branch, changed files and a one-line summary.
5. Offer to merge completed branches into the current branch.
6. Mark collected agents as `collected` in the registry.

## Registry Format

`.claude/spawn-registry.json`:

```json
{
  "version": 1,
  "max_concurrent": 5,
  "agents": []
}
```

## Constraints

- Maximum 5 concurrent agents (the worktree cap, `MAX_WORKTREES` in worktree-manager.py; `--max` can only lower it).
- Each agent gets its own git branch to avoid conflicts.
- Agents inherit the project's `.claude/settings.json` and skills.
- Agent logs are stored in `.claude/spawn-logs/` for debugging.
- Timed-out agents (>30 minutes) are marked as `timeout`.
- The `/spawn --collect` command is the primary way to integrate agent work.

## Behavior

1. Parse the command: detect task description or flags (`--status`, `--collect`).
2. If `--status`, display the status board and exit.
3. If `--collect`, gather results from completed agents and exit.
4. Otherwise, spawn a new agent for the given task.
5. All spawn operations update the registry atomically.
6. On errors, provide clear recovery instructions.
