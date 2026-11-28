from __future__ import annotations
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

SEARCH_TERMS = {
    '와인': 'wine vinery wine_keg',
    '숙성': 'aging_cask ancient_cask aged',
    '품질': 'quality_food quality fertilizer',
    '가격': 'shipping price value',
    '판매': 'shipping price value',
    'v22': 'mrpack prism import',
    '설치': 'prism import java',
    '적용': 'prism import',
}


def tokens(text: str) -> list[str]:
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text).lower()
    words = re.findall(r"[a-z0-9_]{2,}|[가-힣]{2,}", text)
    # Keep exact item IDs AND components so template-generated stone_${type} recipes match.
    parts = [part for word in words if '_' in word for part in word.split('_') if len(part)>1]
    # Korean particles and verb endings often change the surface word in a question.
    # Short ngrams let "품질을" find "품질" without a pack-specific synonym list.
    korean = [word[i:i+size] for word in words if re.fullmatch(r'[가-힣]+', word)
              for size in (2, 3) for i in range(len(word)-size+1)]
    return words + parts + korean


class Knowledge:
    def __init__(self, path: Path):
        data = json.loads(path.read_text())
        self.manifest = data["manifest"]
        self.documents = {d["id"]: d for d in data["documents"]}
        self.translations = data.get('translations',{})
        if not self.documents:
            raise ValueError("knowledge snapshot is empty")
        self.counters = {key: Counter(tokens(d["path"] + " " + d["text"]))
                         for key, d in self.documents.items()}
        self.frequency = Counter(word for counts in self.counters.values() for word in counts)

    def search(self, queries: list[str], limit=16):
        rankings = []
        expanded = []
        for query in queries[:7]:
            lower = query.lower()
            terms = [value for phrase, value in SEARCH_TERMS.items() if phrase in lower]
            normalized = re.sub(r'\s+','',query)
            names = sorted((name for name in self.translations if name in normalized),key=len,reverse=True)
            terms.extend(item for name in names[:3] for item in self.translations[name][:3])
            expanded.append(' '.join([query, *terms]))
        for query in expanded:
            version = re.search(r'\bv\d{1,3}\b', query.lower())
            terms = set(tokens(query))
            scores = {}
            for key, counts in self.counters.items():
                if version and not counts[version.group()]:
                    continue
                score = sum(min(counts[t], 4) / (self.frequency[t] ** 0.5)
                            for t in terms if counts[t])
                path = self.documents[key]['path']
                if path.startswith('operator-notes/'):
                    score *= 4
                if '/recipes/' in path or '/shops/' in path:
                    score *= 2.5
                if '/client_scripts/' in path or '/customMachines/' in path:
                    score *= 1.7
                if '/lang/' in path:
                    score *= 0.18
                if '/dialog/dialogs/' in path:
                    score *= 0.12
                if '/loot_tables/' in path:
                    score *= 0.35
                if score:
                    scores[key] = score
            note_scores = [score for key, score in scores.items()
                           if self.documents[key]['path'].startswith('operator-notes/')]
            best_note = max(note_scores, default=0)
            scores = {key:score for key,score in scores.items()
                      if (not self.documents[key]['path'].startswith('operator-notes/')
                          or score >= best_note * 0.3)}
            rankings.append(sorted(scores, key=lambda k: (-scores[k], k)))
        # Round-robin different questions: an NPC-location premise must not bury the tool recipe.
        selected = []
        for rank in range(limit):
            for ranking in rankings:
                if rank<len(ranking) and ranking[rank] not in selected:
                    selected.append(ranking[rank])
                    if len(selected)>=limit:
                        return [self.documents[k] for k in selected]
        return [self.documents[k] for k in selected]


def document_chunks(path: str, text: str):
    # Preserve source locations, including long JSON lines, within a bounded input budget.
    lines = text.splitlines()
    current, start, length = [], 1, 0
    for number, line in enumerate(lines, 1):
        for offset in range(0, max(len(line), 1), 2800):
            part = line[offset:offset + 2800]
            if current and length + len(part) > 3500:
                body = "\n".join(current)
                yield {"id": hashlib.sha256((path + str(start) + body).encode()).hexdigest()[:16],
                       "path": path, "line": start, "text": body}
                current, start, length = [], number, 0
            if not current:
                start = number
            current.append(part)
            length += len(part) + 1
    if current:
        body = "\n".join(current)
        yield {"id": hashlib.sha256((path + str(start) + body).encode()).hexdigest()[:16],
               "path": path, "line": start, "text": body}
