"""Temporal layer of ChronoLegal.

* temporal_expressions — find and normalise dates / ranges / relative cues
* sentences            — legal-text sentence splitter shared with verification
* event_extractor      — legal events (with source passages) from a judgment
* relations            — interval logic, cue relations, contradiction checks
* knowledge_graph      — NetworkX temporal knowledge graph + JSON form
* store                — per-judgment graph persistence (JSON files, no DB)
* reasoning            — temporal question intent + graph reasoning
"""
