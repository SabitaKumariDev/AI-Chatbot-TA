from typing import List, Dict
import re

def semantic_chunk_text(text: str, chunk_size: int = 800, overlap: int = 100) -> List[str]:
    """
    Split text into chunks with overlap.
    Tries to split on sentence boundaries.
    """
    # Split into sentences
    sentences = re.split(r'(?<=[.!?])\s+', text)
    
    chunks = []
    current_chunk = []
    current_length = 0
    
    for sentence in sentences:
        sentence_length = len(sentence)
        
        if current_length + sentence_length > chunk_size and current_chunk:
            # Save current chunk
            chunks.append(' '.join(current_chunk))
            
            # Start new chunk with overlap
            overlap_text = ' '.join(current_chunk)
            if len(overlap_text) > overlap:
                # Keep last sentences for overlap
                overlap_sentences = []
                overlap_length = 0
                for s in reversed(current_chunk):
                    if overlap_length + len(s) <= overlap:
                        overlap_sentences.insert(0, s)
                        overlap_length += len(s)
                    else:
                        break
                current_chunk = overlap_sentences
                current_length = overlap_length
            else:
                current_chunk = []
                current_length = 0
        
        current_chunk.append(sentence)
        current_length += sentence_length
    
    # Add last chunk
    if current_chunk:
        chunks.append(' '.join(current_chunk))
    
    return chunks

def create_chunks_with_metadata(extracted_data: List[Dict], chunk_size: int = 800, overlap: int = 100) -> List[Dict]:
    """
    Create chunks from extracted data with metadata preservation.
    """
    all_chunks = []
    
    for item in extracted_data:
        text = item['text']
        chunks = semantic_chunk_text(text, chunk_size, overlap)
        
        for idx, chunk_text in enumerate(chunks):
            chunk = {
                'text': chunk_text,
                'chunk_index': idx,
                'total_chunks': len(chunks),
                **{k: v for k, v in item.items() if k != 'text'}
            }
            all_chunks.append(chunk)
    
    return all_chunks
