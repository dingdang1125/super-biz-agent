import sys
from dataclasses import dataclass
from typing import List
from pathlib import Path

import numpy as np

from src.rag.embedding import EmbeddingService
from src.rag.chunker import DocumentChunker, Chunk


@dataclass
class SearchResult:
    content: str
    score: float
    title: str | None = None


class VectorRetriever:
    """
    向量存储和检索。

    后端选择逻辑：
    - 如果 host/port 可连接 → 使用远程 Milvus (pymilvus)
    - 否则 → 使用 NumPy 本地模式（零依赖，Windows 兼容）
    """

    def __init__(
        self,
        embedding_service: EmbeddingService,
        chunker: DocumentChunker,
        collection_name: str = "aiops_knowledge",
        host: str = "localhost",
        port: int = 19530,
    ):
        self.embedding_service = embedding_service
        self.chunker = chunker
        self.collection_name = collection_name
        self._backend = None  # "milvus" or "numpy"
        self._milvus_client = None

        # 尝试连接远程 Milvus
        milvus_ok = self._try_connect_milvus(host, port, collection_name)

        if milvus_ok:
            self._backend = "milvus"
            print(f"[retriever] 后端: Milvus (host={host}:{port})", file=sys.stderr)
        else:
            self._backend = "numpy"
            self._init_numpy()
            print(f"[retriever] 后端: NumPy (Milvus 不可用，使用本地模式)", file=sys.stderr)

    # ---------- Milvus ----------

    def _try_connect_milvus(self, host: str, port: int, collection_name: str) -> bool:
        """尝试连接 Milvus，成功返回 True"""
        try:
            from pymilvus import MilvusClient, DataType

            uri = f"http://{host}:{port}"
            client = MilvusClient(uri=uri, timeout=3)
            # 快速检查连接
            client.list_collections()
            self._milvus_client = client
            self._create_milvus_collection(collection_name)
            return True
        except Exception:
            # 还试 milvus-lite（本地文件）
            try:
                from pymilvus import MilvusClient, DataType

                db_path = f"./milvus_data/{collection_name}.db"
                Path(db_path).parent.mkdir(parents=True, exist_ok=True)
                client = MilvusClient(uri=db_path, timeout=3)
                client.list_collections()
                self._milvus_client = client
                self._create_milvus_collection(collection_name)
                return True
            except Exception:
                return False

    def _create_milvus_collection(self, collection_name: str):
        from pymilvus import DataType

        if self._milvus_client.has_collection(collection_name):
            return

        schema = self._milvus_client.create_schema(auto_id=False, enable_dynamic_field=False)
        schema.add_field("id", DataType.VARCHAR, max_length=256, is_primary=True)
        schema.add_field("text", DataType.VARCHAR, max_length=65535)
        schema.add_field("embedding", DataType.FLOAT_VECTOR, dim=1024)
        schema.add_field("title", DataType.VARCHAR, max_length=512, nullable=True)
        schema.add_field("source", DataType.VARCHAR, max_length=256, nullable=True)

        index_params = self._milvus_client.prepare_index_params()
        index_params.add_index(field_name="embedding", index_type="AUTOINDEX", metric_type="COSINE")

        self._milvus_client.create_collection(
            collection_name=collection_name,
            schema=schema,
            index_params=index_params,
        )

    # ---------- NumPy 本地 ----------

    def _init_numpy(self):
        self._embeddings: np.ndarray | None = None
        self._documents: List[str] = []
        self._metadatas: List[dict] = []
        self._ids: List[str] = []

    # ---------- 公共接口 ----------

    def index_directory(self, directory_path: str) -> int:
        path = Path(directory_path)
        if not path.exists():
            raise FileNotFoundError(f"目录不存在: {directory_path}")

        md_files = list(path.glob("*.md"))
        total = 0

        for md_file in md_files:
            content = md_file.read_text(encoding="utf-8")
            chunks = self.chunker.chunk(content)
            if not chunks:
                continue

            texts = [c.content for c in chunks]
            embeddings = self.embedding_service.embed_batch(texts)

            if self._backend == "milvus":
                total += self._index_milvus(md_file, chunks, embeddings)
            else:
                total += self._index_numpy(md_file, chunks, embeddings)

        return total

    def _index_milvus(self, md_file, chunks, embeddings) -> int:
        data = []
        for c, emb in zip(chunks, embeddings):
            data.append({
                "id": f"{md_file.stem}_{c.chunk_index}",
                "text": c.content,
                "embedding": emb,
                "title": c.title or "",
                "source": md_file.name,
            })
        self._milvus_client.insert(collection_name=self.collection_name, data=data)
        return len(chunks)

    def _index_numpy(self, md_file, chunks, embeddings) -> int:
        arr = np.array(embeddings, dtype=np.float32)
        if self._embeddings is not None and self._embeddings.shape[0] > 0:
            self._embeddings = np.vstack([self._embeddings, arr])
        else:
            self._embeddings = arr

        self._documents.extend([c.content for c in chunks])
        self._metadatas.extend([
            {"title": c.title or "", "source": md_file.name, "chunk_index": str(c.chunk_index)}
            for c in chunks
        ])
        self._ids.extend([f"{md_file.stem}_{c.chunk_index}" for c in chunks])
        return len(chunks)

    def search(self, query: str, top_k: int = 3) -> List[SearchResult]:
        if self._backend == "milvus":
            return self._search_milvus(query, top_k)
        else:
            return self._search_numpy(query, top_k)

    def _search_milvus(self, query: str, top_k: int) -> List[SearchResult]:
        query_embedding = self.embedding_service.embed(query)
        results = self._milvus_client.search(
            collection_name=self.collection_name,
            data=[query_embedding],
            limit=top_k,
            output_fields=["text", "title"],
        )
        search_results = []
        for hit in results[0]:
            entity = hit.get("entity", {})
            search_results.append(SearchResult(
                content=entity.get("text", ""),
                score=hit.get("distance", 0.0),
                title=entity.get("title"),
            ))
        return search_results

    def _search_numpy(self, query: str, top_k: int) -> List[SearchResult]:
        if self._embeddings is None or self._embeddings.shape[0] == 0:
            return []

        query_vec = np.array(self.embedding_service.embed(query), dtype=np.float32)
        norms = np.linalg.norm(self._embeddings, axis=1)
        q_norm = np.linalg.norm(query_vec)
        cosine_sim = np.dot(self._embeddings, query_vec) / (norms * q_norm + 1e-10)

        top_indices = np.argsort(cosine_sim)[::-1][:top_k]

        return [
            SearchResult(
                content=self._documents[idx],
                score=float(cosine_sim[idx]),
                title=self._metadatas[idx].get("title"),
            )
            for idx in top_indices
        ]
