"""Trusted operator command: export explicit, non-player pack data. Not callable by the bot."""
from __future__ import annotations
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from .knowledge import document_chunks

# Never ingest world/, logs/, player files, secrets, server.properties, or arbitrary configs.
ROOTS = ('kubejs/server_scripts', 'kubejs/startup_scripts', 'kubejs/client_scripts', 'kubejs/data',
         'kubejs/assets', 'config/ftbquests/quests', 'patchouli_books')
SUFFIXES = {'.js', '.json', '.snbt', '.md', '.txt'}


def build_snapshot(server: Path, notes: Path | None = None):
    server = server.resolve(strict=True)
    documents, files, translations = [], [], {}
    for prefix in ROOTS:
        root = server/prefix
        if not root.is_dir():
            continue
        for path in sorted(root.rglob('*')):
            if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(server):
                continue
            if prefix == 'kubejs/assets' and (
                    'lang' not in path.relative_to(root).parts
                    or path.name not in ('ko_kr.json','en_us.json')):
                continue
            if path.suffix not in SUFFIXES or path.stat().st_size > 2_000_000:
                continue
            # Documentation languages relevant to Korean/English retrieval only.
            if any(p in ('zh_cn','zh_tw','ja_jp','ru_ru','de_de','es_es','fr_fr') for p in path.parts):
                continue
            raw = path.read_bytes()
            try:
                text = raw.decode('utf-8')
            except UnicodeDecodeError:
                continue
            relative = str(path.relative_to(server))
            if prefix == 'kubejs/assets' and path.name == 'ko_kr.json':
                try:
                    entries = json.loads(text)
                except json.JSONDecodeError:
                    entries = {}
                if isinstance(entries, dict):
                    for key, value in entries.items():
                        match = re.fullmatch(r'(?:item|block)\.([a-z0-9_]+)\.([a-z0-9_]+)',key)
                        if not match or not isinstance(value,str) or not re.search('[가-힣]',value):
                            continue
                        label = re.sub(r'\s+','',value)
                        if len(label)<3 or '%' in label:
                            continue
                        item_id = f'{match[1]}:{match[2]}'
                        if item_id not in translations.setdefault(label,[]):
                            translations[label].append(item_id)
            files.append({'path':relative,'sha256':hashlib.sha256(raw).hexdigest()})
            documents.extend(document_chunks(relative,text))
    if notes:
        for path in sorted(notes.glob('*.md')):
            if path.is_symlink() or path.name.startswith('.'):
                continue
            raw = path.read_bytes()
            label = 'operator-notes/'+path.name
            files.append({'path':label,'sha256':hashlib.sha256(raw).hexdigest()})
            documents.extend(document_chunks(label,raw.decode()))
    if not files:
        raise ValueError('No allowlisted pack sources found')
    # Hash jars as deployment identity; never load or execute them.
    mods = []
    for path in sorted((server/'mods').glob('*.jar')):
        if path.is_symlink():
            continue
        with path.open('rb') as stream:
            digest = hashlib.file_digest(stream,'sha256').hexdigest()
        mods.append({'name':path.name,'sha256':digest})
    snapshot_id = hashlib.sha256(json.dumps({'files':files,'mods':mods},sort_keys=True).encode()).hexdigest()
    return {'manifest': {'snapshot_id':snapshot_id,'captured_at':datetime.now(timezone.utc).isoformat(),
                         'kind':'static_pack_sources_not_live_world','files':files,'mods':mods},
            'documents':documents, 'translations':translations}
