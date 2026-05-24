# Java Debug MCP 精简改进清单

本文基于 `java-debug-mcp-improvement-checklist22.md` 进一步收敛，只保留对 MCP / Agent 调试最有用、同时不会明显加重工具复杂度的能力。

目标：优先服务“远程附加、命中确认、快速定位、低成本观察”这类场景，而不是扩展成 IDE 级调试协议。

设计原则：

- 优先补强断点语义和调试闭环，而不是补齐 IDE 级 UI 能力
- 优先做通用、高频、低耦合的能力
- 避免引入完整 DAP 适配层、JDT 工程模型、复杂源码解析链路

状态说明：

- `[ ]` 未开始
- `[x]` 已完成

## P0 核心能力

### 1. 条件断点、命中次数、日志断点
- [x] 为 `debug_set_breakpoint` 增加 `condition` 参数
- [x] 为 `debug_set_breakpoint` 增加 `hitCount` 参数
- [x] 为 `debug_set_breakpoint` 增加 `logMessage` 参数
- [x] 断点命中后先评估条件，再决定停住还是自动继续
- [x] 日志断点只记录消息，不挂起线程
- [x] 将日志断点事件纳入 `debug_get_events`
- [x] 为以上能力补充集成测试
- [x] 完成真实服务验证
- [x] 条件表达式执行失败时，进一步统一错误结构与可读性

当前状态：
- [x] 已实现于 `OfficialMcpServerBootstrap#toolSpecifications`
- [x] 已实现于 `DebugSessionManager#setBreakpoint`
- [x] 已实现于 `DebugSessionManager.DebugSession#setBreakpoint`
- [x] 已实现于 `DebugSessionManager.DebugSession#pumpEvents`
- [x] 已实现于 `DebugSessionManager.DebugSession#handleBreakpointEvent`
- [x] 已实现于 `ExpressionEvaluator#evaluate`
- [x] 已覆盖测试 `NewFeaturesIntegrationTest#conditionalBreakpointStopsOnlyWhenConditionMatches`
- [x] 已覆盖测试 `NewFeaturesIntegrationTest#hitCountBreakpointStopsOnNthHit`
- [x] 已覆盖测试 `NewFeaturesIntegrationTest#logpointRecordsMessageAndKeepsRunning`

关联代码：

- 当前 MCP: `OfficialMcpServerBootstrap#toolSpecifications`
- 当前 MCP: `DebugSessionManager#setBreakpoint`
- 当前 MCP: `DebugSessionManager.DebugSession#setBreakpoint`
- 当前 MCP: `DebugSessionManager.DebugSession#pumpEvents`
- 当前 MCP: `DebugSessionManager.DebugSession#handleBreakpointEvent`
- 当前 MCP: `ExpressionEvaluator#evaluate`

### 2. 更稳定的挂起线程定位
- [x] 在 `debug_get_events` 中补充更直接的线程与断点关联信息
- [x] 为“最近一次停止事件”提供轻量查询接口，减少先查事件再查线程的往返
- [x] 在线程列表中突出显示最近一次命中断点的线程

关联代码：

- 当前 MCP: `OfficialMcpServerBootstrap#toolSpecifications`
- 当前 MCP: `DebugSessionManager#getEvents`
- 当前 MCP: `DebugSessionManager#getLastStopEvent`
- 当前 MCP: `DebugSessionManager#listThreads`
- 当前 MCP: `DebugSessionManager.DebugSession#getEvents`
- 当前 MCP: `DebugSessionManager.DebugSession#getLastStopEvent`
- 当前 MCP: `DebugSessionManager.DebugSession#listThreads`
- 当前 MCP: `DebugSessionManager.DebugSession#pumpEvents`

### 3. 轻量异常断点增强
- [x] 在现有异常断点基础上补充异常类过滤
- [x] 支持只看 caught 或 uncaught 的更清晰返回信息
- [x] 在事件中带出异常类型、抛出位置、线程信息

关联代码：

- 当前 MCP: `OfficialMcpServerBootstrap#toolSpecifications`
- 当前 MCP: `DebugSessionManager#enableExceptionBreakpoint`
- 当前 MCP: `DebugSessionManager.DebugSession#enableExceptionBreakpoint`
- 当前 MCP: `DebugSessionManager.DebugSession#handleExceptionEvent`
- 当前 MCP: `DebugSessionManager.DebugSession#matchesExceptionBreakpointFilters`
- 当前 MCP: `StopEventData#fromException`
- 当前 MCP: `DebugSessionManager.DebugSession#pumpEvents`

## P1 高价值补充

