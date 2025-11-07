from typing import List, Dict

def extract_text_from_txt(file_content: bytes, filename: str) -> List[Dict]:
    """
    Extract text from TXT files.
    Returns list of dicts with text and metadata.
    """
    chunks = []
    try:
        text = file_content.decode('utf-8')
        
        # Split by paragraphs (double newlines)
        paragraphs = text.split('\n\n')
        
        for idx, para in enumerate(paragraphs):
            para = para.strip()
            if para:
                chunks.append({
                    'text': para,
                    'paragraph_index': idx,
                    'source_type': 'txt',
                    'filename': filename
                })
                
    except Exception as e:
        raise Exception(f'Error parsing TXT {filename}: {str(e)}')
    
    return chunks
