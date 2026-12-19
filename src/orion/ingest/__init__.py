"""M1 distiller v0, slice 1: transcript ingest + mention extraction (SPEC-v0.1 §5.1-§5.3).

Pipeline: manifest/rights gate -> pinned transcript -> deterministic segmentation ->
model-proposed mentions -> deterministic anchor resolution -> audit log + coverage report.
The model proposes; every offset, hash, id and quote in an emitted mention is computed here.
"""
