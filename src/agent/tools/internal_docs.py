from langchain_core.tools import tool

from src.rag.retriever import VectorRetriever


# 全局变量，由 chat_agent 注入
_retriever: VectorRetriever | None = None


def set_retriever(retriever: VectorRetriever):
    global _retriever
    _retriever = retriever


@tool
def query_internal_docs(query: str) -> str:
    """搜索公司内部文档知识库，获取相关技术指南、操作流程和最佳实践。当用户询问运维、排查、技术方案等问题时优先使用。"""
    if _retriever is None:
        return "知识库未初始化，请联系管理员"
    results = _retriever.search(query, top_k=3)
    if not results:
        return "未在知识库中找到相关信息"
    lines = []
    for i, r in enumerate(results, 1):
        title_tag = f" [{r.title}]" if r.title else ""
        lines.append(f"--- 参考资料{i}{title_tag} ---\n{r.content}")
    return "\n\n".join(lines)
