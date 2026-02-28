# ADR-0001: Multi-Tenancy Strategy for Vector Store

**Status**: Accepted  
**Date**: December 2025  
**Decision Makers**: Staff Engineer, Tech Lead

---

## Context

ClassroomRAG needs to support multi-tenant isolation where:
- Multiple **workspaces** (organizations/schools) exist
- Each workspace has multiple **courses**
- Students in Course A should NOT see documents from Course B
- Vector search must be scoped to the user's course

We need to decide how to implement tenant isolation in the vector database.

---

## Decision Drivers

1. **Security**: Strict data isolation between tenants
2. **Performance**: Fast queries at scale (1000s of courses)
3. **Operational complexity**: Easy to manage and debug
4. **Cost**: Efficient resource utilization
5. **Scalability**: Support growth without redesign

---

## Options Considered

### Option 1: Separate Qdrant Collection per Workspace

```
Collections:
- workspace_abc_vectors
- workspace_xyz_vectors
- workspace_123_vectors
```

**Pros:**
- Complete physical isolation
- Easy to delete workspace data
- No filter overhead in queries

**Cons:**
- Collection explosion (100 workspaces = 100 collections)
- Harder to manage indexes consistently
- Cannot do cross-workspace search if ever needed
- More memory overhead (each collection has its own index)

### Option 2: Separate Collection per Course

```
Collections:
- course_cs101_vectors
- course_math201_vectors
- ...
```

**Pros:**
- Maximum isolation
- Very fast queries (no filtering)

**Cons:**
- Massive collection explosion (1000s)
- Operational nightmare
- Cannot aggregate at workspace level

### Option 3: Single Collection with Payload Filters (SELECTED)

```
Single Collection: classroom_rag

Payload fields:
- workspace_id: "ws-abc"
- course_id: "course-123"
- document_id: "doc-456"
```

Query with filter:
```python
results = client.search(
    collection_name="classroom_rag",
    query_vector=embedding,
    query_filter=Filter(
        must=[
            FieldCondition(key="course_id", match=MatchValue(value=course_id))
        ]
    ),
    limit=10
)
```

**Pros:**
- Single collection to manage
- Payload filtering is highly optimized in Qdrant
- Easy cross-course search if needed (e.g., workspace-wide)
- Better memory utilization (shared index)
- Simpler backup/restore

**Cons:**
- Requires filter on every query (negligible overhead with keyword index)
- Deletion requires filter-based delete (slightly slower)

---

## Decision

**We will use Option 3: Single Collection with Payload Filters**

Rationale:
1. Qdrant's payload filtering is highly optimized with keyword indexes
2. Typical query overhead is < 5ms even with millions of vectors
3. Simpler operational model (one collection, one backup, one index)
4. Proven pattern used by production RAG systems at scale
5. Allows flexibility for future cross-course/workspace features

---

## Implementation Details

### Payload Schema

```json
{
  "workspace_id": "uuid-string",       // Required, indexed
  "course_id": "uuid-string",          // Required, indexed
  "document_id": "uuid-string",        // Required, indexed
  "document_version": 1,               // For incremental updates
  "chunk_index": 0,
  "text": "chunk content...",
  "source_type": "pdf",
  "filename": "lecture.pdf",
  "page_number": 5,
  "section": "Introduction",
  "heading": "Binary Trees",
  "uploaded_by": "user@email.com",
  "created_at": "2025-12-01T00:00:00Z"
}
```

### Index Configuration

```python
client.create_payload_index(
    collection_name="classroom_rag",
    field_name="workspace_id",
    field_schema=PayloadSchemaType.KEYWORD
)
client.create_payload_index(
    collection_name="classroom_rag",
    field_name="course_id",
    field_schema=PayloadSchemaType.KEYWORD
)
client.create_payload_index(
    collection_name="classroom_rag",
    field_name="document_id",
    field_schema=PayloadSchemaType.KEYWORD
)
```

### Security Enforcement

All vector queries MUST include course_id filter:
```python
# In retriever.py
def search(self, query: str, course_id: str, k: int = 10):
    if not course_id:
        raise ValueError("course_id is required for tenant isolation")
    
    return self.client.search(
        collection_name="classroom_rag",
        query_vector=self.embed(query),
        query_filter=Filter(
            must=[
                FieldCondition(
                    key="course_id",
                    match=MatchValue(value=course_id)
                )
            ]
        ),
        limit=k
    )
```

---

## Consequences

### Positive
- Clean, maintainable architecture
- Proven scalability pattern
- Easy to reason about data flow

### Negative
- Must ensure filter is always applied (enforce at retriever layer)
- Bulk deletes slightly slower (but acceptable)

### Risks
- Developer accidentally omits filter → data leak
  - **Mitigation**: Filter required at retriever interface level

---

## References

- [Qdrant Filtering Documentation](https://qdrant.tech/documentation/concepts/filtering/)
- [Multi-Tenancy in Vector DBs](https://www.pinecone.io/learn/multi-tenancy/)
- Internal benchmark: 10ms query time with 1M vectors + filter

---

**END OF ADR-0001**
