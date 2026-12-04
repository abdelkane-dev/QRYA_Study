"""Pipeline documentaire : extraction, nettoyage, découpage, sélection de passages.

Point d'entrée pour le backend : `process_file` (traitement) et `select_chunks` (génération).
"""
from .chunking import ChunkData
from .errors import ExtractionError
from .processing import ProcessedDocument, process_file
from .retrieval import Retriever, select_chunks

__all__ = ["ChunkData", "ExtractionError", "ProcessedDocument", "Retriever", "process_file", "select_chunks"]
