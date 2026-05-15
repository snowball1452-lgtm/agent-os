---
name: reverse-engineering
description: Analyze compiled binaries, bytecode, or obfuscated code to understand behavior when source is unavailable. Uses the same five-phase investigative method as live-system-debugging but adapted for static/dynamic analysis of executables.
version: 1.0.0
category: primitives
tags: [security, reverse-engineering, investigative-method, binary-analysis]
---

# Reverse Engineering

**Investigative primitive** for understanding what a binary actually does. Same five-phase structure as `live-system-debugging`, but adapted for compiled artifacts instead of live processes.

## When to Use

- Analyzing malware or suspicious executables
- Understanding closed-source software behavior
- Debugging without source code
- Security audits and vulnerability research
- License compliance verification
- Interoperability reverse engineering

## Bindings (supplied by caller)

- `BINARY_PATHS` — target executables, libraries, or bytecode files
- `LOADER_PATTERN` — how the binary gets loaded (LD_PRELOAD, DYLD_INSERT_LIBRARIES, AppInit_DLLs, JVM classloader)
- `EXECUTION_ARTIFACT` — where to capture runtime behavior (strace log, ltrace log, API monitor, syscall trace, memory dump)
- `AUTO_LOADERS` — any system-level hooks that inject into the binary's execution
- `STATE_STORES` — config files, registry keys, preference files the binary reads

## Phase 0 — Sentinel-Verify Analysis Environment

Before analyzing, prove your tools see what they claim to see.

1. Create a known-good binary (e.g., "hello world" in the same format)
2. Run it through your disassembler/decompiler
3. Verify the output matches expected patterns
4. If not, you're in a virtualization or anti-analysis trap (packer, obfuscator, VM detection)

Common traps: UPX packing, Themida, VMProtect, anti-debugging checks, encrypted sections.

## Phase 1 — Static Inventory Before Dynamic Analysis

Build the map before executing anything.

- **Strings:** Extract all printable strings. Look for: URLs, file paths, registry keys, error messages, function names
- **Imports:** List all external functions the binary calls. Note which DLLs/shared objects
- **Exports:** If it's a library, what does it expose?
- **Sections:** Code, data, resources — note sizes, permissions, entropy (high entropy = packed/encrypted)
- **Metadata:** PE headers, ELF headers, Mach-O load commands, digital signatures, timestamps
- **Disassembly:** Full static disassembly. Look for: main/WinMain/DllMain, string references, suspicious syscalls (process injection, file deletion, network sockets)

**Tool stack:** `strings`, `objdump`, `nm`, `readelf`, `otool`, `dumpbin`, Ghidra, IDA, Binary Ninja, radare2.

**Output:** Complete static profile before any execution.

## Phase 2 — Trace From Runtime Artifact, Not Assumptions

Static analysis is hypothesis. Runtime behavior is ground truth.

Execute the binary in a sandbox with full instrumentation:

- **System calls:** `strace` (Linux), `dtruss` (macOS), Process Monitor (Windows)
- **API calls:** `ltrace`, API Monitor, Frida hooks
- **Network:** Wireshark, tcpdump, capture all connections
- **File system:** What files does it create, read, modify, delete?
- **Registry:** What keys does it touch? (Windows)
- **Memory:** Heap allocations, suspicious RWX pages, shellcode patterns

**Decision matrix:**

- Static analysis shows `DeleteFile("C:\\important.dat")` but runtime never calls it → dead code or conditional path not triggered
- Static shows benign imports but runtime injects into other processes → dynamic loading or shellcode
- Static shows encryption but runtime talks plaintext → key is embedded or derived from environment
- Static and runtime match → understanding is correct, proceed to Phase 3

## Phase 3 — Isolate One Behavior at a Time

Complex binaries have multiple behaviors. Analyze them separately.

1. Identify distinct behaviors from Phase 2 (e.g., "network beaconing", "file encryption", "privilege escalation")
2. For each behavior:
   - Isolate the code responsible (function addresses, basic blocks)
   - Trace data flow (where does the input come from? where does output go?)
   - Identify trigger conditions (time-based? environment variable? mutex presence?)
3. Change one thing per experiment:
   - Patch a single jump to disable one behavior
   - Modify one string to test if it's actually used
   - Inject one hook to log intermediate values

**Anti-pattern:** Changing multiple things and losing track of causality.

## Phase 4 — Document Before Deeper Analysis

Before diving into complex algorithms, document what you know.

- **Architecture diagram:** Show modules, their interactions, data flow
- **Function map:** Name every significant function based on behavior
- **IOCs:** File paths, registry keys, network indicators, mutex names
- **Kill chain:** If malicious, document the attack sequence

This serves two purposes:
1. Prevents losing context when analysis gets deep
2. Enables team collaboration (or your future self)

## Phase 5 — Verify Understanding With Reproduction

After analysis: can you write a detection rule, an emulator, or a patch that demonstrates your understanding?

- **Detection:** YARA rule, Sigma rule, IDS signature that reliably identifies this binary
- **Emulation:** Reimplementation of key algorithms (encryption, unpacking, protocol)
- **Patch:** Binary modification that changes behavior in predicted ways (disable malicious function, bypass license check)

If your detection triggers on unrelated binaries, or your patch breaks functionality you didn't predict, your understanding is incomplete. Return to Phase 2.

## Integration Points

**Ghidra Self-Healing:** When Ghidra flags suspicious code patterns:
1. Use this primitive to analyze what the code actually does at runtime
2. Determine if the pattern is genuinely dangerous or a false positive
3. If dangerous, Phase 3 isolates it for surgical removal
4. Phase 5 verifies the removal didn't break legitimate functionality

**Security Audit Pipeline:**
- Phase 1 output feeds into vulnerability scanners
- Phase 2 runtime traces feed into behavioral analysis
- Phase 5 produces detection signatures for deployment
