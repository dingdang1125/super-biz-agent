import json
import operator
from typing import Annotated, TypedDict

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from langgraph.graph import StateGraph, END
from langgraph.prebuilt import create_react_agent

from src.config import AppConfig
from src.agent.tools.date_time import get_current_date_time
from src.agent.tools.internal_docs import query_internal_docs
from src.agent.tools.query_metrics import query_prometheus_alerts
from src.agent.tools.query_logs import query_logs, get_available_log_topics


# ==================== 共享工具 ====================

ALL_TOOLS = [
    get_current_date_time,
    query_internal_docs,
    query_prometheus_alerts,
    query_logs,
    get_available_log_topics,
]


# ==================== Planner Prompt ====================

PLANNER_SYSTEM = """你是 SRE 告警排查 Planner。输出决策即可，不需要调用工具。

继续排查时：
DECISION: EXECUTE
STEP: <做什么>
TOOL: <工具名>
PARAMS: <JSON参数>

可用工具: query_prometheus_alerts / query_logs / get_available_log_topics / query_internal_docs / get_current_date_time

完成时只输出一行：
DECISION: FINISH

规则：最多安排6步，第5步后必须 FINISH。严禁编造数据。"""


# ==================== Reporter Prompt ====================

REPORTER_SYSTEM = """你是 SRE 报告撰写专家。根据以下排查发现，生成完整的《告警分析报告》。

## 报告格式

# 告警分析报告

## 活跃告警清单
| 告警名称 | 目标服务 | 触发时间 | 持续时间 | 状态 |
|---------|---------|---------|---------|------|

## 告警根因分析
（每条告警：症状描述、日志证据、根因结论）

## 处理建议

## 结论

规则：只引用提供的排查数据，严禁编造。"""


# ==================== Executor Prompt ====================

EXECUTOR_PROMPT = """你是 Executor Agent。每次只执行一步，返回 JSON。

输出格式（严格 JSON）:
{"status":"SUCCESS","tool_called":"<工具名>","summary":"<一句话总结>","key_findings":"<核心数据>"}

失败: {"status":"FAILED","tool_called":"<工具名>","summary":"<原因>","key_findings":""}"""


# ==================== State ====================

class AIOpsState(TypedDict):
    messages: Annotated[list, operator.add]
    planner_output: str
    executor_output: str
    step_count: int
    done: bool
    final_report: str


# ==================== 构建图 ====================

def build_aiops_graph(config: AppConfig):

    planner_model = ChatOpenAI(
        model=config.llm.model,
        api_key=config.llm.api_key,
        base_url=config.llm.base_url,
        temperature=0.3,
        max_tokens=512,  # Planner 只输出短决策，不需要长文本
    )

    reporter_model = ChatOpenAI(
        model=config.llm.model,
        api_key=config.llm.api_key,
        base_url=config.llm.base_url,
        temperature=0.3,
        max_tokens=4000,  # 报告需要更多 token
    )

    executor_model = ChatOpenAI(
        model=config.llm.model,
        api_key=config.llm.api_key,
        base_url=config.llm.base_url,
        temperature=0.1,
        max_tokens=2000,
    )

    executor = create_react_agent(
        model=executor_model,
        tools=ALL_TOOLS,
        prompt=EXECUTOR_PROMPT,
    )

    accumulated_findings: list[str] = []

    # ==================== 节点 ====================

    def call_planner(state: AIOpsState) -> dict:
        step = state.get("step_count", 0)
        executor_feedback = state.get("executor_output", "")

        if executor_feedback:
            accumulated_findings.append(f"第{step}步: {executor_feedback}")

        findings_text = "\n".join(accumulated_findings[-10:])

        if step == 0:
            user_input = "SRE告警排查启动。第1步：查询当前活跃的 Prometheus 告警列表。"
        elif step >= 5:
            user_input = f"已排查:\n{findings_text}\n\n这是最后一步，必须输出 DECISION: FINISH。"
        else:
            user_input = f"已排查:\n{findings_text}\n\n第{step}步结果如上。请安排第{step+1}步。"

        response = planner_model.invoke([
            SystemMessage(content=PLANNER_SYSTEM),
            HumanMessage(content=user_input),
        ])
        planner_output = response.content if hasattr(response, 'content') else str(response)

        return {
            "messages": [response],
            "planner_output": planner_output,
            "step_count": step + 1,
        }

    def call_executor(state: AIOpsState) -> dict:
        planner_output = state.get("planner_output", "")
        user_input = f"执行 Planner 指定的这一步，调一个工具，返回 JSON。\n\nPlanner 指令:\n{planner_output}"
        result = executor.invoke({"messages": [("user", user_input)]})
        messages = result.get("messages", [])

        executor_output = ""
        for msg in reversed(messages):
            content = msg.content if hasattr(msg, 'content') else ""
            if isinstance(content, str) and content.strip().startswith("{"):
                executor_output = content.strip()
                break

        return {"messages": messages, "executor_output": executor_output}

    def call_reporter(state: AIOpsState) -> dict:
        findings_text = "\n".join(accumulated_findings)

        user_input = (
            f"以下是 SRE 自动化排查的全部发现，请生成完整的《告警分析报告》：\n\n{findings_text}"
        )

        response = reporter_model.invoke([
            SystemMessage(content=REPORTER_SYSTEM),
            HumanMessage(content=user_input),
        ])
        report = response.content if hasattr(response, 'content') else str(response)

        return {"final_report": report, "done": True}

    # ==================== 路由 ====================

    def route_after_planner(state: AIOpsState) -> str:
        output = state.get("planner_output", "")
        step_count = state.get("step_count", 0)
        if "DECISION: FINISH" in output:
            return "reporter"
        if step_count >= 7:
            return "reporter"
        return "executor"

    def route_after_executor(state: AIOpsState) -> str:
        step_count = state.get("step_count", 0)
        if step_count >= 7:
            return "reporter"
        return "planner"

    # ==================== 构建 ====================

    workflow = StateGraph(AIOpsState)

    workflow.add_node("planner", call_planner)
    workflow.add_node("executor", call_executor)
    workflow.add_node("reporter", call_reporter)

    workflow.set_entry_point("planner")

    workflow.add_conditional_edges("planner", route_after_planner, {
        "executor": "executor",
        "reporter": "reporter",
    })
    workflow.add_conditional_edges("executor", route_after_executor, {
        "planner": "planner",
        "reporter": "reporter",
    })
    workflow.add_edge("reporter", END)

    return workflow.compile()
