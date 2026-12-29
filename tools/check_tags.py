#!/usr/bin/env python3
"""Lint single-character Markdown prompts. Exit 0: OK, 1: invalid, 2: input error."""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

if __package__:
    from .artist_set import entry_nai5
else:
    from artist_set import entry_nai5

LABEL = re.compile(r'\s*\**\s*(Base Prompt|Character \d+|Undesired Content)\s*:?\s*\**\s*:?\s*', re.I)
ARTIST = re.compile(r'(?:(\d*\.?\d+)\s*::\s*)?artist\s*:\s*([^,:\n]+?)(\s*,?\s*::)?', re.I)
BANNED = re.compile(
    r'\b(best quality|amazing quality|very aesthetic|masterpiece|highres|absurdres|'
    r'year\s*20\d\d|high quality|normal quality|worst quality|low quality)\b|'
    r'\[bbox|\[text\b|\bN::|(?<![\w.+-])@[\w(]|</?artists?>|[\u4e00-\u9fff]', re.I)
CONFLICTS = (
    {'full body', 'cowboy shot', 'upper body', 'close-up'},
    {'from above', 'from below'}, {'standing', 'sitting', 'lying'},
    {'closed eyes', 'looking at viewer'}, {'full body', 'feet out of frame'},
)
# Only concrete staging cues count. Shared identity, outfits and rendering style do not.
STAGING = set().union(*CONFLICTS) | {
    'from side', 'eye level', 'wide angle', 'dutch angle', 'looking back',
    'leaning forward', 'arm outstretched', 'hand on hip', 'running', 'jumping',
    'backlight', 'rim light', 'wind', 'blurred foreground', 'depth of field',
}


def _artist_names(records) -> list[str]:
    if not isinstance(records, list):
        raise ValueError('expected {artists:[...]} or [...]')
    names = []
    for item in records:
        if isinstance(item, str):
            names.append(item)
        elif isinstance(item, dict):
            for key in ('name', 'artist', 'author'):
                if item.get(key):
                    names.append(str(item[key]))
                    break
    return names


def load_set(path: str) -> list[str]:
    data = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    return _artist_names(data.get('artists') if isinstance(data, dict) else data)


def load_group_set(path: str, selected_ids=None, rendered=None) -> tuple[list[str], dict[str, list[dict]]]:
    data = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    if not isinstance(data, dict):
        raise ValueError('--groups requires {artists:[...], entries:[...]}')
    names = _artist_names(data.get('artists'))
    records = data.get('entries')
    if not isinstance(records, list):
        raise ValueError('--groups requires entries:[...] in --set JSON')
    selected = set(selected_ids) if selected_ids is not None else set()
    entries = {}
    for number, record in enumerate(records, 1):
        if not isinstance(record, dict):
            raise ValueError(f'entries[{number}]: expected object')
        gid = record.get('id')
        if isinstance(gid, bool) or not isinstance(gid, (str, int)):
            raise ValueError(f'entries[{number}]: missing or invalid id')
        gid = str(gid).strip()
        if not gid:
            raise ValueError(f'entries[{number}]: missing or invalid id')
        if gid in entries:
            raise ValueError(f'ambiguous group id {gid!r}: duplicate entry')
        artists = record.get('artists')
        if artists is None and record.get('blocked') is True:
            artists = []
        if not isinstance(artists, list):
            raise ValueError(f'entry {gid}: artists must be a list')
        expected = []
        for position, item in enumerate(artists, 1):
            if not isinstance(item, dict):
                raise ValueError(f'entry {gid} artist {position}: missing name')
            valid = item.get('valid', True)
            if not isinstance(valid, bool):
                raise ValueError(f'entry {gid} artist {position}: valid must be a boolean')
            name = item.get('name')
            if valid:
                if not isinstance(name, str) or not name.strip():
                    raise ValueError(f'entry {gid} artist {position}: missing name')
                name = name.strip()
            elif not isinstance(name, str):
                name = ''
            weight = item.get('weight', 1)
            if isinstance(weight, bool) or not isinstance(weight, (int, float)):
                raise ValueError(f'entry {gid} artist {position}: weight must be a number')
            explicit = item.get('weight_explicit', False)
            if not isinstance(explicit, bool):
                raise ValueError(f'entry {gid} artist {position}: weight_explicit must be a boolean')
            expected.append({'name': name, 'weight': float(weight), 'weight_explicit': explicit, 'valid': valid})
        if gid in selected and record.get('blocked') is True and not any(e['valid'] is False for e in expected):
            raise ValueError(f'cannot verify group {gid!r}: entry is blocked')
        if rendered is not None and gid in selected:
            rendered[gid] = entry_nai5(record)
            if not rendered[gid]:
                raise ValueError(f'group {gid}: no complete artist string')
        entries[gid] = expected
    return names, entries


