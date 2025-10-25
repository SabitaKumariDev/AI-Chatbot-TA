import os
from typing import Optional
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # API Configuration
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    log_level: str = "INFO"
    
    # Qdrant Configuration
    qdrant_host: str = "qdrant"
    qdrant_port: int = 6333
    qdrant_collection_name: str = "prof_ta_docs"
    
    # Ollama Configuration
    ollama_host: str = "ollama"
    ollama_port: int = 11434
    ollama_model: str = "gemma:2b-instruct"
    
    # RAG Configuration
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    reranker_model: str = "BAAI/bge-reranker-base"
    chunk_size: int = 1000
    chunk_overlap: int = 120
    vector_top_k: int = 12
    bm25_top_k: int = 12
    final_top_k: int = 8
    
    # LLM Configuration
    max_tokens: int = 350
    temperature: float = 0.2
    num_ctx: int = 3072
    
    # Course Configuration
    default_course_tag: str = "general"
    
    # Data paths
    data_folder: str = "/app/data"
    logs_folder: str = "/app/logs"
    
    @property
    def qdrant_url(self) -> str:
        return f"http://{self.qdrant_host}:{self.qdrant_port}"
    
    @property
    def ollama_url(self) -> str:
        return f"http://{self.ollama_host}:{self.ollama_port}"
    
    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


settings = Settings()