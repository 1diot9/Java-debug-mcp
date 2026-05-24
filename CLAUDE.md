# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Build & Run Commands

```bash
mvn test                # Run all tests (unit + integration)
mvn package             # Build fat JAR → target/java-debug-mcp-0.1.0-SNAPSHOT-all.jar
mvn exec:java           # Run MCP server directly (listens on stdio)
```

The fat JAR is the artifact used by Claude Code. After code changes, always `mvn package` before testing with an MCP client.

**JDK requirement:** Java 17+. The `--add-modules jdk.jdi` flag is required for both compilation and runtime (configured in pom.xml).

**Run script:** `scripts/run-mcp.bat` launches the fat JAR with the required `--add-modules jdk.jdi` flag. The JDK path is hardcoded in the script.

## Architecture

This is an MCP server that exposes JDWP debugging capabilities to AI clients over stdio JSON-RPC. It uses the official Java MCP SDK (`io.modelcontextprotocol.sdk:mcp`) and `jdk.jdi` for JVM debugging.

### Four-Layer Design

1. **MCP Tool Layer** (`mcp/OfficialMcpServerBootstrap.java`) — Registers 14 MCP tools with the SDK, handles argument parsing from JSON-RPC, and serializes results. Each tool method extracts parameters, delegates to `DebugSessionManager`, and returns a `Map<String, Object>`.

2. **Debug Session Layer** (`debug/DebugSessionManager.java`) — Manages a single active debug session. The inner `DebugSession` class owns the JDI event pump thread, state machine, breakpoint registry, and object handle store.

3. **JDI Adapter Layer** (within `DebugSessionManager`) — Wraps JDI connectors, event requests, and event processing. Handles pending breakpoints (resolved on `ClassPrepareEvent`), one-shot step requests, and exception breakpoints.

4. **Value Formatting Layer** (`debug/ValueFormatter.java`) — Converts JDI `Value` objects to structured JSON. Includes `ObjectHandleRegistry` which assigns string handles (`obj-1`, `obj-2`, ...) to `ObjectReference` instances for incremental, non-recursive inspection.

### Session State Machine

States: `ATTACHED → RUNNING → SUSPENDED → TERMINATED/ERROR`

Key behaviors:
- `debug_resume` and `debug_step` block until the next stop event (via `CompletableFuture<StopEventData>`), rather than returning immediately.
- Only suspended threads can be inspected for stack frames and locals.
- Step requests are one-shot — created, then deleted after the event fires.
- Object handles are invalidated on detach or target termination.
- All state transitions are guarded by `synchronized(stateLock)`.

### Threading

- JDI event pump runs on a daemon thread (`jdwp-event-pump`).
- `CompletableFuture` bridges the event pump to blocking `resume`/`step` calls from the MCP tool layer.

## MCP Tools (14)

| Category | Tools |
|----------|-------|
| Session | `debug_attach`, `debug_detach`, `debug_status` |
| Breakpoints | `debug_set_breakpoint`, `debug_remove_breakpoint`, `debug_list_breakpoints` |
| Execution | `debug_resume`, `debug_step` (into/over/out) |
| Inspection | `debug_list_threads`, `debug_get_stack`, `debug_get_locals`, `debug_inspect_object` |
| Exception | `debug_enable_exception_breakpoint`, `debug_clear_exception_breakpoint` |

`debug_inspect_object` uses `objectHandleId` for step-by-step object exploration rather than recursive expansion.

## Testing

- **Unit tests:** `ValueFormatterTest` — value formatting edge cases.
- **Integration tests:** `DebugSessionManagerIntegrationTest` — spawns a real JVM subprocess with JDWP enabled (`-agentlib:jdwp=transport=dt_socket,server=y,suspend=n`), tests attach/breakpoint/step/locals/exception flows end-to-end.
- **Test fixture:** `SampleDebuggee.java` — the debug target process for integration tests.

## Important Conventions

- Logging uses `slf4j-nop` (silent) to avoid polluting the stdio transport. Never print to stdout — it corrupts the JSON-RPC stream.
- All tool responses return `Map<String, Object>` with structured JSON + text rendering.
- The design doc is at `docs/java-debug-mcp-design.md`.
- README is written in Chinese; code comments are minimal.
