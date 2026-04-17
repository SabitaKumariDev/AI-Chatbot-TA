"""
ClassroomRAG Evaluation Harness
================================
A practical evaluation and regression-testing framework for RAG retrieval
quality and answer faithfulness.

Modules:
- dataset    : Dataset loading and schema validation
- metrics    : Retrieval quality metrics (Hit@K, MRR, recall)
- answer_eval: Answer groundedness / faithfulness scoring
- regression : Baseline storage and regression comparison
- reporter   : JSON + Markdown report generation
- runner     : Main evaluation orchestrator
- seed       : Seed fixture data for evaluation runs
- cli        : Command-line entry point
"""
