"""Search equivalence only. Never an identity, merge or ownership decision."""
import re
TRANSLATION={'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'ђ': 'dj', 'е': 'e', 'ж': 'z', 'з': 'z', 'и': 'i', 'ј': 'j', 'к': 'k', 'л': 'l', 'љ': 'lj', 'м': 'm', 'н': 'n', 'њ': 'nj', 'о': 'o', 'п': 'p', 'р': 'r', 'с': 's', 'т': 't', 'ћ': 'c', 'у': 'u', 'ф': 'f', 'х': 'h', 'ц': 'c', 'ч': 'c', 'џ': 'dz', 'ш': 's', 'č': 'c', 'ć': 'c', 'đ': 'dj', 'š': 's', 'ž': 'z', 'А': 'a', 'Б': 'b', 'В': 'v', 'Г': 'g', 'Д': 'd', 'Ђ': 'dj', 'Е': 'e', 'Ж': 'z', 'З': 'z', 'И': 'i', 'Ј': 'j', 'К': 'k', 'Л': 'l', 'Љ': 'lj', 'М': 'm', 'Н': 'n', 'Њ': 'nj', 'О': 'o', 'П': 'p', 'Р': 'r', 'С': 's', 'Т': 't', 'Ћ': 'c', 'У': 'u', 'Ф': 'f', 'Х': 'h', 'Ц': 'c', 'Ч': 'c', 'Џ': 'dz', 'Ш': 's', 'Č': 'c', 'Ć': 'c', 'Đ': 'dj', 'Š': 's', 'Ž': 'z'}

def fold(value):
    value=''.join(TRANSLATION.get(c,c) for c in (value or '')).lower()
    return re.sub('[^a-z0-9]+',' ',value).strip()

def matches(row,query):
    q=fold(query)
    if not q:return False
    return any(q in fold(row.get(k)) for k in ['naziv','opis','sud_naziv','tuzilac','tuzeni']) or q.replace(' ','') in fold(row.get('broj_predmeta')).replace(' ','')
