# ADR-0003: Citation Strategy and Metadata Model

**Status**: Accepted  
**Date**: December 2025  
**Decision Makers**: Staff Engineer, Tech Lead

---

## Context

A core requirement of ClassroomRAG is providing accurate, verifiable citations:
- Every answer must be grounded in retrieved context
- Users must be able to verify claims by navigating to sources
- Different source types need different citation formats
- Citations must be precise (page number, section, URL anchor)

We need to define:
1. What metadata to capture during ingestion
2. How to store and index this metadata
3. How to present citations in the UI
4. How to enable source navigation

---

## Decision Drivers

1. **Accuracy**: Citations must point to exact locations
2. **Verifiability**: Users can click and navigate to source
3. **Consistency**: Uniform citation format across source types
4. **Parsability**: LLM can generate structured citations
5. **Storage efficiency**: Don't store redundant data

---

## Citation Requirements by Source Type

### PDF Documents
- **Required**: filename, page_number
- **Optional**: section heading (from TOC), paragraph
- **Display**: `[PDF: lecture.pdf, p.14, "Binary Trees"]`
- **Navigation**: Open PDF viewer at page

### DOCX Documents
- **Required**: filename
- **Optional**: heading/section, paragraph index
- **Display**: `[DOCX: notes.docx, "Chapter 3: Trees"]`
- **Navigation**: Download with highlight (future)

### PPTX Presentations
- **Required**: filename, slide_number
- **Optional**: slide title
- **Display**: `[PPTX: slides.pptx, slide 5, "Data Structures"]`
- **Navigation**: Open at slide (future)

### Web Pages
- **Required**: url
- **Optional**: page title, section heading, anchor
- **Display**: `[Web: example.com/docs, "Installation"]`
- **Navigation**: Direct link with anchor

### TXT Files
- **Required**: filename
- **Optional**: line range, paragraph index
- **Display**: `[TXT: readme.txt, lines 45-60]`
- **Navigation**: Download with highlight (future)

---

## Decision: Unified Citation Schema

### Chunk Metadata Schema

```python
class ChunkMetadata(BaseModel):
    """Metadata stored with each vector chunk"""
    
    # Required fields
    source_type: Literal['pdf', 'docx', 'pptx', 'txt', 'web']
    document_id: str  # UUID reference
    chunk_index: int
    
    # Source identification
    filename: Optional[str] = None  # For files
    url: Optional[str] = None       # For web
    title: Optional[str] = None     # Page/document title
    
    # Location within source
    page_number: Optional[int] = None      # PDF, PPTX slides
    section: Optional[str] = None          # Heading hierarchy
    heading: Optional[str] = None          # Immediate heading
    paragraph_index: Optional[int] = None  # For DOCX, TXT
    line_start: Optional[int] = None       # For TXT
    line_end: Optional[int] = None         # For TXT
    anchor: Optional[str] = None           # For web (URL#anchor)
    
    # Tenant isolation
    workspace_id: str
    course_id: str
    
    # Version tracking
    document_version: int = 1
    
    # Audit
    uploaded_by: str
    created_at: datetime
```

### Citation Response Schema

```python
class Citation(BaseModel):
    """Citation returned in API response"""
    
    source_type: str
    
    # Display info
    display_name: str      # "lecture.pdf" or "example.com/docs"
    display_location: str  # "p.14" or "slide 5" or "Installation"
    
    # Navigation
    document_id: str
    url: Optional[str] = None        # Direct link if web
    page_number: Optional[int] = None
    anchor: Optional[str] = None
    
    # Context
    text_snippet: str      # First 150 chars of chunk
    relevance_score: float # 0.0 to 1.0
    
    def to_display_string(self) -> str:
        """Format for inline citation"""
        loc = f", {self.display_location}" if self.display_location else ""
        return f"[{self.source_type.upper()}: {self.display_name}{loc}]"
```

---

## Implementation Details

### 1. Ingestion: Capture Rich Metadata

```python
# pdf_parser.py
def extract_text_from_pdf(file_content: bytes, filename: str) -> List[Dict]:
    chunks = []
    pdf = PyPDF2.PdfReader(BytesIO(file_content))
    
    # Try to extract TOC for section info
    toc = extract_toc(pdf) if hasattr(pdf, 'outline') else {}
    
    for page_num, page in enumerate(pdf.pages, 1):
        text = page.extract_text()
        if text.strip():
            # Detect headings using font size heuristics
            heading = detect_heading(text)
            section = toc.get(page_num, None)
            
            chunks.append({
                'text': text.strip(),
                'source_type': 'pdf',
                'filename': filename,
                'page_number': page_num,
                'section': section,
                'heading': heading,
            })
    
    return chunks
```

```python
# web_parser.py
def extract_text_from_url(url: str) -> List[Dict]:
    chunks = []
    soup = BeautifulSoup(requests.get(url).text, 'html.parser')
    
    title = soup.title.string if soup.title else url
    current_heading = None
    
    for element in soup.find_all(['h1', 'h2', 'h3', 'h4', 'p']):
        text = element.get_text(strip=True)
        if not text:
            continue
        
        if element.name.startswith('h'):
            current_heading = text
        
        # Capture element ID for anchor links
        element_id = element.get('id', '')
        anchor = f"#{element_id}" if element_id else None
        
        chunks.append({
            'text': text,
            'source_type': 'web',
            'url': url,
            'title': title,
            'heading': current_heading,
            'anchor': anchor,
        })
    
    return chunks
```

