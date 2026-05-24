# Java Debug MCP 精简改进清单

本文只保留对 MCP / Agent 调试最有用、同时不会明显加重工具复杂度的能力。

设计原则：

- 优先补强断点语义和调试闭环，而不是补齐 IDE 级 UI 能力
- 优先做通用、高频、低耦合的能力
- 避免引入完整 DAP 适配层、JDT 工程模型、复杂源码解析链路

状态说明：

- `[ ]` 未开始
- `[x]` 已完成

## P0 核心能力

### 1. 条件断点、命中次数、日志断点

这是最值得补的能力。它能显著减少“断太多次”和“只能硬停线程”的问题，对漏洞验证、问题定位、批量自动化调试都很有用。

- [ ] 为行断点增加 `condition`
- [ ] 为行断点增加 `hitCount`
- [ ] 为行断点增加 `logMessage`
- [ ] 断点命中后先评估条件，再决定停住还是自动继续
- [ ] 日志断点只输出信息，不中断执行
- [ ] 为条件表达式失败返回清晰错误，例如编译失败、结果不是布尔值
- [ ] 为以上能力补充测试

关联代码：

- 当前 MCP: `com.example.javadebugmcp.debug.DebugSessionManager.DebugSession#setBreakpoint`
- 当前 MCP: `com.example.javadebugmcp.debug.DebugSessionManager.DebugSession#pumpEvents`
- 当前 MCP: `com.example.javadebugmcp.debug.ExpressionEvaluator#evaluate`
- Microsoft 参考: `com.microsoft.java.debug.core.adapter.handler.SetBreakpointsRequestHandler#handle`
- Microsoft 参考: `com.microsoft.java.debug.core.adapter.handler.SetBreakpointsRequestHandler#handleEvaluationResult`

### 2. 数据断点 / Watchpoint

如果目的是“找出某个字段是谁改的”，watchpoint 的价值非常高，而且它是 JDI 原生能力，不需要引入太重的上层体系。

- [ ] 增加字段修改断点
- [ ] 增加字段读取断点
- [ ] 支持 `read` / `write` / `readWrite`
- [ ] 支持 `className + fieldName` 设置方式
- [ ] 为 watchpoint 增加 `condition`
- [ ] 为 watchpoint 增加 `hitCount`
- [ ] 在事件结果中明确区分 `data_breakpoint`
- [ ] 提供 watchpoint 的查询和删除接口
- [ ] 为以上能力补充测试

关联代码：

- 当前 MCP: `com.example.javadebugmcp.debug.DebugSessionManager.DebugSession#pumpEvents`
- Microsoft 参考: `com.microsoft.java.debug.core.Watchpoint#install`
- Microsoft 参考: `com.microsoft.java.debug.core.adapter.handler.SetDataBreakpointsRequestHandler#handle`

### 3. 异常断点过滤增强

当前异常断点已经可用，但筛选能力偏弱。对 MCP 来说，不需要做得很全，但至少要能减少框架噪音。

- [ ] 在现有 `caught / uncaught / classFilter` 之外增加 `classExclusionFilters`
- [ ] 支持按异常类型过滤，例如只断某几个异常类
- [ ] 支持“只看业务包、跳过框架包”的配置方式
- [ ] 为以上能力补充测试

关联代码：

- 当前 MCP: `com.example.javadebugmcp.debug.DebugSessionManager.DebugSession#enableExceptionBreakpoint`
- Microsoft 参考: `com.microsoft.java.debug.core.DebugSession#setExceptionBreakpoints`

## P1 高价值轻量增强

### 4. 方法断点补充条件和命中次数

当前 MCP 的方法断点已经支持 `entry / exit / both`，这已经够实用了。继续补 `condition` 和 `hitCount` 即可，不需要扩展更多复杂形态。

- [ ] 为方法断点增加 `condition`
- [ ] 为方法断点增加 `hitCount`
- [ ] 方法事件命中后支持条件过滤
- [ ] 为以上能力补充测试

关联代码：

