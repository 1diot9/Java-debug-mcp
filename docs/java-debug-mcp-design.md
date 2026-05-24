# Java Remote Debug MCP Design

## 1. Background
This service lets an AI client connect to a remote JVM debug port, set breakpoints, control stepping, and read stack and variable data for dynamic vulnerability validation when the exploitation chain is already known.

The first version is designed as a structured debug control plane rather than a full IDE debugger.

## 2. Goals And Boundaries
### Goals
- Attach to a JDWP-enabled JVM over socket.
- Set and remove line breakpoints.
- Resume execution and perform `step into`, `step over`, and `step out`.
- Read threads, stack frames, local variables, and object fields.
- Break on exceptions to capture propagation and failure points.

### Out Of Scope
- Expression evaluation.
- Variable mutation.
- Method invocation in the target JVM.
- Multi-target and multi-session orchestration.

## 3. Protocol Reference
The design references Oracle's JDWP documentation:
- https://docs.oracle.com/javase/8/docs/technotes/guides/jpda/jdwp-spec.html
- https://docs.oracle.com/javase/8/docs/platform/jpda/jdwp/jdwp-protocol.html

Implementation uses JDI on top of JDWP, but internal behavior follows JDWP semantics:
- Attach mode relies on JDWP handshake semantics.
- Stop processing is modeled around composite debug events.
- Suspend policy is treated as protocol state, not a UI flag.
- Step commands map to JDWP step depth with line granularity.
- Protocol and target failures must be mapped to stable MCP errors.

## 4. Architecture
The service is split into four layers:

1. MCP tool layer
Handles `initialize`, `tools/list`, and `tools/call` over stdio JSON-RPC and exposes the debug tools to the AI.

2. Debug session layer
Maintains a single active session, its lifecycle, active suspended thread, last stop event, breakpoints, and object handles.

3. JDI adapter layer
Wraps JDI connectors, requests, and events so the tool layer does not depend on low-level debugger objects.

4. State and safety layer
Enforces single-session behavior, running versus suspended state transitions, timeout handling, and restricted capabilities.

## 5. Session State Machine
Session states:
- `disconnected`
- `attached`
- `running`
- `suspended`
- `terminated`
- `error`

Rules:
- Only suspended threads can be inspected for stack frames and local variables.
- `debug_resume` and `debug_step` both wait for the next stop event instead of returning immediately.
- Step requests are created as one-shot requests and deleted after the event arrives.
- Breakpoints on unloaded classes stay pending until `ClassPrepareEvent`.
- Object handles are invalid after detach or target termination.

## 6. MCP Tools
### Session control
- `debug_attach(host, port, timeoutMs)`
- `debug_detach()`
- `debug_status()`

### Breakpoint control
- `debug_set_breakpoint(className, line, suspendPolicy?)`
- `debug_remove_breakpoint(breakpointId)`
- `debug_list_breakpoints()`

### Execution control
- `debug_resume(waitTimeoutMs?)`
- `debug_step(kind, threadId?, waitTimeoutMs?)`

### Inspection
- `debug_list_threads()`
- `debug_get_stack(threadId?, maxFrames?)`
- `debug_get_locals(threadId?, frameIndex)`
- `debug_inspect_object(objectHandleId, maxFields?)`

### Exception handling
- `debug_enable_exception_breakpoint(caught?, uncaught?, classFilter?)`
- `debug_clear_exception_breakpoint()`

All tool responses return structured JSON and a text rendering for MCP compatibility.

## 7. Error And Safety Model
Important constraints:
- Only explicit attach targets are allowed.
- No implicit resume is performed.
- No variable writes or target-side method calls are enabled.
- All execution tools require timeouts.
- A suspended thread is required for frame and local inspection.

Representative error mappings:
- target VM gone -> `target_terminated`
- invalid thread -> `invalid_thread`
- thread not suspended -> `thread_not_suspended`
- invalid object handle -> `invalid_object`
- unsupported capability -> `capability_not_supported`

## 8. Testing Plan
### Unit tests
- Value formatting for nulls, primitives, strings, arrays, and object handles.
- Breakpoint registration and pending breakpoint state transitions.

### Integration tests
- Attach to a local JDWP sample JVM.
- Hit a loaded-class breakpoint.
- Resolve a pending breakpoint after class prepare.
- Step into, over, and out from a suspended thread.
- Read stack frames and locals.
- Inspect object handles and array values.
- Capture exception events.

### Vulnerability validation flow
- Break at source entry.
- Step through propagation.
- Inspect data before sink invocation.
- Stop on exception if the chain fails early.

## 9. Current Implementation Notes
The current implementation uses:
- Java 17
- Maven
- `jdk.jdi`
- Jackson for JSON-RPC and MCP payload handling

Main classes:
- `com.example.javadebugmcp.Main`
- `com.example.javadebugmcp.mcp.McpServer#run`
- `com.example.javadebugmcp.debug.DebugSessionManager#attach`
- `com.example.javadebugmcp.debug.DebugSessionManager.DebugSession#pumpEvents`
- `com.example.javadebugmcp.debug.DebugSessionManager.DebugSession#step`

## 10. Defaults
- Single active debug session.
- Socket attach only.
- Event-thread suspension for breakpoints and steps.
- Line-based stepping.
- Structured JSON responses optimized for AI analysis.
