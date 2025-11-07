from typing import List, Dict
import PyPDF2
from io import BytesIO

def extract_text_from_pdf(file_content: bytes, filename: str) -> List[Dict]:
    """
    Extract text from PDF with page numbers.
    Returns list of dicts with text and metadata.
    """
    chunks = []
    try:
        pdf_file = BytesIO(file_content)
        pdf_reader = PyPDF2.PdfReader(pdf_file)
        
        for page_num, page in enumerate(pdf_reader.pages, start=1):
            text = page.extract_text()
            if text.strip():
                chunks.append({
                    'text': text.strip(),
                    'page_number': page_num,
                    'source_type': 'pdf',
                    'filename': filename
                })
    except Exception as e:
        raise Exception(f'Error parsing PDF {filename}: {str(e)}')
    
    return chunks
