# SuperBizAgent 面试话术

---

## 一、30秒项目介绍

> "我独立开发了一个智能运维 Agent 系统 SuperBizAgent，基于 Python + LangGraph + FastAPI。核心能力是**三个 Agent 各司其职**：知识库 Agent 做 RAG 检索问答，对话 Agent 做 ReAct 工具调用，运维 Agent 做 Planner-Executor-Reporter 多阶段自动告警排查。向量库做了 Milvus → Milvus-Lite → NumPy 三级自适应降级，Mock 和真实模式可切换，SSE 流式输出加前端 Web 界面。"

---

## 二、技术栈

| 层级 | 技术选型 | 为什么选它 |
|------|---------|-----------|
| Agent编排 | LangGraph 0.2 StateGraph | 节点可独立配置model参数，决定路由逻辑显式可控 |
| LLM | 通义千问 qwen-plus (OpenAI兼容) | DashScope免费额度，兼容接口零切换成本 |
| Embedding | DashScope text-embedding-v4 | 1024维，中文效果好，和LLM同一个平台 |
| 向量数据库 | pymilvus → milvus-lite → NumPy | 三级自适应，有Docker用Milvus，没Docker也能跑 |
| 后台框架 | FastAPI + sse-starlette | 原生异步，SSE流式支持好 |
| 文档分片 | 自实现Markdown感知分片器 | 标题优先 > 段落优先 > 字符截断，重叠100字符 |
| 日志源 | Mock / 腾讯云CLS (TC3-HMAC-SHA256签名) | 可切换，真实环境有完整鉴权 |
| 告警源 | Mock / Prometheus HTTP API | 可切换，直接调 REST API |

---

## 三、项目架构详解

```
┌──────────────────────────────────────────────────┐
│               Web UI (HTML/CSS/JS)                │
├─────────────────┬────────────────┬────────────────┤
│   知识库Agent    │   对话Agent     │   运维Agent    │
│   /api/knowledge│ /api/chat_stream│  /api/ai_ops  │
│                 │                │               │
│  纯RAG管道      │  ReAct + 5工具  │  Planner→     │
│  检索→生成      │  Thought→Action │  Executor→    │
│  无工具调用     │  →Observation   │  Reporter     │
├─────────────────┴────────────────┴────────────────┤
│                工具层 (5个 Tool)                   │
│  时间 | RAG检索 | Prometheus告警 | CLS日志 | 主题列表 │
├──────────────────────────────────────────────────┤
│   向量库: Milvus → Milvus-Lite → NumPy 自适应      │
│   LLM: 通义千问 (OpenAI兼容接口)                   │
└──────────────────────────────────────────────────┘
```

### 三个Agent的设计逻辑

**知识库Agent — 给"需要准确引用来源"的场景**
- 数据流：用户提问 → Embedding → 余弦相似度检索 Top-3 → 拼接上下文 → LLM生成
- 不走 ReAct 循环，不需要工具调用，就是传统的 RAG 管道
- 适用场景：查运维手册、故障处理流程、公司内部文档
- 特点：响应快，每次都展示引用来源，零幻觉

**对话Agent — 给"灵活交互"的场景**
- 数据流：用户提问 → LLM思考 → 决定调哪个工具 → 工具返回结果 → LLM再思考 → 最终回复
- 5个工具全部可用，Agent 自主决定调用顺序和组合
- SSE 流式输出，用户能实时看到工具调用过程（🔧调了什么工具，📋返回了什么数据）
- 适用场景：查时间、查告警状态、查日志、混合查询

**运维Agent — 给"复杂多步排查"的场景**
- 数据流：启动 → Planner制定第1步 → Executor执行 → Planner看结果决定第2步 → ... → FINISH → Reporter生成报告
- 三个节点各用独立的 LLM 参数：Planner (max_tokens=512, 限制发散)，Executor (temperature=0.1, 确定性工具调用)，Reporter (max_tokens=4000, 长报告)
- 7步硬上限防止死循环
- 适用场景：收到Prometheus告警后自动排查CPU高、内存泄漏、响应慢等

---

## 四、高频面试题及回答

### Q1：为什么用 LangGraph 而不用 LangChain 的 AgentExecutor？

> "LangChain 的 AgentExecutor 是一个黑盒 while 循环。我没办法在中间插入自定义决策逻辑，也没法精确控制 SSE 推哪些中间状态。LangGraph 的 StateGraph 让我把排查流程建模成显式的有向图——三个节点（Planner / Executor / Reporter），两个条件边（根据 Planner 输出的 DECISION 字段路由），每个节点独立设置 model 参数。而且 `stream_mode='updates'` 能拿到每个节点产出的增量，推给前端做流式展示。"

### Q2：你做了三个 Agent，它们分别什么时候用？

> "三个 Agent 对应三种不同的使用场景。知识库 Agent 是纯 RAG，用户想知道'XX问题怎么处理'时用，不走工具调用，速度快而且每次展示引用来源。对话 Agent 是 ReAct 模式，用户自由提问、Agent 自主决定用哪些工具，适合灵活交互。运维 Agent 是结构化的多阶段流水线，一键触发、自动排查、生成报告，适合标准化的告警处理流程。三个 Agent 共享同一套工具层和向量库，只是编排方式不同。"

### Q3：Planner-Executor-Reporter 是怎么协调的？

