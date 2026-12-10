# Repository Guidelines

## Project structure

The root Maven project builds a Java 17 MCP server that connects to a target JVM over JDWP. Application code lives in `src/main/java/com/example/javadebugmcp/`. Start in `mcp/DebugToolSpecifications.java` for tool names, schemas, and defaults. Follow the handler into `debug/DebugSessionManager.java` for session and breakpoint behavior or `debug/ExpressionEvaluator.java` for expression semantics.

Tests mirror the package layout under `src/test/java/`. The `fixture/SampleDebuggee.java` class provides the target JVM for integration tests. Design notes live in `docs/`. The separate `java-debug-main/` source tree has its own build.

## Build, test, and run

Run commands from the repository root. Use a full JDK 17 and Maven 3.6 or newer. Check `mvn -version` before building, especially on machines where Java 8 is the default.

- `mvn test` runs the unit and JDWP integration tests.
- `mvn "-Dtest=DebugSessionManagerIntegrationTest" test` runs the session tests alone.
- `mvn package` runs tests and builds `target/java-debug-mcp-0.1.0-SNAPSHOT-all.jar`.
- `cmd /c scripts\run-mcp.bat` starts the packaged server on Windows. Check the script’s `JAVA_EXE` path and rebuild the JAR after source changes.

## Coding style and naming

Use four spaces, same-line opening braces, `PascalCase` class names, and `lowerCamelCase` methods and variables. Name MCP tools with the `debug_` prefix, such as `debug_get_stack`. Reserve server stdout for MCP JSON-RPC and send diagnostics to stderr. Keep Windows batch scripts ASCII-only.

## Testing guidelines

Use JUnit Jupiter. Name unit tests `*Test` and debugger integration tests `*IntegrationTest`. The integration suite launches `java.exe` on a loopback port. Preserve fixture breakpoint markers when moving code because tests locate executable lines by marker text. For evaluation changes, assert the returned value or error at a real breakpoint. Bound waits and clean up child JVMs and temporary files.

## Commits and pull requests

The available history contains only `First Commit`. Use a short imperative subject, for example `Cancel queued expression evaluations on timeout`. In a PR, identify the affected MCP tool, describe the observable change, and list the test commands you ran. Link a related issue when available. For protocol changes, include a small example request and expected response.
