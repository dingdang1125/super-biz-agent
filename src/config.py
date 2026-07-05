import os
from pathlib import Path
from dotenv import load_dotenv
import yaml
from pydantic import BaseModel


class LLMConfig(BaseModel):
    api_key: str
    base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    model: str = "qwen-plus"
    temperature: float = 0.7
    max_tokens: int = 2000
    top_p: float = 0.9


class EmbeddingConfig(BaseModel):
    api_key: str
    model: str = "text-embedding-v4"


class MilvusConfig(BaseModel):
    host: str = "localhost"
    port: int = 19530
    database: str = "default"
    collection_name: str = "aiops_knowledge"


class ChunkConfig(BaseModel):
    max_size: int = 800
    overlap: int = 100


class RAGConfig(BaseModel):
    top_k: int = 3


class PrometheusConfig(BaseModel):
    base_url: str = "http://localhost:9090"
    timeout: int = 10
    mock_enabled: bool = True


class CLSConfig(BaseModel):
    mock_enabled: bool = True
    secret_id: str = ""
    secret_key: str = ""


class FileConfig(BaseModel):
    upload_path: str = "./uploads"


class ServerConfig(BaseModel):
    port: int = 9900


class AppConfig(BaseModel):
    server: ServerConfig
    llm: LLMConfig
    embedding: EmbeddingConfig
    milvus: MilvusConfig
    document_chunk: ChunkConfig
    rag: RAGConfig
    prometheus: PrometheusConfig
    cls: CLSConfig
    file: FileConfig


def load_config(config_path: str = "config/default.yaml") -> AppConfig:
    # 1. 加载 .env 文件
    load_dotenv()

    # 2. 读取 YAML
    with open(config_path, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f)

    # 3. 递归替换 ${ENV_VAR} 占位符
    def resolve_env(value):
        if isinstance(value, str) and value.startswith("${") and value.endswith("}"):
            env_var = value[2:-1]
            return os.getenv(env_var, "")
        elif isinstance(value, dict):
            return {k: resolve_env(v) for k, v in value.items()}
        return value

    resolved = resolve_env(raw)

    # 4. 构建 Pydantic 模型
    config = AppConfig(
        server=ServerConfig(**resolved.get("server", {})),
        llm=LLMConfig(**resolved.get("llm", {})),
        embedding=EmbeddingConfig(**resolved.get("embedding", {})),
        milvus=MilvusConfig(**resolved.get("milvus", {})),
        document_chunk=ChunkConfig(**resolved.get("document_chunk", {})),
        rag=RAGConfig(**resolved.get("rag", {})),
        prometheus=PrometheusConfig(**resolved.get("prometheus", {})),
        cls=CLSConfig(**resolved.get("cls", {})),
        file=FileConfig(**resolved.get("file", {})),
    )
    return config