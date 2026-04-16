from typing import List, Dict, Optional
import chromadb
from chromadb.config import Settings
import uuid
import os

class VectorStore:
    def __init__(
        self,
        persist_directory: str = './data/chroma',
        collection_name: str = 'classroom_rag',
        embedding_dim: int = 384,
    ):
        """
        Initialize ChromaDB vector store (embedded, no Docker required).
        embedding_dim is used for stats reporting only; ChromaDB infers
        the actual dimension from the first batch of vectors added.
        """
        os.makedirs(persist_directory, exist_ok=True)
        self.client = chromadb.PersistentClient(path=persist_directory)
        self.collection_name = collection_name
        self.embedding_dim = embedding_dim
        self.collection = None
    
    def create_collection(self):
        """
        Create collection if it doesn't exist.
        """
        try:
            self.collection = self.client.get_collection(name=self.collection_name)
        except:
            self.collection = self.client.create_collection(
                name=self.collection_name,
                metadata={"hnsw:space": "cosine"}
            )
    
    def add_chunks(self, chunks: List[Dict], embeddings: List[List[float]]):
        """
        Add chunks with embeddings to vector store.
        """
        ids = [str(uuid.uuid4()) for _ in chunks]
        documents = [chunk['text'] for chunk in chunks]
        metadatas = []
        
        for chunk in chunks:
            # Flatten metadata (ChromaDB doesn't support nested dicts well)
            metadata = {
                'source_type': str(chunk.get('source_type', '')),
                'filename': str(chunk.get('filename', '')),
                'uploaded_by': str(chunk.get('uploaded_by', '')),
                'chunk_index': int(chunk.get('chunk_index', 0)),
            }
            
            # Add optional fields
            if 'page_number' in chunk and chunk['page_number']:
                metadata['page_number'] = int(chunk['page_number'])
            if 'section' in chunk and chunk['section']:
                metadata['section'] = str(chunk['section'])
            if 'heading' in chunk and chunk['heading']:
                metadata['heading'] = str(chunk['heading'])
            if 'url' in chunk and chunk['url']:
                metadata['url'] = str(chunk['url'])
            if chunk.get('course_id'):
                metadata['course_id'] = str(chunk['course_id'])
            
            metadatas.append(metadata)
        
        self.collection.add(
            ids=ids,
            embeddings=embeddings,
            documents=documents,
            metadatas=metadatas
        )
    
    def search(self, query_embedding: List[float], limit: int = 8, filters: Optional[Dict] = None) -> List[Dict]:
        """
        Search for similar chunks.
        """
        where_filter = None
        if filters:
            where_filter = filters
        
        results = self.collection.query(
            query_embeddings=[query_embedding],
            n_results=limit,
            where=where_filter
        )
        
        # Format results
        formatted_results = []
        if results['ids'] and len(results['ids'][0]) > 0:
            for i in range(len(results['ids'][0])):
                result = {
                    'id': results['ids'][0][i],
                    'score': 1.0 - results['distances'][0][i],  # Convert distance to similarity
                    'text': results['documents'][0][i],
                }
                
                # Add metadata
                if results['metadatas'] and results['metadatas'][0]:
                    result.update(results['metadatas'][0][i])
                
                formatted_results.append(result)
        
        return formatted_results
    
    def delete_collection(self):
        """
        Delete the entire collection (reset).
        """
        try:
            self.client.delete_collection(name=self.collection_name)
        except:
            pass
    
    def get_stats(self) -> Dict:
        """
        Get collection statistics.
        """
        try:
            count = self.collection.count()
            return {
                'total_points': count,
                'vector_dimension': self.embedding_dim
            }
        except:
            return {'total_points': 0, 'vector_dimension': self.embedding_dim}
