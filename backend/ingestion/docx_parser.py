from typing import List, Dict
from docx import Document
from io import BytesIO

def extract_text_from_docx(file_content: bytes, filename: str) -> List[Dict]:
    """
    Extract text from DOCX with paragraph structure.
    Returns list of dicts with text and metadata.
    """
    chunks = []
    try:
        doc = Document(BytesIO(file_content))
        
        current_heading = None
        para_index = 0
        
        for para in doc.paragraphs:
            text = para.text.strip()
            if not text:
                continue
            
            # Check if paragraph is a heading
            if para.style.name.startswith('Heading'):
                current_heading = text
            
            chunks.append({
                'text': text,
                'section': current_heading,
                'paragraph_index': para_index,
                'source_type': 'docx',
                'filename': filename
            })
            para_index += 1
            
    except Exception as e:
        raise Exception(f'Error parsing DOCX {filename}: {str(e)}')
    
    return chunks
