from typing import List
from sentence_transformers import SentenceTransformer
import numpy as np

class EmbeddingModel:
    def __init__(self, model_name: str = 'all-MiniLM-L6-v2'):
        """
        Initialize embedding model.
        Using all-MiniLM-L6-v2 as it's lightweight and free.
        """
        self.model = SentenceTransformer(model_name)
        self.dimension = self.model.get_sentence_embedding_dimension()
    
    def encode(self, texts: List[str]) -> np.ndarray:
        """
        Encode texts to embeddings.
        """
        return self.model.encode(texts, show_progress_bar=False)
    
    def encode_single(self, text: str) -> List[float]:
        """
        Encode a single text to embedding.
        """
        return self.model.encode([text], show_progress_bar=False)[0].tolist()
