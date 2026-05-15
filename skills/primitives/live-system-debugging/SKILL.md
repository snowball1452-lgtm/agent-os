---
name: live-system-debugging
description: Debug any host-resident agent or daemon where edits don't seem to "stick", multiple processes race, or the configured behavior diverges from observed behavior. Toolchain-agnostic — bind it to a specific system via a thin skill that supplies process patterns, config paths, and request-dump locations.
version: 1.0.0
category: primitives
tags: [debugging, investigative-method, host-systems, daemons, agents]
---

# Live System Debugging

**Investigative primitive** for debugging a system that is mutating underneath you. Five phases, in order. Skip none. Caller skills (e.g. `agent-os-doctor`, `hermes-doctor`) supply the *bindings* — process names, config paths, artifact locations — and invoke this skill for the *method*.

## When to Use

Symptoms that mean "stop and run this skill":

- Edits to a config file don't change observed behavior
- Multiple instances of the same daemon appear after a "clean" restart
- An agent reports values that don't match what's on disk (wrong model, empty auth, stale prompt)
- Destructive operation (delete, move) had unexpected blast radius
- "I fixed it" followed by "it's broken again" within one session

If you find yourself mentally reframing one of these symptoms as something benign, that reframing is the signal to run the skill, not to skip it.

## Bindings (supplied by caller)

A binding skill must provide:

- `PROCESS_PATTERN` — how to identify the daemon (e.g. `node.*agent-os`, `python.*gateway`)
- `CONFIG_PATHS` — every known location the daemon may read config from
- `ARTIFACT_GLOB` — where the daemon writes ground-truth observations (request dumps, audit logs, last-prompt files)
- `AUTO_SPAWNERS` — scheduled tasks, services, watchdogs, login items that can resurrect the daemon
- `STATE_STORES` — sqlite files, session dirs, anything that survives restart

If any binding is missing, ask the user before proceeding. Don't guess.

## Phase 0 — Sentinel-Verify Writes (always first)

Before trusting any edit, prove the edit lands where you think it does.

1. Pick a target file from `CONFIG_PATHS`
2. Write a unique nonce (timestamp + random) to that file via the tool you intend to use for fixes
3. Read the file back via an *independent* path — direct shell `cat`, `Get-Content`, `od -c`. Not the same tool you wrote with
4. If the bytes don't match, **halt**. You are in a redirected-write situation (Windows UWP/MSIX virtualization, container overlay, symlink, packaged-app redirect, virtualenv shadow, dotfile manager). Find the real destination *before* doing anything else

Skipping Phase 0 is how data gets lost. Every later phase assumes writes are honest.

## Phase 1 — Inventory Before Mutating

Build the map before changing anything.

- List every PID matching `PROCESS_PATTERN`. Note start time, parent PID, command line, working directory, and which user owns it
- List every entry in `AUTO_SPAWNERS`: scheduled tasks, systemd units, launchd plists, Windows Services, Task Scheduler, login items, cron, `.ps1`/`.sh` launchers in startup folders. For each, capture: trigger condition, last run, next run, the exact command it executes
- List every file under `CONFIG_PATHS` that actually exists. Note mtime and size. Diff them against each other if multiple exist
- Dump each running process's environment. Configs loaded from env override file config; this is invisible until you check

**Output:** a single table showing every process, every spawner, every config, every state store. Show it to the user before mutating.

## Phase 2 — Trace From the Failing Artifact, Not the Config

Configs are hypothesis. The artifact is ground truth.

Read the most recent file from `ARTIFACT_GLOB`. Extract: the actual URL the daemon called, the actual model name, the actual auth header state, the actual prompt. Compare against the config you *think* is in effect.

**Decision matrix:**

- Artifact matches expected config → problem is downstream (provider, network, model). Stop debugging the host
- Artifact shows a value that doesn't appear in any file from Phase 1 → the daemon is reading from a source you haven't catalogued. Return to Phase 1
- Artifact shows a value that appears in one of the configs but not the one you edited → you edited the wrong file. Common causes: packaged-app redirect, `$XDG_CONFIG_HOME` override, profile-specific config, env var precedence
- Artifact shows empty/missing values where config is non-empty → daemon isn't reading config at all (started before file existed, cached at startup, perm error swallowed). Restart required, but only after Phase 4

## Phase 3 — One Instance, Then Debug

You cannot observe a system that is mutating underneath you.

1. Disable every entry in `AUTO_SPAWNERS`. Don't delete — disable, so you can restore. Capture original state first
2. Stop the canonical daemon gracefully
3. Kill every remaining PID matching `PROCESS_PATTERN`. Verify zero matches before proceeding
4. Wait long enough that any watchdog with a backoff would have respawned. If something comes back, you missed a spawner. Return to Phase 1
5. Start exactly one instance. Confirm exactly one PID
6. Now make changes. One at a time. Verify each via Phase 2 before the next

## Phase 4 — Don't Migrate Into Unverified Destinations

Any operation that moves data (copy, rename, install, restore from backup) must be preceded by Phase 0 against the *destination*, not just the source.

Composing a destructive op with an unverified destination is how critical data gets copied into a sandbox redirect and deleted with the sandbox.

Specifically:

- Before `mv A B`: sentinel-write to B's parent, sentinel-read back
- Before `rm -rf X`: confirm X is not a redirect target by writing a sentinel to a sibling of X first
- Before "clean reinstall": back up state stores to a path that has itself been sentinel-verified

## Phase 5 — Verify With a Live Request

After fix: trigger one real request through the system. Read the new artifact from `ARTIFACT_GLOB`. Confirm it shows the values you intended. Do not declare victory based on logs, status checks, or the daemon's own self-report — only on a fresh ground-truth artifact.

## Anti-Patterns

Named, because they are easy to fall into:

- **Config-first debugging** — Reading config and reasoning forward instead of reading the artifact and reasoning backward. The artifact is cheaper and more honest
- **Edit-and-pray** — Making a change without first proving the change lands where the daemon reads
- **Whack-a-mole restart** — Killing PIDs without disabling spawners. The process count goes down, then back up, and you blame the wrong thing
- **Brand-name tunnel vision** — Assuming the bug is in the daemon's code because the daemon is the thing you're thinking about. Most "X is broken" sessions are actually "the host is lying to me about where my files are"
- **Symptom reframing** — "Maybe it's fine that there are three gateways" — no, that's the bug. Trust the inventory

## Verification

You have successfully applied this skill when:

1. You can produce the Phase 1 inventory table on demand
2. The current artifact (Phase 2) matches the current config
3. Exactly one instance of `PROCESS_PATTERN` is running
4. A fresh request (Phase 5) reflects your intended fix

If any of these is false, you are not done, regardless of how the system "feels."

## Integration Points

**Ghidra Self-Healing:** When Ghidra flags a complexity or dangerous-pattern issue, this primitive provides the investigative discipline to:
1. Verify the flagged code is actually running (Phase 1)
2. Confirm the flag matches runtime behavior (Phase 2)
3. Isolate the issue for safe repair (Phase 3)
4. Apply the fix without data loss (Phase 4)
5. Verify the fix resolved the flag (Phase 5)
