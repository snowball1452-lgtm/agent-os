---
name: safe-destructive-operation
description: Execute any operation that permanently deletes, overwrites, or migrates data without data loss. Lifted from Phase 0 and Phase 4 of live-system-debugging — applies to database migrations, file deletions, cache purges, account deletions, and any irreversible operation.
version: 1.0.0
category: primitives
tags: [data-safety, destructive-operations, investigative-method, migrations]
---

# Safe Destructive Operation

**Investigative primitive** for any operation where "undo" isn't an option. Most catastrophic agent failures are destructive operations composed with unverified destinations. This primitive prevents data loss through disciplined sentinel verification and audit trails.

## When to Use

Any operation that:
- Permanently deletes data (`rm`, `DELETE FROM`, account deletion, cache purge)
- Overwrites data (`mv`, `UPDATE SET`, config replacement)
- Migrates data (database migration, backup restore, data export/import)
- Releases resources (token revocation, DNS record deletion, subscription cancellation)
- Is expensive to reverse (deploys to production, sending emails to users)

**The heuristic:** If you're about to do something and thinking "I should probably back this up first," use this skill.

## Bindings (supplied by caller)

- `SOURCE_PATHS` — what you're deleting/moving/modifying
- `DEST_PATHS` — where data is going (if moving/migrating)
- `VERIFICATION_METHOD` — how to confirm the operation succeeded (file exists, DB query, API call)
- `ROLLBACK_METHOD` — how to undo if verification fails (restore from backup, transaction rollback, API revert)
- `AUDIT_LOG_PATH` — where to record what was done (for Stewardship layer)

## Phase 0 — Sentinel-Verify All Paths

Before the destructive operation, prove you're operating on the paths you think you are.

**For deletions:**
1. Write a sentinel file to the *parent directory* of what you're about to delete
2. Read it back via an independent method
3. If it doesn't land where you think, you're in a redirect (symlink, mount overlay, virtualization)
4. Only after verification: delete the target

**For moves/copies:**
1. Write a sentinel file to the *destination* parent
2. Read it back independently
3. Verify source exists and you have permission to read it
4. Only after both verifications: perform the move/copy

**For overwrites:**
1. Back up the original to a sentinel-verified path
2. Write the new content
3. Read it back independently to confirm it landed
4. Only after verification: remove the backup (or keep it for rollback)

**Why this matters:** Every "I accidentally deleted my production database" story starts with someone assuming a path was what they thought it was.

## Phase 1 — Dry Run With Logging

Simulate the operation without executing it. Log what *would* happen.

**Techniques:**

- **File operations:** Use `--dry-run` flags, or script it with `echo` statements instead of actual commands
- **Database:** Use transactions with `BEGIN; <operation>; SELECT * FROM affected_tables; ROLLBACK;`
- **API calls:** Use sandbox/staging environments, or API preview endpoints
- **System changes:** Use containerized environments or VM snapshots

**Output:** Detailed log of:
- Every file that would be deleted/modified
- Every database row that would be affected
- Every API call that would be made
- Estimated size of data affected
- Estimated time to complete

Show this to a human or audit system before proceeding.

## Phase 2 — Backup Before Destruction

Create a recoverable backup of everything that will be affected.

**Backup quality checklist:**

