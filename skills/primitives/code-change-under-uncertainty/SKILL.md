---
name: code-change-under-uncertainty
description: Safely edit a codebase you don't fully understand. Prevents "I fixed X but broke Y" failures through disciplined observation, minimal changes, and ground-truth verification. Essential for agents working with unfamiliar code or legacy systems.
version: 1.0.0
category: primitives
tags: [coding, investigative-method, refactoring, legacy-systems]
---

# Code Change Under Uncertainty

**Investigative primitive** for editing code you don't fully understand. Most agent coding failures stem from overconfidence — assuming you understand the system when you don't. This primitive embodies the discipline senior engineers use when working with unfamiliar codebases.

## When to Use

- First time editing a project you didn't write
- Legacy codebase with poor documentation
- Large refactoring where you can't hold the entire system in working memory
- Fixing a bug in code you haven't touched in months
- Working with code in an unfamiliar language or framework
- Any time you're about to make a change and think "this should be simple"

**The trap:** The word "should" in "this should be simple" is the signal you need this skill.

## Bindings (supplied by caller)

- `ENTRY_POINTS` — where execution starts (main, CLI args, HTTP endpoints, event handlers)
- `TEST_SUITE` — existing tests, or how to run manual verification
- `BUILD_SYSTEM` — how to compile/interpret the code
- `DEPENDENCY_GRAPH` — if available, or tools to generate it (call graphs, import maps)
- `SYMPTOM_LOCATION` — where the bug manifests or feature should be added

## Phase 0 — Prove Your Build Environment Works

Before changing anything, prove you can build and run the code as-is.

1. Check out clean copy from source control (or back up if no VCS)
2. Follow build instructions exactly. If they're wrong or missing, document what you actually had to do
3. Run the test suite. Capture baseline: which tests pass, which fail, exact error messages
4. Exercise the system manually. Capture baseline behavior (screenshots, logs, output)
5. Make a trivial non-functional change (add a comment, whitespace). Rebuild. Verify output is identical

If you skip this phase and your change "breaks" something, you won't know if it was broken before you started.

## Phase 1 — Read The Actual Code, Not The Docs

Documentation lies. Code doesn't.

- **Start from the symptom:** If it's a bug, find where the wrong behavior happens. Don't start from main() unless the symptom is in startup
- **Read upstream:** What calls this function? What are the preconditions?
- **Read downstream:** What does this function call? What are the side effects?
- **Read tests:** How is this code supposed to be used? Tests are executable specs
- **Read history:** `git blame` / `git log` on the suspicious areas. Who changed it last? Why? (Commit messages often reveal hidden assumptions)

**Decision matrix:**

- Found the exact line causing the symptom → You have a candidate fix
- Multiple code paths lead here with different preconditions → You don't understand the state machine. Map it before changing
- No tests cover this code → You're flying blind. Write a failing test first (Phase 2)
- Recent changes in git history mention the same symptom → Read those commits' full context

## Phase 2 — Write A Failing Test Before Fixing

The test proves two things:
1. You understand the bug (the test fails in the expected way)
2. Your fix actually works (the test passes after the fix)

**Without this:**
- You might "fix" a symptom without fixing the root cause
- Your fix might accidentally work for the wrong reason
- Regressions can creep back in later

**Test writing discipline:**

```python
# Bad: test that passes before your fix
def test_feature_works():
    result = my_function()
    assert result is not None  # Too vague

# Good: test that fails before your fix, passes after
def test_feature_handles_edge_case():
    """Before fix: raises KeyError. After fix: returns default value."""
    result = my_function(edge_case_input)
    assert result == expected_default  # Specific assertion
```

If you can't write a failing test, you don't understand the bug well enough to fix it. Return to Phase 1.

## Phase 3 — One Variable At A Time

Change the minimum possible to fix the issue.

**Heuristics for minimal changes:**

- **Prefer guard clauses** over restructuring: `if edge_case: return default` is safer than rewriting the whole function
- **Prefer fixing call sites** over changing function signatures
- **Prefer adding code** over deleting code (unless deleting dead code confirmed by coverage)
- **Avoid "while I'm here" refactoring** — that's a separate change, needs a separate test

**Red flags that you're changing too much:**

- Diff touches more than 3 functions for a single-line bug fix
- You're renaming variables "for clarity" in the same commit as a logic fix
- You're importing new libraries to fix a bug in existing code
- You're thinking "I'll just rewrite this whole module"

If you catch yourself doing any of these, stop. Commit the minimal fix first. Refactor second.

## Phase 4 — Verify Both Positive and Negative Cases

After applying your fix:

1. **Run your new test** — it should pass now. If not, fix isn't correct
2. **Run the full test suite** — all previously-passing tests should still pass
3. **Exercise the system manually** — does it behave like Phase 0 baseline except for the fix?
4. **Test the inverse** — if you fixed "function crashes on empty input", verify it still works on non-empty input

**Regression checklist:**

- Did error handling change? Test error paths explicitly
- Did performance characteristics change? (Time a hot path if relevant)
- Did external dependencies get added? (Check if they're available in prod)
- Did log output change? (Ops teams might depend on log parsing)

## Phase 5 — Document What You Learned

Code changes aren't just diffs — they're knowledge captured.

**In the commit message:**

```
Fix KeyError on empty user input (Issue #123)

Root cause: validate_input() assumed input was non-empty,
but API endpoint doesn't enforce this. Race condition when
request arrives before auth middleware populates request.user.

Fix: Add guard clause to return early on empty input.

Tested: New test_empty_input_returns_default() passes.
All existing tests still pass. Manual verification with
curl -X POST /api -d '' confirms default response.
```

**In code comments (only if non-obvious):**

```python
# Handle empty input gracefully. validate_input() can be called
# before auth middleware runs, so request.user may be None.
if not user_input:
    return DEFAULT_VALUE
```

Future you (or the next developer) will thank you for explaining *why*, not just *what*.

## Anti-Patterns

- **Big Bang Rewrite** — "This code is a mess, I'll rewrite it from scratch." Famous last words. Refactor incrementally
- **Shotgun Debugging** — Changing random things hoping something will work. If you're doing this, return to Phase 1
- **Invisible Fixes** — Making a change that "fixes" the symptom but doesn't address root cause. Your new test should fail if you revert the fix
- **Scope Creep** — "While I'm fixing this, I'll also..." No. One change per commit. Test each separately
- **Cowboy Commits** — Pushing without testing. If you break prod, you'll be the one paged at 3 AM

## Integration Points

**Agent OS Self-Healing:** When self-healing needs to modify its own code:
1. Phase 0 ensures the change environment is sane
2. Phase 2 creates a test that proves the issue exists
3. Phase 3 applies minimal fix (safer than full rewrites)
4. Phase 4 catches regressions before they hit production
5. Phase 5 creates an audit trail for the Stewardship layer

**Code Review Automation:**
- Phase 1 output can auto-generate review context ("This function is called by X, Y, Z — test those paths")
- Phase 2 ensures every fix has a test
- Phase 3 keeps diffs small and reviewable
- Phase 4 checklist can be automated as CI checks