### 2. Storage: Qdrant Payload

```python
# vector_store.py
def add_chunk(self, chunk: Dict, embedding: List[float], metadata: ChunkMetadata):
    self.client.upsert(
        collection_name="classroom_rag",
        points=[
            PointStruct(
                id=str(uuid.uuid4()),
                vector=embedding,
                payload={
                    "text": chunk['text'],
                    "source_type": metadata.source_type,
                    "document_id": metadata.document_id,
                    "workspace_id": metadata.workspace_id,
                    "course_id": metadata.course_id,
                    "filename": metadata.filename,
                    "url": metadata.url,
                    "title": metadata.title,
                    "page_number": metadata.page_number,
                    "section": metadata.section,
                    "heading": metadata.heading,
                    "anchor": metadata.anchor,
                    "document_version": metadata.document_version,
                    "chunk_index": metadata.chunk_index,
                    "uploaded_by": metadata.uploaded_by,
                    "created_at": metadata.created_at.isoformat(),
                }
            )
        ]
    )
```

### 3. Retrieval: Build Citation Objects

```python
# retriever.py
def retrieve_with_citations(self, query: str, course_id: str, k: int = 8) -> Tuple[List[Dict], List[Citation]]:
    results = self.vector_store.search(
        query_embedding=self.embed(query),
        filter={"course_id": course_id},
        limit=k
    )
    
    chunks = []
    citations = []
    
    for result in results:
        payload = result.payload
        
        # Build citation
        citation = Citation(
            source_type=payload['source_type'],
            display_name=payload.get('filename') or payload.get('url', 'Unknown'),
            display_location=self._format_location(payload),
            document_id=payload['document_id'],
            url=payload.get('url'),
            page_number=payload.get('page_number'),
            anchor=payload.get('anchor'),
            text_snippet=payload['text'][:150],
            relevance_score=result.score
        )
        
        chunks.append({
            'text': payload['text'],
            'metadata': payload
        })
        citations.append(citation)
    
    return chunks, citations

def _format_location(self, payload: Dict) -> str:
    """Format location string based on source type"""
    if payload['source_type'] == 'pdf':
        loc = f"p.{payload['page_number']}" if payload.get('page_number') else ""
        heading = f', "{payload["heading"]}"' if payload.get('heading') else ""
        return f"{loc}{heading}".strip(', ')
    
    elif payload['source_type'] == 'pptx':
        return f"slide {payload['page_number']}" if payload.get('page_number') else ""
    
    elif payload['source_type'] == 'web':
        return payload.get('heading', '')
    
    elif payload['source_type'] == 'docx':
        return payload.get('section', '')
    
    return ""
```

### 4. Generation: Prompt with Citations

```python
# generator.py
PROMPT_TEMPLATE = """You are a helpful teaching assistant. Answer the question based ONLY on the provided context.

IMPORTANT RULES:
1. Only use information from the provided context
2. Include inline citations in the format [Source X] where X is the source number
3. If the context doesn't contain relevant information, say "I don't have enough information in the provided materials to answer this question."
4. Never make up information or citations

CONTEXT:
{context}

SOURCES:
{sources}

QUESTION: {question}

ANSWER:"""

def generate_answer(self, question: str, chunks: List[Dict], citations: List[Citation]) -> str:
    # Build context with numbered citations
    context_parts = []
    sources_list = []
    
    for i, (chunk, citation) in enumerate(zip(chunks, citations), 1):
        context_parts.append(f"[Source {i}] {chunk['text']}")
        sources_list.append(f"[Source {i}]: {citation.to_display_string()}")
    
    prompt = PROMPT_TEMPLATE.format(
        context="\n\n".join(context_parts),
        sources="\n".join(sources_list),
        question=question
    )
    
    response = self.llm.generate(prompt)
    return response
```

### 5. Frontend: Clickable Citations

```jsx
// ChatMessage.jsx
function CitationLink({ citation }) {
  const handleClick = () => {
    if (citation.url) {
      // Web source - open in new tab with anchor
      const targetUrl = citation.anchor 
        ? `${citation.url}${citation.anchor}`
        : citation.url;
      window.open(targetUrl, '_blank');
    } else {
      // File source - open document viewer modal
      openDocumentViewer(citation.document_id, citation.page_number);
    }
  };

  return (
    <button 
      onClick={handleClick}
      className="citation-link text-blue-600 hover:underline"
    >
      [{citation.source_type.toUpperCase()}: {citation.display_name}
      {citation.display_location && `, ${citation.display_location}`}]
    </button>
  );
}
```

---

## Consequences

### Positive
- Rich, precise citations improve trust
- Clickable links enable verification
- Consistent format across source types
- Metadata supports future features (PDF viewer)

### Negative
- More storage per chunk (~500 bytes metadata)
- Parsing complexity for each source type
- UI needs to handle various citation formats

### Risks
- Heading detection may be inaccurate
  - **Mitigation**: Use heuristics + fallback to page number
- Web page structure varies widely
  - **Mitigation**: Best-effort extraction, always include URL

---

## Future Enhancements

1. **PDF Viewer Integration**: Show PDF with highlighted chunk
2. **Citation Confidence**: Show retrieval score as confidence indicator
3. **Cross-Reference**: Link related chunks across documents
4. **Citation Grouping**: Group multiple chunks from same page

---

**END OF ADR-0003**
