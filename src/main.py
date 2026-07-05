import sys
import json as json_module
import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from pathlib import Path

from src.config import load_config
from src.agent.chat_agent import build_chat_agent

config = load_config()

# ==================== 注入 mock 配置到所有 tools ====================
from src.agent.tools.query_metrics import set_prometheus_config
from src.agent.tools.query_logs import set_cls_config

set_prometheus_config(
    mock_enabled=config.prometheus.mock_enabled,
    base_url=config.prometheus.base_url,
    timeout=config.prometheus.timeout,
)
set_cls_config(
    mock_enabled=config.cls.mock_enabled,
    secret_id=config.cls.secret_id,
    secret_key=config.cls.secret_key,
)

# 首次启动时索引 aiops-docs
from src.rag.embedding import EmbeddingService
from src.rag.chunker import DocumentChunker
from src.rag.retriever import VectorRetriever

embedding_service = EmbeddingService(
    api_key=config.embedding.api_key,
    model=config.embedding.model,
)
chunker = DocumentChunker(
    max_size=config.document_chunk.max_size,
    overlap=config.document_chunk.overlap,
)
retriever = VectorRetriever(
    embedding_service=embedding_service,
    chunker=chunker,
    collection_name=config.milvus.collection_name,
    host=config.milvus.host,
    port=config.milvus.port,
)

# 索引运维文档目录
docs_dir = Path("aiops-docs")
if docs_dir.exists():
    count = retriever.index_directory(str(docs_dir))
    print(f"已索引 {count} 个文档分片", file=sys.stderr)
else:
    print("未找到 aiops-docs 目录，跳过文档索引", file=sys.stderr)

from src.agent.tools.internal_docs import set_retriever
set_retriever(retriever)

app = FastAPI(
    title="SuperBizAgent",
    description="智能问答与运维 Agent 系统",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 静态文件挂载
static_dir = Path("static")
static_dir.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory="static"), name="static")


class ChatRequest(BaseModel):
    question: str


# ==================== 接口 ====================

@app.get("/")
async def index():
    return FileResponse("static/index.html")


@app.get("/health")
async def health_check():
    return {
        "status": "ok",
        "model": config.llm.model,
        "prometheus_mock": config.prometheus.mock_enabled,
        "cls_mock": config.cls.mock_enabled,
    }


def _chat_stream(request: ChatRequest):
    """对话 SSE 流式处理逻辑"""
    async def event_stream():
        seen_tool_calls = set()
        seen_tool_results = set()
        try:
            agent = build_chat_agent(config)
            last_content = ""

            async for event in agent.astream(
                {"messages": [("user", request.question)]},
                stream_mode="updates",
            ):
                for node_name, node_output in event.items():
                    messages = node_output.get("messages", [])
                    for msg in messages:
                        # Tool call 消息 — 用 id 去重
                        if hasattr(msg, 'tool_calls') and msg.tool_calls:
                            msg_id = msg.id if hasattr(msg, 'id') else ""
                            for tc in msg.tool_calls:
                                tc_id = tc.get("id", "")
                                if tc_id and tc_id in seen_tool_calls:
                                    continue
                                if tc_id:
                                    seen_tool_calls.add(tc_id)
                                tool_name = tc.get("name", "unknown")
                                tool_args = json_module.dumps(tc.get("args", {}), ensure_ascii=False)
                                yield f"data: {json_module.dumps({'type': 'tool_call', 'data': f'🔧 调用工具: {tool_name}\\n参数: {tool_args}\\n'})}\n\n"

                        # Tool result 消息 — 用 msg.id 去重
                        if hasattr(msg, 'name') and msg.name and not hasattr(msg, 'tool_calls'):
                            msg_id = msg.id if hasattr(msg, 'id') else ""
                            if msg_id and msg_id in seen_tool_results:
                                continue
                            if msg_id:
                                seen_tool_results.add(msg_id)
                            content_str = str(msg.content) if msg.content else ""
                            yield f"data: {json_module.dumps({'type': 'tool_result', 'data': f'📋 {msg.name}: {content_str[:300]}'})}\n\n"

                        # AI 文本消息 — 增量
                        if hasattr(msg, 'content') and isinstance(msg.content, str):
                            is_ai = hasattr(msg, 'type') and msg.type == 'ai'
                            has_tc = hasattr(msg, 'tool_calls') and msg.tool_calls
                            if is_ai and not has_tc and msg.content != last_content:
                                new_text = msg.content[len(last_content):] if msg.content.startswith(last_content) else msg.content
                                last_content = msg.content
                                if new_text.strip():
                                    yield f"data: {json_module.dumps({'type': 'text', 'data': new_text})}\n\n"

            # Fallback: 如果流式没出文本，用同步 invoke 兜底
            if not last_content:
                result = agent.invoke({"messages": [("user", request.question)]})
                all_messages = result.get("messages", [])
                for msg in reversed(all_messages):
                    if hasattr(msg, 'content') and isinstance(msg.content, str) and msg.content.strip():
                        if not (hasattr(msg, 'tool_calls') and msg.tool_calls):
                            yield f"data: {json_module.dumps({'type': 'text', 'data': msg.content})}\n\n"
                            break

            yield f"data: {json_module.dumps({'type': 'done', 'data': None})}\n\n"

        except Exception as e:
            yield f"data: {json_module.dumps({'type': 'error', 'data': str(e)})}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/api/chat")
