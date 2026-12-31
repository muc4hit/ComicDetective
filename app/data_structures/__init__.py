"""
ComicDetective'in VERİ YAPILARI paketi.

Projenin dört veri yapısı bu klasörde, her biri ayrı bir
dosyada ve ayrı bir sınıf olarak tanımlanmıştır:

    graph.py                 -> RelationshipGraph   (GRAPH)       Relationship Map
    character_dictionary.py  -> CharacterDictionary (DICTIONARY)  ComicVerse
    stack.py                 -> Stack               (STACK)       Karakter gezinme geçmişi
    queue.py                 -> Queue               (QUEUE)       Araştırma sırası + BFS

Kodda bu yapıların kullanıldığı her yer "[VERİ YAPISI: ...]" etiketiyle
işaretlenmiştir. VS Code'da Ctrl+Shift+F ile "VERİ YAPISI" aratarak hepsini
bulabilirsiniz.
"""

from app.data_structures.graph import RelationshipGraph
from app.data_structures.character_dictionary import CharacterDictionary
from app.data_structures.stack import Stack
from app.data_structures.queue import Queue

__all__ = ["RelationshipGraph", "CharacterDictionary", "Stack", "Queue"]