### 4. 断点状态可观测性
- [x] 在断点查询结果中补充 `condition`、`hitCount`、`logMessage`
- [x] 明确区分普通断点、条件断点、日志断点
- [x] 对 pending 断点返回更清晰的类加载状态说明

关联代码：

- 当前 MCP: `DebugSessionManager.DebugSession#listAllBreakpoints`
- 当前 MCP: `ManagedBreakpoint#asMap`
- 当前 MCP: `ManagedMethodBreakpoint#asMap`

### 5. 表达式求值体验优化
- [x] 为常见求值失败场景补充可读错误提示
- [x] 在文档中明确表达式能力边界，避免用户把它当成完整 REPL
- [x] 为日志断点变量插值失败提供可诊断信息

关联代码：

- 当前 MCP: `OfficialMcpServerBootstrap#toolSpecifications`
- 当前 MCP: `DebugSessionManager#evaluateExpression`
- 当前 MCP: `DebugSessionManager.DebugSession#evaluateExpression`
- 当前 MCP: `DebugSessionManager.DebugSession#handleBreakpointEvent`
- 当前 MCP: `DebugSessionManager.DebugSession#renderLogMessage`
- 当前 MCP: `ExpressionEvaluator#evaluate`
- 已覆盖测试 `DebugSessionManagerIntegrationTest#evaluateExpressionReturnsReadableErrorForUnknownIdentifier`
- 已覆盖测试 `NewFeaturesIntegrationTest#conditionalBreakpointFailureIncludesReadableExpressionContext`
- 已覆盖测试 `NewFeaturesIntegrationTest#logpointInterpolationFailureAddsDiagnosticsWithoutSuspending`

边界说明：

- 仅支持单条 Java 表达式，不支持语句、赋值、lambda、代码块
- 方法调用会在目标 JVM 内执行，适合只读观察，不应假定为无副作用 REPL
- 无本地变量表时，参数名可能不可见，应使用 `argN` / `pN` / `paramN`
- 日志断点中的 `{expr}` 插值失败时，不中断线程；事件中会附带 `interpolationErrors`

### 6. 方法断点补充条件和命中次数
- [x] 为方法断点增加 `condition`
- [x] 为方法断点增加 `hitCount`
- [x] 方法事件命中后支持条件过滤
- [x] 为以上能力补充测试

关联代码：

- 当前 MCP: `OfficialMcpServerBootstrap#toolSpecifications`
- 当前 MCP: `DebugSessionManager#setMethodBreakpoint`
- 当前 MCP: `DebugSessionManager.DebugSession#setMethodBreakpoint`
- 当前 MCP: `DebugSessionManager.DebugSession#pumpEvents`
- 当前 MCP: `DebugSessionManager.DebugSession#handleMethodEvent`
- 当前 MCP: `DebugSessionManager.DebugSession#findManagedMethodBreakpoint`
- 当前 MCP: `ManagedMethodBreakpoint#shouldStopOnCurrentHit`
- 当前 MCP: `ManagedMethodBreakpoint#matches`
- 当前 MCP: `ManagedMethodBreakpoint#asMap`
- 已覆盖测试 `NewFeaturesIntegrationTest#methodBreakpointConditionStopsOnlyWhenConditionMatches`
- 已覆盖测试 `NewFeaturesIntegrationTest#methodBreakpointHitCountStopsOnNthHit`

## P2 暂不优先

### 7. 不建议当前阶段引入的重型能力
- [ ] watchpoint 字段访问/修改断点
- [ ] 方法返回值捕获与复杂方法断点扩展
- [ ] 多条件组合断点 UI 级能力
- [ ] 复杂变量格式化、富对象渲染、IDE 风格变量树
- [ ] 断点模板、工作区会话持久化、批量工程配置

这些能力并非没有价值，而是当前对 MCP/Agent 的收益不如前面的轻量增强，且会明显增加状态管理、协议复杂度和测试成本。

## 建议实施顺序

- [x] 第一阶段：条件断点、命中次数、日志断点
- [x] 第二阶段：最近停止事件与线程关联信息
- [x] 第三阶段：轻量异常断点增强
- [x] 第四阶段：方法断点条件/命中次数
- [x] 第五阶段：表达式求值可读性补强

## 本次更新结论

- [x] 第一阶段能力已完成
- [x] 第二阶段能力已完成
- [x] 第三阶段能力已完成
- [x] 第四阶段能力已完成
- [x] 第五阶段能力已完成
- [x] 集成测试已通过
- [x] 已在真实远程调试目标上验证可用
- [ ] 后续继续控制范围，避免演变为重型 IDE 调试协议
