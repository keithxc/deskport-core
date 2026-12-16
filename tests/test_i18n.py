#!/usr/bin/env python3
"""Check the public UI-only boundary, locale registry and formatting safety."""

# Guard direct test/build entrypoints before local imports or output creation.
import sys as _storage_sys
_storage_sys.dont_write_bytecode = True
_storage_sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parents[1]))
import build_storage as _build_storage
if __name__ == '__main__':
    _build_storage.bootstrap()

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('core_ui_catalog', root/'i18n/catalog.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
languages = module.languages()
codes = [language['code'] for language in languages]
assert len(codes) == len(set(codes))
assert {'en','zh-Hans','zh-Hant','ja','fr','de','ar','ko','pt','es','bo','it','ru','id','tr','vi','th','nl','pl','uk','hi','ms'} == set(codes)
assert next(language for language in languages if language['code'] == 'ar')['direction'] == 'rtl'
rows = module.catalog()
records = module.records()
for platform in ('apple', 'android'):
    for source, row in module.catalog(platform).items():
        for code in codes:
            assert row.get(code), (platform, source, code)
            assert module.placeholders(source) == module.placeholders(row[code]), (platform, source, code)
for source, row in records.items():
    assert row['_platforms']['desktop'] or row['_platforms']['apple'] or row['_platforms']['android'] or row.get('_manual') or row.get('_web'), source
    for code, text in row.items():
        if code.startswith('_') or not text:
            continue
        # Qt numbered substitutions may reorder; native printf is checked in
        # order by the consumer before generating Apple/Android payloads.
        if code in codes:
            assert sorted(module.placeholders(source)) == sorted(module.placeholders(text)), (source, code)
    for context, translations in row.get('_qt', {}).items():
        for code, text in translations.items():
            if code in codes and text:
                assert sorted(module.placeholders(source)) == sorted(module.placeholders(text)), (source, context, code)
for source, row in records.items():
    if row.get('_web'):
        for code in codes:
            assert row.get('_webTranslations', {}).get('Browser', {}).get(code, row.get(code)), (source, code)
    for context, translations in row.get('_webTranslations', {}).items():
        assert context in row.get('_web', []), (source, context)
        for code, text in translations.items():
            assert code in codes and text, (source, context, code)
            assert sorted(module.placeholders(source)) == sorted(module.placeholders(text)), (source, context, code)
metadata = module.qt_catalogs()
for description in metadata.values():
    for context in description['contexts']:
        for message in context['messages']:
            assert message['source'] in records, message['source']
# These are wire/storage identifiers, not localizable UI text. Exact English
# UI labels such as "Connect" are separate from lowercase protocol messages.
for identifier in ('hello','displayPolicy','autoMaximize','videoRate','video-rate','video-pause',
                   'sessionTakeover','pairing-invite','saver','requestedBitrate',
                   'desktopTuning','main-mirror','main-only','extended'):
    assert identifier not in rows, identifier
assert module.placeholders('%1 %@ %.1f %d %% %2') == ['%1','%@','%.1f','%d','%%','%2']
print(f'PASS: {len(rows)} UI-only entries; {len(codes)} locales, direction and placeholder safety')
subprocess.run([sys.executable, str(root/'i18n/generate_manual.py'), '--check'], check=True)
