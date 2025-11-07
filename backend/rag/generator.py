from typing import List, Dict
from models import Citation
import re

class MockLLMGenerator:
    """
    Mock LLM generator for testing.
    Will be replaced with actual Ollama integration.
    """
    
    def generate_answer(self, question: str, context_chunks: List[Dict]) -> tuple[str, List[Citation]]:
        """
        Generate answer from context chunks.
        Returns (answer, citations).
        """
        if not context_chunks:
            return "Not found in provided materials.", []
        
        # Extract unique sources
        citations = []
        sources_text = []
        
        for chunk in context_chunks:
            citation = self._create_citation(chunk)
            if citation not in citations:
                citations.append(citation)
            sources_text.append(chunk['text'][:200])  # First 200 chars
        
        # Mock answer generation
        answer = self._mock_generate(question, sources_text, citations)
        
        return answer, citations
    
    def _create_citation(self, chunk: Dict) -> Citation:
        """
        Create citation from chunk metadata.
        """
        citation = Citation(
            source_type=chunk.get('source_type', 'unknown'),
            filename=chunk.get('filename'),
            url=chunk.get('url'),
            page_number=chunk.get('page_number'),
            section=chunk.get('section'),
            heading=chunk.get('heading'),
            text_snippet=chunk['text'][:150] + '...' if len(chunk['text']) > 150 else chunk['text']
        )
        return citation
    
    def _mock_generate(self, question: str, sources: List[str], citations: List[Citation]) -> str:
        """
        Mock answer generation - creates coherent answers from retrieved chunks.
        """
        if not sources:
            return "Not found in provided materials."
        
        # Clean and filter sources
        def clean_text(text):
            """Remove headers, copyright notices, and clean up text."""
            lines = text.split('\n')
            cleaned_lines = []
            for line in lines:
                line = line.strip()
                # Skip common headers and copyright notices
                if any(skip in line.lower() for skip in [
                    'chapter ', 'these materials are ©', 'any dissemination',
                    'all rights reserved', 'copyright', 'page ', '|', 'table of contents'
                ]):
                    continue
                if line and len(line) > 10:  # Keep meaningful lines
                    cleaned_lines.append(line)
            return ' '.join(cleaned_lines)
        
        # Extract and clean relevant information
        cleaned_sources = []
        for source in sources[:5]:
            cleaned = clean_text(source)
            if cleaned and len(cleaned) > 50:  # Only substantial content
                cleaned_sources.append(cleaned)
        
        if not cleaned_sources:
            # Fallback to original sources if cleaning removes everything
            cleaned_sources = [s.strip() for s in sources[:3] if len(s.strip()) > 50]
        
        if not cleaned_sources:
            return "Not found in provided materials."
        
        # Create answer intro
        answer_intro = "Based on the course materials:\n\n"
        
        # Combine most relevant chunks
        main_content = " ".join(cleaned_sources[:2])
        
        # Limit length
        if len(main_content) > 600:
            # Find last complete sentence within limit
            cutoff = main_content[:600].rfind('.')
            if cutoff > 400:
                main_content = main_content[:cutoff + 1]
            else:
                main_content = main_content[:600] + "..."
        
        answer = answer_intro + main_content
        
        # Add concise source reference
        if citations:
            unique_sources = set()
            for cit in citations[:3]:
                if cit.filename:
                    unique_sources.add(cit.filename)
                elif cit.url:
                    unique_sources.add(cit.url)
            
            if unique_sources:
                sources_list = list(unique_sources)[:2]
                answer += f"\n\n📚 Main sources: {', '.join(sources_list)}"
        
        return answer
    
    def _format_citation(self, citation: Citation) -> str:
        """
        Format citation for inline display.
        """
        if citation.source_type == 'pdf':
            page_info = f", p.{citation.page_number}" if citation.page_number else ""
            heading_info = f", \"{citation.heading}\"" if citation.heading else ""
            return f"(PDF: {citation.filename}{page_info}{heading_info})"
        elif citation.source_type == 'web':
            return f"(Web: {citation.url})"
        elif citation.source_type == 'docx':
            section_info = f", \"{citation.section}\"" if citation.section else ""
            return f"(DOCX: {citation.filename}{section_info})"
        elif citation.source_type == 'pptx':
            slide_info = f", slide {citation.page_number}" if citation.page_number else ""
            return f"(PPTX: {citation.filename}{slide_info})"
        else:
            return f"({citation.source_type}: {citation.filename or citation.url})"
