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
        Mock answer generation.
        """
        # Simple keyword matching for demo
        question_lower = question.lower()
        
        # Generate answer based on first relevant source
        answer_parts = []
        
        for idx, source in enumerate(sources[:3]):  # Use top 3 sources
            if idx < len(citations):
                cit = citations[idx]
                cit_str = self._format_citation(cit)
                answer_parts.append(f"According to the materials {cit_str}, {source}")
        
        if answer_parts:
            answer = " ".join(answer_parts)
        else:
            answer = f"Based on the course materials, {sources[0]}" if sources else "Not found in provided materials."
        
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