- 当前 MCP: `com.example.javadebugmcp.debug.DebugSessionManager.DebugSession#setMethodBreakpoint`
- 当前 MCP: `com.example.javadebugmcp.debug.DebugSessionManager.DebugSession#pumpEvents`
- Microsoft 参考: `com.microsoft.java.debug.core.MethodBreakpoint#install`
- Microsoft 参考: `com.microsoft.java.debug.core.adapter.handler.SetFunctionBreakpointsRequestHandler#handle`

### 5. 变量查看做小幅增强，不做重型对象浏览器

对 MCP 来说，没有必要照搬 IDE 那套变量树。只要把最影响调试效率的点补上即可。

- [ ] 在局部变量结果中补充 `this`
- [ ] 对数组支持分页读取，而不只是头部截断
- [ ] 对对象字段支持分页读取
- [ ] 为常见集合提供轻量逻辑视图，例如 `List` 长度、`Map` 大小
- [ ] 保留当前 `inspectObject` 风格，不扩展成完整变量引用树
- [ ] 为以上能力补充测试

关联代码：

- 当前 MCP: `com.example.javadebugmcp.debug.DebugSessionManager.DebugSession#getLocals`
- 当前 MCP: `com.example.javadebugmcp.debug.DebugSessionManager.DebugSession#inspectObject`
- 当前 MCP: `com.example.javadebugmcp.debug.ValueFormatter#inspectObject`
- Microsoft 参考: `com.microsoft.java.debug.core.adapter.handler.VariablesRequestHandler#handle`
- Microsoft 参考: `com.microsoft.java.debug.core.adapter.variables.JavaLogicalStructureManager#getLogicalStructure`

### 6. 表达式求值做稳定性增强，不引入完整 JDT 求值体系

当前表达式求值已经具备基础实用性。对 MCP 而言，更合适的是继续提升稳定性和错误可读性，而不是引入完整 Eclipse/JDT 依赖链。

- [ ] 为表达式求值增加编译缓存
- [ ] 区分常见错误类型，例如线程未挂起、表达式非法、方法调用异常
- [ ] 增加轻量 `invokeMethod` 工具，覆盖高频方法调用场景
- [ ] 保持当前求值器路线，不引入完整 JDT 求值引擎
- [ ] 为以上能力补充测试

关联代码：

- 当前 MCP: `com.example.javadebugmcp.debug.DebugSessionManager.DebugSession#evaluateExpression`
- 当前 MCP: `com.example.javadebugmcp.debug.ExpressionEvaluator#evaluate`
- Microsoft 参考: `com.microsoft.java.debug.plugin.internal.eval.JdtEvaluationProvider#evaluate`
- Microsoft 参考: `com.microsoft.java.debug.plugin.internal.eval.JdtEvaluationProvider#invokeMethod`

## P2 维护性改进

### 7. 清理源码中的乱码和拆分超大类

这类工作对外部功能没有直接增益，但能降低后续继续补功能的成本。

- [ ] 清理源码中的乱码注释
- [ ] 将 `DebugSessionManager.DebugSession` 继续拆分
- [ ] 将断点、事件、值格式化逻辑拆到独立类
- [ ] 为工具入参与返回结构补充更明确的文档

关联代码：

- 当前 MCP: `com.example.javadebugmcp.debug.DebugSessionManager`
- 当前 MCP: `com.example.javadebugmcp.debug.ValueFormatter`
- 当前 MCP: `com.example.javadebugmcp.debug.ExpressionEvaluator`

## 明确不优先做的能力

这些能力并不是没价值，而是对 MCP 来说偏重，当前阶段应避免拉高复杂度。

- [ ] 不优先做完整 DAP 兼容层
- [ ] 不优先做完整源码断点位置解析
- [ ] 不优先做完整变量引用树和 IDE 式对象浏览器
- [ ] 不优先做 `step into targets`
- [ ] 不优先做 `restart frame`
- [ ] 不优先做 launch / terminate 全流程
- [ ] 不优先做 virtual thread 专项支持
- [ ] 不优先做多会话体系

## 建议实施顺序

- [ ] 第一阶段：条件断点、命中次数、日志断点
- [ ] 第二阶段：数据断点 / watchpoint
- [ ] 第三阶段：异常断点过滤增强 + 方法断点条件/命中次数
- [ ] 第四阶段：轻量变量增强 + 轻量 `invokeMethod`
- [ ] 第五阶段：源码清理与结构拆分
