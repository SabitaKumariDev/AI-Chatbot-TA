from typing import List, Dict, Optional
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams, PointStruct, Filter, FieldCondition, MatchValue
import uuid

class VectorStore:
    def __init__(self, host: str = 'localhost', port: int = 6333, collection_name: str = 'classroom_rag'):
        """
        Initialize Qdrant vector store.
        """
        self.client = QdrantClient(host=host, port=port)
        self.collection_name = collection_name
        self.embedding_dim = 384  # all-MiniLM-L6-v2 dimension
    
    def create_collection(self):
        """
        Create collection if it doesn't exist.
        """
        try:
            self.client.get_collection(self.collection_name)
        except:
            self.client.create_collection(
                collection_name=self.collection_name,
                vectors_config=VectorParams(size=self.embedding_dim, distance=Distance.COSINE)
            )
    
    def add_chunks(self, chunks: List[Dict], embeddings: List[List[float]]):
        """
        Add chunks with embeddings to vector store.
        """
        points = []
        for chunk, embedding in zip(chunks, embeddings):
            point = PointStruct(
                id=str(uuid.uuid4()),
                vector=embedding,
                payload=chunk
            )
            points.append(point)
        
        self.client.upsert(
            collection_name=self.collection_name,
            points=points
        )
    
    def search(self, query_embedding: List[float], limit: int = 8, filters: Optional[Dict] = None) -> List[Dict]:
        """
        Search for similar chunks.
        """
        search_params = {
            'collection_name': self.collection_name,
            'query_vector': query_embedding,
            'limit': limit
        }
        
        if filters:
            search_params['query_filter'] = Filter(
                must=[
                    FieldCondition(
                        key=key,
                        match=MatchValue(value=value)
                    )
                    for key, value in filters.items()
                ]
            )
        
        results = self.client.search(**search_params)
        
        return [
            {
                'id': result.id,
                'score': result.score,
                **result.payload
            }
            for result in results
        ]
    
    def delete_collection(self):
        """
        Delete the entire collection (reset).
        """
        try:
            self.client.delete_collection(self.collection_name)
        except:
            pass
    
    def get_stats(self) -> Dict:
        """
        Get collection statistics.
        """
        try:
            info = self.client.get_collection(self.collection_name)
            return {
                'total_points': info.points_count,
                'vector_dimension': self.embedding_dim
            }
        except:
            return {'total_points': 0, 'vector_dimension': self.embedding_dim}