- ✅ Backup is in a different physical location than the source (different drive, different filesystem, different machine)
- ✅ Backup has been sentinel-verified (Phase 0 applied to the backup destination)
- ✅ Backup integrity can be verified (checksums, test restore, file count)
- ✅ Backup is labeled with timestamp and operation context
- ✅ Backup will survive the destructive operation (not in a subtree that's about to be deleted)

**Test the backup:**

```bash
# Bad: assume backup worked
tar -czf backup.tar.gz /important/data
rm -rf /important/data  # 🔥

# Good: verify backup before destroying source
tar -czf backup.tar.gz /important/data
tar -tzf backup.tar.gz | wc -l  # Count files
mkdir /tmp/restore-test
tar -xzf backup.tar.gz -C /tmp/restore-test
diff -r /important/data /tmp/restore-test/important/data  # Verify content
# Only after diff is clean: rm -rf /important/data
```

## Phase 3 — Execute With Transaction Boundaries

Wrap the destructive operation in a transaction or checkpoint.

**Databases:**
```sql
BEGIN;
DELETE FROM users WHERE inactive_since < '2020-01-01';
-- Verify row count before committing
SELECT COUNT(*) FROM users WHERE inactive_since < '2020-01-01';
-- If count looks right: COMMIT; else: ROLLBACK;
```

**File systems:**
- Use filesystem snapshots (ZFS, Btrfs, LVM)
- Use version control (commit before destructive op)
- Use rename-then-delete (mv to .trash, verify, then rm)

**Cloud resources:**
- Use infrastructure-as-code with state files (Terraform, CloudFormation)
- Take snapshots of VMs/volumes before termination
- Use soft-deletes where available (retention periods)

**The principle:** Every destructive operation should have a well-defined rollback point.

## Phase 4 — Verify Destruction Achieved Intent

After the operation, verify it did what you intended and *only* what you intended.

**Verification checklist:**

- ✅ Positive case: Target data is actually gone/moved/modified
- ✅ Negative case: Non-target data is untouched
- ✅ Side effects: Dependent resources updated correctly (indices rebuilt, caches invalidated, references updated)
- ✅ Audit trail: Operation logged with who, what, when, why

**Example:**

```python
# Intended: delete old logs
before_count = len(os.listdir('/var/log/app'))
subprocess.run(['find', '/var/log/app', '-mtime', '+30', '-delete'])
after_count = len(os.listdir('/var/log/app'))

# Verify: some files deleted, but not all files
assert after_count < before_count, "No files were deleted"
assert after_count > 0, "ALL files were deleted (oops)"

# Verify: recent logs still exist
recent_log = max(Path('/var/log/app').glob('*.log'), key=lambda p: p.stat().st_mtime)
assert recent_log.stat().st_mtime > time.time() - 86400, "Recent log is gone"
```

## Phase 5 — Document For Audit Trail

Record the operation in an immutable audit log.

**Required fields:**

- **Timestamp:** When the operation occurred (UTC)
- **Operator:** Who/what initiated it (user, agent, cron job)
- **Operation:** What was done (delete, move, migrate, purge)
- **Scope:** What data was affected (paths, row counts, resource IDs)
- **Reason:** Why this was done (user request, retention policy, bug fix)
- **Verification:** Evidence the operation succeeded (checksums, row counts)
- **Rollback Info:** How to undo (backup location, snapshot ID)

**For Agent OS Stewardship layer:**

```python
audit_entry = {
    "timestamp": datetime.utcnow().isoformat(),
    "operator": "self-healing-agent",
    "operation": "delete",
    "scope": {"path": "/tmp/corrupted_cache", "size_bytes": 15728640},
    "reason": "Ghidra flagged excessive complexity, cache rebuild required",
    "verification": {"files_deleted": 23, "disk_freed_mb": 15},
    "rollback": {"backup_path": "/backup/corrupted_cache.tar.gz", "checksum": "sha256:..."},
    "stewardship_hash": "sha256:..."  # Chain this to previous audit entries
}
```

## Anti-Patterns

- **"I'll just be careful"** — Human attention is unreliable. Use automation to enforce safety
- **"It's just test data"** — Test data becomes prod data. Treat all data as production
- **"I'll back it up after"** — If the operation fails midway, you have nothing. Backup *before*
- **"I'll fix it if something breaks"** — Destruction is irreversible. There is no "fix it after" for deleted data
- **"Dry run takes too long"** — Recovering from data loss takes longer

## Integration Points

**Agent OS Stewardship Layer:**
- Phase 5 audit trail feeds directly into the SHA256 hash chain
- Constitutional missions can block destructive ops that violate governance rules
- "Trash" system implements Phase 3 (rename-then-delete with retention period)

**Self-Healing Integration:**
- Before self-healing deletes "corrupt" data, Phase 2 ensures backup exists
- Phase 4 verifies the deletion actually solved the problem
- Phase 5 creates evidence for blame assignment if deletion was wrong

**Compliance/Legal:**
- GDPR "right to deletion" requires Phase 5 audit proof that data is actually gone
- SOX/HIPAA require Phase 2 backups before schema migrations
- Financial regulations require Phase 1 dry-run approval before production changes

## Real-World Examples

**Example 1: Database Migration**
```python
# Phase 0: Verify backup destination
sentinel_write("/backup/db_backup_sentinel")
sentinel_read("/backup/db_backup_sentinel")

# Phase 1: Dry run
db.execute("BEGIN; ALTER TABLE users ADD COLUMN email_verified BOOLEAN DEFAULT FALSE; ROLLBACK;")

# Phase 2: Backup
db.dump("/backup/users_before_migration.sql")
verify_backup("/backup/users_before_migration.sql")

# Phase 3: Execute with transaction
db.execute("BEGIN")
db.execute("ALTER TABLE users ADD COLUMN email_verified BOOLEAN DEFAULT FALSE")
row_count = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
assert row_count > 0, "Table is empty after migration"
db.execute("COMMIT")

# Phase 4: Verify
assert "email_verified" in db.get_columns("users")
assert db.execute("SELECT COUNT(*) FROM users WHERE email_verified IS NULL").fetchone()[0] == 0

# Phase 5: Audit
log_to_stewardship({
    "operation": "add_column",
    "table": "users",
    "column": "email_verified",
    "backup": "/backup/users_before_migration.sql",
    "row_count": row_count
})
```

**Example 2: User Account Deletion**
```python
# Phase 0: Verify user exists
user = db.get_user(user_id)
assert user is not None, "User doesn't exist"

# Phase 1: Dry run (show what would be deleted)
dry_run_report = {
    "user_data": user.to_dict(),
    "posts": db.count_posts(user_id),
    "comments": db.count_comments(user_id),
    "storage_mb": db.sum_file_sizes(user_id) / 1024 / 1024
}
logger.info(f"Would delete: {dry_run_report}")
# Wait for human approval

# Phase 2: Backup user data
backup_path = f"/backup/users/{user_id}_{timestamp}.json"
sentinel_verify(backup_path)
with open(backup_path, 'w') as f:
    json.dump(user.to_dict(), f)

# Phase 3: Soft-delete first (rename, don't destroy)
db.execute("UPDATE users SET deleted_at = NOW() WHERE id = ?", [user_id])

# Phase 4: Verify user is hidden but data exists
assert db.get_user(user_id) is None, "User still visible"
assert db.execute("SELECT COUNT(*) FROM users WHERE id = ? AND deleted_at IS NOT NULL", [user_id]).fetchone()[0] == 1

# Phase 5: Audit
log_to_stewardship({
    "operation": "soft_delete_user",
    "user_id": user_id,
    "backup": backup_path,
    "retention_days": 30  # Hard delete after 30 days
})
```

These examples show the pattern: sentinel verification → dry run → backup → transactional execution → verification → audit. Every destructive operation follows this shape.
