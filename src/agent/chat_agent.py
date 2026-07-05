from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent

from src.agent.tools.date_time import get_current_date_time
from src.agent.tools.internal_docs import query_internal_docs, set_retriever
from src.agent.tools.query_metrics import query_prometheus_alerts, set_prometheus_config
from src.agent.tools.query_logs import query_logs, get_available_log_topics, set_cls_config
from src.config import AppConfig
from src.rag.embedding import EmbeddingService
from src.rag.chunker import DocumentChunker
from src.rag.retriever import VectorRetriever


def build_chat_model(config: AppConfig) -> ChatOpenAI:
    """创建 LLM 客户端，对接通义千问的 OpenAI 兼容接口"""
    return ChatOpenAI(
        model=config.llm.model,
        api_key=config.llm.api_key,
        base_url=config.llm.base_url,
        temperature=config.llm.temperature,
        max_tokens=config.llm.max_tokens,
    )


def build_chat_agent(config: AppConfig):
    """构建对话 Agent (LangGraph ReAct)"""
    model = build_chat_model(config)
    tools = [
        get_current_date_time,
        query_internal_docs,
        query_prometheus_alerts,
        query_logs,
        get_available_log_topics,
    ]

    # 注入 mock 配置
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

    # 初始化 RAG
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
    set_retriever(retriever)

    system_prompt = (
        "你是一个专业的智能运维助手，具备以下能力：\n"
        "1. 获取当前时间\n"
        "2. 搜索内部运维知识库\n"
        "3. 查询 Prometheus 告警\n"
        "4. 查询云日志服务(CLS)的日志数据\n"
        "当用户询问运维相关问题时，优先使用工具检索实时数据。"
        "请用中文回答。"
    )

    agent = create_react_agent(
        model=model,
        tools=tools,
        prompt=system_prompt,
    )
    return agent
