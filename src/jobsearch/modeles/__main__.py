"""`uv run python -m jobsearch.modeles` : refait les modèles de CV et Lettre.docx."""

from . import refaire

for chemin in refaire():
    print(chemin)