def _weight_text(value: float) -> str:
    return f'{value:g}'


def _check_group_artists(where: str, actual: list[dict], expected: list[dict]) -> list[str]:
    invalid = [e['name'] or '<empty>' for e in expected if e.get('valid') is False]
    if invalid:
        return [f'{where}: cannot verify group: entry has invalid artist(s) ' + ', '.join(repr(name) for name in invalid)]
    errors = []
    got_names = [a['name'] for a in actual]
    expected_names = [e['name'] for e in expected]
    if len(actual) != len(expected):
        return [f'{where}: artist count mismatch: expected {len(expected)}, got {len(actual)}']
    if got_names != expected_names:
        if sorted(got_names) == sorted(expected_names):
            errors.append(f'{where}: artist order mismatch: expected {expected_names}, got {got_names}')
        else:
            for position, (exp, act) in enumerate(zip(expected, actual), 1):
                if exp['name'] != act['name']:
                    errors.append(f'{where}: artist {position} name mismatch: expected {exp["name"]!r}, got {act["name"]!r}')
        return errors
    for position, (exp, act) in enumerate(zip(expected, actual), 1):
        actual_explicit = act['weight'] is not None
        actual_weight = float(act['weight']) if actual_explicit else 1.0
        expected_weight, expected_explicit = exp['weight'], exp['weight_explicit']
        name = exp['name']
        if actual_explicit != expected_explicit:
            if expected_explicit:
                errors.append(f'{where}: artist {position} {name!r}: expected explicit weight {_weight_text(expected_weight)}, got implicit')
            else:
                errors.append(f'{where}: artist {position} {name!r}: expected implicit weight, got explicit weight {_weight_text(actual_weight)}')
        elif actual_weight != expected_weight:
            errors.append(f'{where}: artist {position} {name!r}: weight mismatch: expected {_weight_text(expected_weight)}, got {_weight_text(actual_weight)}')
    return errors


def extract_prompt_groups(text: str) -> list[dict[str, str]]:
    groups = []
    lines = iter(text.splitlines())
    for line in lines:
        match = LABEL.fullmatch(line)
        if not match:
            continue
        label = match[1].lower()
        opener = next((s for s in lines if s.strip()), '')
        if not opener.strip().startswith('```'):
            raise ValueError(f'{label}: expected fenced code block')
        buf = []
        for row in lines:
            if row.strip() == '```':
                break
            buf.append(row)
        else:
            raise ValueError(f'{label}: unclosed code block')
        if not groups or label == 'base prompt':
            groups.append({})
        if label in groups[-1]:
            raise ValueError(f'duplicate block: {label}')
        groups[-1][label] = '\n'.join(buf).strip()
    return groups


