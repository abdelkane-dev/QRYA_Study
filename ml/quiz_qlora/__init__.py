"""Branchement du modèle « Qwen2.5-1.5B + QLoRA » (générateur de quiz) comme moteur custom de QRYA.

Le modèle ne tourne pas dans le backend : il tourne sur son « guichet » (API FastAPI, sur un GPU
Colab), et ce module l'appelle par Internet. Voir plugin.py.
"""
