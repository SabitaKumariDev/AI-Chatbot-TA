from typing import List, Dict
from pptx import Presentation
from io import BytesIO

def extract_text_from_pptx(file_content: bytes, filename: str) -> List[Dict]:
    """
    Extract text from PPTX with slide numbers.
    Returns list of dicts with text and metadata.
    """
    chunks = []
    try:
        prs = Presentation(BytesIO(file_content))
        
        for slide_num, slide in enumerate(prs.slides, start=1):
            slide_text = []
            slide_title = None
            
            for shape in slide.shapes:
                if hasattr(shape, 'text') and shape.text.strip():
                    text = shape.text.strip()
                    
                    # First text box is usually the title
                    if slide_title is None and hasattr(shape, 'text_frame'):
                        slide_title = text
                    
                    slide_text.append(text)
            
            if slide_text:
                combined_text = '\n'.join(slide_text)
                chunks.append({
                    'text': combined_text,
                    'page_number': slide_num,  # Treating slides as pages
                    'heading': slide_title,
                    'source_type': 'pptx',
                    'filename': filename
                })
                
    except Exception as e:
        raise Exception(f'Error parsing PPTX {filename}: {str(e)}')
    
    return chunks