def validate(text: str, allowed: list[str], series=False, groups=None, entries=None) -> dict:
    errors, warnings, used = [], [], []
    names = {s.casefold() for s in allowed}
    try:
        prompt_groups = extract_prompt_groups(text)
    except ValueError as exc:
        errors.append(str(exc))
        prompt_groups = []
    if not prompt_groups and not errors:
        errors.append('no Base Prompt block found')
    group_mode = groups is not None
    check_groups = group_mode and entries is not None and len(groups) == len(prompt_groups)
    if group_mode and entries is None:
        errors.append('--groups requires entries from --set')
        check_groups = False
    elif group_mode and len(groups) != len(prompt_groups):
        errors.append(f'--groups has {len(groups)} ids for {len(prompt_groups)} prompts')
        check_groups = False
    full_body = False
    recurring = Counter()
    series_sets = []
    for index, group in enumerate(prompt_groups, 1):
        prefix = f'prompt {index} ' if len(prompt_groups) > 1 else ''
        gid = groups[index - 1] if check_groups else None
        unverifiable = bool(check_groups and gid in entries and any(e.get('valid') is False for e in entries[gid]))
        fields = {}
        card_artists = []
        for key in ('base prompt', 'character 1'):
            if not group.get(key):
                errors.append(f'{prefix}missing or empty {key}')
        for label, block in group.items():
            where = prefix + label
            if label not in ('base prompt', 'character 1', 'undesired content'):
                errors.append(f'{where}: single character only')
            tags = []
            # Preserve the inner comma in weighted numeric names and quoted text.
            for raw in re.split(r',(?!(?:\s*::))(?=(?:[^"]*"[^"]*")*[^"]*$)', block):
                token = raw.strip()
                if not token:
                    continue
                artist = ARTIST.fullmatch(token)
                if artist:
                    weight, name, closing = artist.groups()
                    name = name.strip()
                    if label != 'base prompt' or not name or bool(weight) != bool(closing):
                        errors.append(f'{where}: malformed or misplaced artist: {token}')
                    if weight and name[-1:].isdigit() and ',' not in (closing or ''):
                        errors.append(f'{where}: digit-ending artist needs a comma before closing ::')
                    if not unverifiable and name.casefold() not in names:
                        errors.append(f'{where}: artist not in supplied set: {name!r}')
                    row = dict(name=name, weight=weight, block=where)
                    used.append(row)
                    if label == 'base prompt':
                        card_artists.append(row)
                    continue
                if re.search(r'\bartist\s*:', token, re.I):
                    errors.append(f'{where}: malformed artist: {token}')
                bad = BANNED.search(token)
                if bad:
                    errors.append(f'{where}: banned token: {bad[0]!r}')
                if re.search(r'\b(she|he|her|his|herself|himself|they|their)\b', token, re.I):
                    warnings.append(f'{where}: possible prose: {token}')
                tags.append(' '.join(token.casefold().split()))
            fields[label] = tags
        if check_groups:
            where = f'prompt {index} (group {gid})' if len(prompt_groups) > 1 else f'group {gid}'
            if gid not in entries:
                errors.append(f'{where}: unknown group id {gid!r}')
            else:
                errors.extend(_check_group_artists(where, card_artists, entries[gid]))
        base = fields.get('base prompt', [])
        char = fields.get('character 1', [])
        people = [t for t in base if re.fullmatch(r'\d+(?:girl|boy|other)s?', t)]
        if base.count('solo') != 1 or len(people) != 1 or people[0] not in ('1girl', '1boy', '1other'):
            errors.append(prefix + 'Base Prompt: expected exactly one 1girl/1boy/1other and solo')
        elif char[:1] != [people[0][1:]]:
            errors.append(prefix + 'Character 1: first tag must match Base Prompt gender')
        if any(t == 'solo' or re.fullmatch(r'\d+(?:girl|boy|other)s?', t) for t in char):
            errors.append(prefix + 'Character 1: person counts and solo belong in Base Prompt')
        counts = Counter(base + char)
        duplicates = sorted(t for t, n in counts.items() if n > 1)
        if duplicates:
            warnings.append(prefix + 'repeated tags: ' + ', '.join(duplicates))
        for choices in CONFLICTS:
            overlap = choices.intersection(counts)
            if len(overlap) > 1:
                warnings.append(prefix + 'check intent: ' + ', '.join(sorted(overlap)))
        full_body |= 'full body' in base
        if series:
            recurring.update(STAGING.intersection(base))
            series_sets.append((index, frozenset(t for t in base if t not in ('solo', 'anime illustration')
                                                 and not re.fullmatch(r'\d+(?:girl|boy|other)s?', t))))
    if series and len(series_sets) >= 2:
        series_warnings = []
        by_tags = {}
        for index, tags in series_sets:
            if tags:
                by_tags.setdefault(tags, []).append(index)
        for indices in by_tags.values():
            if len(indices) >= 2:
                series_warnings.append('identical Base tags (artists ignored) in prompts '
                                       + ', '.join(map(str, indices)) + '; intentional?')
        for left in range(len(series_sets)):
            for right in range(left + 1, len(series_sets)):
                first_index, first = series_sets[left]
                second_index, second = series_sets[right]
                if not first or not second or first == second:
                    continue
                shared = len(first & second)
                union = len(first | second)
                if shared >= 5 and shared * 5 >= union * 4:
                    series_warnings.append(f'near-identical Base tags in prompts {first_index}, {second_index} '
                                           f'(Jaccard {shared / union:.2f}, shared {shared}); intentional?')
        if not series_warnings and len(series_sets) >= 3:
            shared = sorted(t for t, count in recurring.items() if count == len(series_sets))
            if len(shared) >= 3:
                series_warnings.append('shared staging across all prompts; intentional? ' + ', '.join(shared))
        warnings.extend(series_warnings)
    return dict(ok=not errors, errors=errors, warnings=warnings, groups=len(prompt_groups),
                artists_used=used, artist_count=len(used), full_body=full_body)