> "Paanner 是纯 LLM 节点，只输出短决策——EXECUTE 或 FINISH。当它输出 EXECUTE 时，还会指定要调哪个工具、什么参数。Executor 收到指令后只做一件事：调那个工具，把结果整理成 JSON 返回。Planner 拿到 Executor 的反馈后重新评估——证据够了就 FINISH，不够就再规划下一步。Reporter 是最后一个节点，只在 FINISH 时被触发，把前面所有步骤的累积发现整理成 Markdown 格式的《告警分析报告》。"

### Q4：向量库为什么要做三级降级？

> "不同环境差距太大——有的机器有 Docker 能跑 Milvus，有的没有，Windows 上装 Milvus 还容易出问题。我做了三级自动检测：先尝试远程 Milvus → 失败试 milvus-lite 本地文件 → 再失败用纯 NumPy 内存模式。上层接口 `search(query, top_k)` 完全不变，切后端零代码改动。面试官如果问到，你可以补充——NumPy 模式是手写的余弦相似度计算，不用任何外部库。"

### Q5：RAG 文档分片有什么讲究？

> "不是简单按 800 字切一刀。我实现了 Markdown 标题感知的分片算法——先按 # 标题把文档切成大段，每段再按段落边界细分，最后才用 800 字限制。重叠区 100 字，而且在句子末尾断——不是从中间截断一句话。这样每个分片语义完整，检索召回质量明显比 naive split 高。"

### Q6：Mock 和真实模式怎么切换？

> "每个工具有一个全局开关，启动时从 YAML 配置注入。比如 `query_metrics.py`，`set_prometheus_config(mock_enabled=True)` 走 Mock 数据，设为 False 就走 `httpx.get(prometheus_base_url + '/api/v1/alerts')` 调真实 Prometheus。CLS 日志真实模式下还实现了完整的腾讯云 TC3-HMAC-SHA256 签名——四级密钥派生，从 `secret_date → secret_service → secret_signing → signature`。切换只需要改一行 YAML 配置。"

---

## 五、项目难点和解决方案

### 难点1：多Agent不收敛

> **现象**：第一版运维 Agent 用的是 Supervisor 模式，Planner 和 Executor 通过 Prompt 交流。Planner 会持续要求 Executor "再查一个日志"，永远不 FINISH，排查流程无限循环。
>
> **根因**：LLM 的默认行为是"多做事比少做事好"，Planner 缺乏明确的终止信号。
>
> **解决方案（四管齐下）**：
> 1. Planner 的 `max_tokens=512`，从物理上限制决策输出的发散空间——它写不了长计划
> 2. System Prompt 写死"第5步后必须FINISH"，给 LLM 一个明确的终点预期
> 3. 代码层硬上限 7 步，`step_count >= 7` 时条件边强制路由到 Reporter
> 4. 把 Reporter 独立成节点，报告生成和排查逻辑解耦——即使排查提前终止，也能出一份"未能完成的报告"说明原因

### 难点2：SSE 流式输出重复事件

> **现象**：LangGraph 的 `stream_mode="values"` 每次 yield 的是完整 State 快照。同一份 Executor 输出从两个不同的图事件里被推给前端，前端收到重复的工具调用消息。
>
> **解决方案**：
> 1. 换成 `stream_mode="updates"`——每次只推当前节点产出的增量
> 2. 对话接口加了 `seen_tool_calls` 和 `seen_tool_results` 两个 set，用消息 ID 去重
> 3. 运维接口用 `last_planner_output` 和 `last_executor_output` 做内容对比，和前一次相同的直接跳过

### 难点3：文档分片质量影响 RAG 召回

> **现象**：一开始用最简单的方式——把文档按 800 字一刀切。结果一个分片可能从标题中间开始，把故障现象和解决方案切到两个分片里，召回结果相关但位置不对。
>
> **解决方案**：
> 1. 实现 Markdown 标题感知的分割算法，`## CPU过高排查` 这种标题不会被拆开
> 2. 重叠区从句子末尾取而非任意截断——找最后一个句号，保证分片边界在语义断点上
> 3. 分片时保留原标题作为 metadata，检索时显示"来源：CPU过高排查方案"，方便用户判断相关性

### 难点4：TC3 签名的实现

> **现象**：CLS 真实模式需要调腾讯云 API，要用 TC3-HMAC-SHA256 签名。这个签名算法涉及多个步骤，文档分散、容易出错。
>
> **解决方案**：
> 1. 按腾讯云官方文档实现了四级密钥派生：`TC3 + SecretKey → HMAC(date) → HMAC(service) → HMAC(tc3_request) → 最终签名`
> 2. 封装成独立函数 `_tc3_sign()`，返回完整的请求 headers
> 3. 加了凭证缺失检测——如果 `secret_id` 没配置，直接返回清晰的错误提示而不是报 KeyError

---

## 六、如果重做一次，我会怎么改进

1. **评测体系**：给 Prompt 写自动评测集（eval/cases.yaml），每次改 System Prompt 后自动跑 10 个 case 对比报告质量，而不是手工肉眼判断
2. **工具注册机制**：目前工具是硬编码的 Python list，应该做成装饰器自动发现——`@register_tool` 标注后自动加入 Agent 的工具列表，新加工具不需要改 Agent 代码
3. **会话持久化**：会话目前存 `ConcurrentHashMap`（内存），重启就丢。应该接 Redis，支持会话跨进程共享和历史回溯
4. **Agent 可观测性**：接 LangSmith 或 LangFuse，追踪每次调用的 token 消耗、工具调用链和推理路径，方便调试和优化
