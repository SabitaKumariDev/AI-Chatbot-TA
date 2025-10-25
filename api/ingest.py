import os
import uuid
from pathlib import Path
from typing import List, Dict, Any
from urllib.parse import urlparse, urljoin

import fitz  # PyMuPDF
import trafilatura
import httpx
from loguru import logger

from settings import settings


class DocumentIngester:
    def __init__(self):
        self.chunk_size = settings.chunk_size
        self.chunk_overlap = settings.chunk_overlap
    
    def chunk_text(self, text: str, metadata: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Split text into overlapping chunks with metadata."""
        if not text.strip():
            return []
        
        chunks = []
        start = 0
        chunk_id = 0
        
        while start < len(text):
            end = start + self.chunk_size
            
            # If this isn't the last chunk, try to break at a sentence or word boundary
            if end < len(text):
                # Look for sentence boundaries within the last 100 chars
                sentence_break = text.rfind('.', start + self.chunk_size - 100, end)
                if sentence_break != -1 and sentence_break > start:
                    end = sentence_break + 1
                else:
                    # Fall back to word boundary
                    word_break = text.rfind(' ', start + self.chunk_size - 50, end)
                    if word_break != -1 and word_break > start:
                        end = word_break
            
            chunk_text = text[start:end].strip()
            if chunk_text:
                chunk_metadata = metadata.copy()
                chunk_metadata.update({
                    "chunk_id": chunk_id,
                    "chunk_start": start,
                    "chunk_end": end
                })
                
                chunks.append({
                    "id": str(uuid.uuid4()),
                    "text": chunk_text,
                    "metadata": chunk_metadata
                })
                chunk_id += 1
            
            # Move start position with overlap
            start = max(start + 1, end - self.chunk_overlap)
            if start >= len(text):
                break
        
        return chunks
    
    def ingest_pdf(self, pdf_path: Path, course_tag: str = None) -> List[Dict[str, Any]]:
        """Extract text from PDF and create chunks."""
        try:
            doc = fitz.open(pdf_path)
            all_chunks = []
            
            for page_num in range(len(doc)):
                page = doc[page_num]
                text = page.get_text()
                
                if text.strip():
                    metadata = {
                        "source_type": "pdf",
                        "source_path": str(pdf_path),
                        "title": pdf_path.stem,
                        "page_number": page_num + 1,
                        "course_tag": course_tag or settings.default_course_tag
                    }
                    
                    page_chunks = self.chunk_text(text, metadata)
                    all_chunks.extend(page_chunks)
            
            doc.close()
            logger.info(f"Extracted {len(all_chunks)} chunks from {pdf_path}")
            return all_chunks
            
        except Exception as e:
            logger.error(f"Error processing PDF {pdf_path}: {e}")
            return []
    
    def ingest_folder(self, folder_path: Path, course_tag: str = None) -> List[Dict[str, Any]]:
        """Ingest all PDFs from a folder."""
        all_chunks = []
        pdf_files = list(folder_path.glob("*.pdf"))
        
        if not pdf_files:
            logger.warning(f"No PDF files found in {folder_path}")
            return []
        
        logger.info(f"Found {len(pdf_files)} PDF files to process")
        
        for pdf_file in pdf_files:
            chunks = self.ingest_pdf(pdf_file, course_tag)
            all_chunks.extend(chunks)
        
        logger.info(f"Total chunks extracted: {len(all_chunks)}")
        return all_chunks
    
    def ingest_url(self, url: str, course_tag: str = None) -> List[Dict[str, Any]]:
        """Scrape and process a single URL."""
        try:
            # Download the page
            response = httpx.get(url, timeout=30, follow_redirects=True)
            response.raise_for_status()
            
            # Extract clean text with trafilatura
            extracted = trafilatura.extract(
                response.content,
                output_format='xml',
                include_comments=False,
                include_tables=True,
                include_links=False,
                url=url
            )
            
            if not extracted:
                logger.warning(f"No content extracted from {url}")
                return []
            
            # Parse the XML to extract text and structure
            import xml.etree.ElementTree as ET
            try:
                root = ET.fromstring(f"<root>{extracted}</root>")
                text_content = ""
                current_section = ""
                
                for elem in root.iter():
                    if elem.tag in ['h1', 'h2', 'h3', 'h4', 'h5', 'h6']:
                        current_section = elem.text.strip() if elem.text else ""
                        text_content += f"\n\n## {current_section}\n\n"
                    elif elem.tag == 'p' and elem.text:
                        text_content += elem.text.strip() + "\n\n"
                    elif elem.tag in ['li', 'item'] and elem.text:
                        text_content += f"- {elem.text.strip()}\n"
                
            except ET.ParseError:
                # Fallback: use raw extracted text
                text_content = trafilatura.extract(response.content, output_format='txt', url=url)
            
            if not text_content or not text_content.strip():
                logger.warning(f"No text content extracted from {url}")
                return []
            
            # Create chunks
            parsed_url = urlparse(url)
            title = parsed_url.netloc + parsed_url.path
            
            metadata = {
                "source_type": "url",
                "source_url": url,
                "title": title,
                "domain": parsed_url.netloc,
                "course_tag": course_tag or settings.default_course_tag
            }
            
            chunks = self.chunk_text(text_content, metadata)
            logger.info(f"Extracted {len(chunks)} chunks from {url}")
            return chunks
            
        except Exception as e:
            logger.error(f"Error processing URL {url}: {e}")
            return []
    
    def ingest_urls(self, urls: List[str], course_tag: str = None) -> List[Dict[str, Any]]:
        """Ingest multiple URLs."""
        all_chunks = []
        
        for url in urls:
            chunks = self.ingest_url(url, course_tag)
            all_chunks.extend(chunks)
        
        logger.info(f"Total chunks from {len(urls)} URLs: {len(all_chunks)}")
        return all_chunks