GROUP_BASE = re.compile(
    r'^[ \t]*Artist Group:[ \t]*([0-9]{4})[ \t]*\n\s*'
    r'(Base Prompt:?[ \t]*\n\s*```(?:text)?[ \t]*\n\s*(?:anime illustration\s*,\s*)?)(?=1(?:girl|boy|other)\s*,)', re.I | re.M)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--set', help='canonical JSON; omit only for artist-free prompts')
    ap.add_argument('--file', required=True, help='Markdown prompts')
    ap.add_argument('--series', action='store_true', help='review duplicate or near-duplicate Base tags in a series')
    ap.add_argument('--groups', help='comma-separated entry ids from --set, one per prompt, in order')
    ap.add_argument('--assemble', metavar='NEW_MD', help='expand Artist Group lines and save validated Markdown')
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args(argv)
    try:
        text = Path(args.file).read_text(encoding='utf-8-sig')
        rendered = None
        ids = None
        if args.assemble is not None:
            if args.groups is not None or not args.set:
                raise ValueError('--assemble requires --set and replaces --groups')
            ids = [m[1] for m in GROUP_BASE.finditer(text)]
            if not ids or len(ids) != len(re.findall(r'(?im)^\s*Artist Group\b', text)):
                raise ValueError('expected Artist Group: NNNN before Base Prompt with optional anime illustration, then subject count')
            if re.search(r'(?i)artist\s*:', text):
                raise ValueError('draft already contains artist tags')
            rendered = {}
        elif args.groups is not None:
            if not args.set:
                raise ValueError('--groups requires --set with entries')
            ids = [gid.strip() for gid in args.groups.split(',')]
            if not all(ids):
                raise ValueError('--groups requires comma-separated non-empty ids')
        if ids is not None:
            allowed, entries = load_group_set(args.set, ids, rendered)
            unknown = [gid for gid in ids if gid not in entries]
            if unknown:
                raise ValueError('unknown group id: ' + ', '.join(repr(gid) for gid in dict.fromkeys(unknown)))
        else:
            allowed = load_set(args.set) if args.set else []
            entries = None
        if rendered is not None:
            text = GROUP_BASE.sub(lambda m: m[2] + rendered[m[1]] + ', ', text)
        result = validate(text, allowed, args.series, groups=ids, entries=entries)
        if result['ok'] and rendered is not None:
            with Path(args.assemble).open('x', encoding='utf-8') as output:
                output.write(text)
    except (OSError, ValueError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        errors, warnings = result['errors'], result['warnings']
        print(('FAIL' if errors else 'PASS') + f' | errors={len(errors)} warnings={len(warnings)}')
        for error in errors:
            print('  [E]', error)
        for warning in warnings:
            print('  [W]', warning)
        if result['artists_used']:
            print('  artists:', ', '.join(a['name'] + ('@' + a['weight'] if a['weight'] else '')
                                           for a in result['artists_used']))
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
