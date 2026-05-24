# Repository Guidelines

## Project Structure & Module Organization
This repository is a Maven multi-module build for the Java Debug Server used by VS Code and Eclipse JDT LS integrations.

- `com.microsoft.java.debug.core/`: core debugger logic, protocol handling, adapters, and JDI integration.
- `com.microsoft.java.debug.plugin/`: Eclipse plugin wrapper and entrypoints such as `JavaDebugServer`.
- `com.microsoft.java.debug.repository/`: p2 repository packaging metadata.
- `com.microsoft.java.debug.target/`: target platform definition for Tycho builds.
- `com.microsoft.java.debug.test/`: test fixtures and sample projects used by integration-style scenarios.
- `scripts/`: release and maintenance scripts.

Java sources live under `src/main/java`; tests live under `src/test/java`.

## Build, Test, and Development Commands
Use the Maven wrapper from the repository root.

- `./mvnw clean verify -U` or `mvnw.cmd clean verify`: full multi-module build plus tests.
- `./mvnw checkstyle:check` or `mvnw.cmd checkstyle:check`: run style checks from `check_style.xml`.
- `./mvnw -pl com.microsoft.java.debug.core test`: run only core module unit tests.
- `./mvnw -pl com.microsoft.java.debug.plugin package -DskipTests`: build the plugin jar quickly.

CI runs `verify` and `checkstyle` on Linux, Windows, and macOS with JDK 21. Keep local builds aligned with that baseline.

## Coding Style & Naming Conventions
Code is Java 11-compatible and validated by Checkstyle. Follow 4-space indentation, LF line endings, no tabs, and keep Java lines within 160 characters. Public APIs should include Javadoc when meaningful. Use lower-camel-case for methods, fields, parameters, and locals; use PascalCase for types; keep package names lowercase, e.g. `com.microsoft.java.debug.core.adapter`.

## Testing Guidelines
Tests use JUnit 4 and are concentrated in `com.microsoft.java.debug.core/src/test/java`. Name test classes `*Test.java` and keep helper fixtures near the tests that use them. Add or update tests whenever debugger behavior, protocol mapping, or formatter logic changes.

## Commit & Pull Request Guidelines
This workspace snapshot does not include `.git` history, so no local commit convention can be extracted. Use short imperative commit subjects, such as `Fix breakpoint resolution for lambda methods`. Keep one logical change per commit when practical.

PRs should explain the behavior change, list affected modules, include test evidence (`mvnw ... verify`, targeted module tests, or Checkstyle), and link the related issue. For protocol or user-visible debugging changes, include a brief repro or request/response example.

## Security & Configuration Tips
Do not file security issues publicly; follow `SECURITY.md` and report through MSRC. Do not commit local IDE state, downloaded target artifacts, or ad hoc debug logs.