async def chat(request: ChatRequest):
    """快速对话接口（非流式 JSON），供前端快速模式使用"""
    try:
        agent = build_chat_agent(config)
        result = agent.invoke({"messages": [("user", request.question)]})
        messages = result.get("messages", [])
        answer = messages[-1].content if messages else "没有响应"
        return {"success": True, "answer": answer}
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.post("/api/chat_stream")
async def chat_stream(request: ChatRequest):
    """流式对话接口（SSE），供前端流式模式使用"""
    return _chat_stream(request)


# ==================== 知识库接口（纯 RAG，无工具） ====================

@app.post("/api/knowledge")
async def knowledge(request: ChatRequest):
    """纯知识库 RAG 问答（不带工具，只检索+生成）"""
    async def event_stream():
        try:
            yield f"data: {json_module.dumps({'type': 'content', 'data': f'正在检索: {request.question}\\n'})}\n\n"

            # 1. 检索相关文档
            results = retriever.search(request.question, top_k=config.rag.top_k)

            if not results:
                yield f"data: {json_module.dumps({'type': 'text', 'data': '抱歉，知识库中未找到相关信息。'})}\n\n"
                yield f"data: {json_module.dumps({'type': 'done', 'data': None})}\n\n"
                return

            # 2. 展示检索来源
            for i, r in enumerate(results, 1):
                title_tag = f" [{r.title}]" if r.title else ""
                preview = r.content[:100].replace('\n', ' ')
                yield f"data: {json_module.dumps({'type': 'source', 'data': f'📚 来源{i}: {r.title or "无标题"} (相似度: {r.score:.2f})\\n'})}\n\n"

            # 3. 构建 prompt 并调用 LLM（纯文本，不走 Agent）
            context = "\n\n".join([f"【参考资料{i}】\n{r.content}" for i, r in enumerate(results, 1)])

            from langchain_openai import ChatOpenAI
            from langchain_core.messages import HumanMessage

            llm = ChatOpenAI(
                model=config.llm.model,
                api_key=config.llm.api_key,
                base_url=config.llm.base_url,
                temperature=0.3,
                max_tokens=config.llm.max_tokens,
            )

            prompt = (
                "你是一个专业的知识库问答助手。请根据以下参考资料回答用户问题。\n\n"
                f"参考资料：\n{context}\n\n"
                f"用户问题：{request.question}\n\n"
                "要求：\n"
                "1. 基于参考资料回答，不要编造\n"
                "2. 如果参考资料不足，明确说明\n"
                "3. 回答要结构化、详细"
            )

            response = llm.invoke([HumanMessage(content=prompt)])
            answer = response.content if hasattr(response, 'content') else str(response)

            yield f"data: {json_module.dumps({'type': 'text', 'data': answer})}\n\n"
            yield f"data: {json_module.dumps({'type': 'done', 'data': None})}\n\n"

        except Exception as e:
            yield f"data: {json_module.dumps({'type': 'error', 'data': str(e)})}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


from src.agent.aiops_agent import build_aiops_graph


# ==================== AIOps 接口 ====================

@app.post("/api/ai_ops")
async def ai_ops():
    """智能运维接口（SSE 流式），自动分析告警并生成运维报告"""
    async def event_stream():
        try:
            yield f"data: {json_module.dumps({'type': 'content', 'data': '启动多Agent协作，正在查询告警...\\n'})}\n\n"

            graph = build_aiops_graph(config)

            final_report = ""
            last_executor_output = ""
            last_planner_output = ""

            async for event in graph.astream(
                {"messages": [], "planner_output": "", "executor_output": "", "step_count": 0, "done": False, "final_report": ""},
                stream_mode="updates",
            ):
                for node_name, node_output in event.items():
                    if node_name == "reporter":
                        report = node_output.get("final_report", "")
                        if report:
                            final_report = report
                            yield f"data: {json_module.dumps({'type': 'report', 'data': report})}\n\n"
                        continue

                    planner_output = node_output.get("planner_output", "")
                    executor_output = node_output.get("executor_output", "")

                    if planner_output and planner_output != last_planner_output:
                        last_planner_output = planner_output
                        if "DECISION: FINISH" in planner_output:
                            yield f"data: {json_module.dumps({'type': 'planner', 'data': 'Planner 决策: FINISH，正在生成报告...\\n'})}\n\n"
                        elif "DECISION: EXECUTE" in planner_output:
                            for line in planner_output.split("\n"):
                                if line.startswith("STEP:"):
                                    yield f"data: {json_module.dumps({'type': 'planner', 'data': f'[Planner] {line.strip()}\\n'})}\n\n"
                                    break

                    if executor_output and executor_output != last_executor_output:
                        last_executor_output = executor_output
                        try:
                            data = json_module.loads(executor_output) if executor_output.strip().startswith("{") else {}
                            summary = data.get("summary", executor_output[:150])
                        except Exception:
                            summary = executor_output[:150]
                        yield f"data: {json_module.dumps({'type': 'executor', 'data': f'[Executor] {summary}\\n'})}\n\n"

            if not final_report:
                yield f"data: {json_module.dumps({'type': 'error', 'data': '未能生成最终报告'})}\n\n"

            yield f"data: {json_module.dumps({'type': 'done', 'data': None})}\n\n"

        except Exception as e:
            yield f"data: {json_module.dumps({'type': 'error', 'data': str(e)})}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


if __name__ == "__main__":
    uvicorn.run("src.main:app", host="0.0.0.0", port=config.server.port, reload=True)
