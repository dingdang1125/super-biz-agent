from typing import List
import dashscope
from dashscope import TextEmbedding


class EmbeddingService:
    """文本向量化服务，调用阿里云 DashScope"""

    def __init__(self, api_key: str, model: str = "text-embedding-v4"):
        dashscope.api_key = api_key
        self.model = model

    def embed(self, text: str) -> List[float]:
        """将单段文本转为向量"""
        resp = TextEmbedding.call(
            model=self.model,
            input=text,
        )
        if resp.status_code != 200:
            raise RuntimeError(f"Embedding失败: {resp.message}")
        return resp.output["embeddings"][0]["embedding"]

    def embed_batch(self, texts: List[str]) -> List[List[float]]:
        """批量转为向量，DashScope 每批最多 10 条"""
        all_embeddings = []
        batch_size = 10
        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            resp = TextEmbedding.call(
                model=self.model,
                input=batch,
            )
            if resp.status_code != 200:
                raise RuntimeError(f"批量Embedding失败: {resp.message}")
            all_embeddings.extend([e["embedding"] for e in resp.output["embeddings"]])
        return all_embeddings
