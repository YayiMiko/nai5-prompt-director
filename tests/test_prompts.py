import io
import json
import shutil
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from xml.sax.saxutils import escape

from tools.artist_set import (
    entry_nai5,
    extract_any,
    main as artist_main,
    normalize,
    parse_prompt_artists,
    parse_text_line,
)
from tools.check_tags import main as check_main, validate

ROOT = Path(__file__).resolve().parents[1]

W_NS = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
R_NS = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
A_NS = 'http://schemas.openxmlformats.org/drawingml/2006/main'
WP_NS = 'http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing'
PIC_NS = 'http://schemas.openxmlformats.org/drawingml/2006/picture'
PKG_RELS = 'http://schemas.openxmlformats.org/package/2006/relationships'


def run_cli(main, argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


def cli_json(text):
    start = text.find('{')
    if start < 0:
        raise AssertionError(f'CLI printed no JSON: {text!r}')
    return json.loads(text[start:])


def image_bytes(tag):
    return b'\x89PNG\r\n\x1a\n' + ('NAI5-' + tag).encode('ascii')


def paragraph(text):
    return f'<w:p><w:r><w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>'


def table(rows):
    cells = ''.join(
        '<w:tr>' + ''.join(
            f'<w:tc>{paragraph(str(cell))}</w:tc>' for cell in row
        ) + '</w:tr>'
        for row in rows
    )
    return f'<w:tbl>{cells}</w:tbl>'


def drawing_paragraph(rid):
    return (
        '<w:p><w:r><w:drawing><wp:inline>'
        '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
        f'<pic:pic><pic:blipFill><a:blip r:embed="{rid}"/></pic:blipFill></pic:pic>'
        '</a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>'
    )


def write_docx(path, body, media):
    """Write a minimal stdlib DOCX: top-level paragraphs, tables and blip images."""
    rels, media_parts, rids, parts = [], [], {}, []
    for item in body:
        if isinstance(item, str):
            parts.append(paragraph(item))
            continue
        if item[0] == 'table':
            parts.append(table(item[1]))
            continue
        if item[0] != 'image':
            raise ValueError(item)
        key = item[1]
        if key not in rids:
            filename, payload = media[key]
            rid = f'rId{len(rids) + 1}'
            rids[key] = rid
            rels.append(
                f'<Relationship Id="{rid}" '
                'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" '
                f'Target="media/{filename}"/>'
            )
            media_parts.append((f'word/media/{filename}', payload))
        parts.append(drawing_paragraph(rids[key]))
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{W_NS}" xmlns:r="{R_NS}" xmlns:a="{A_NS}" '
        f'xmlns:wp="{WP_NS}" xmlns:pic="{PIC_NS}">'
        '<w:body>' + ''.join(parts) + '</w:body></w:document>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Default Extension="png" ContentType="image/png"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '</Types>'
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{PKG_RELS}">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/></Relationships>'
    )
    document_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{PKG_RELS}">' + ''.join(rels) + '</Relationships>'
    )
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', content_types)
        z.writestr('_rels/.rels', root_rels)
        z.writestr('word/document.xml', document)
        z.writestr('word/_rels/document.xml.rels', document_rels)
        for name, payload in media_parts:
            z.writestr(name, payload)


FIXTURE_MEDIA = {
    'p1': ('image1.png', image_bytes('p1')),
    'p2': ('image2.png', image_bytes('p2')),
    'p3': ('image3.png', image_bytes('p3')),
    'p4': ('image4.png', image_bytes('p4')),
    'p5': ('image5.png', image_bytes('p5')),
    'p6': ('image6.png', image_bytes('p6')),
}

FIXTURE_BODY = [
    '画风组离线合成样例（非真实画师数据）',
    ('table', [['画风组', '条数'], ['厚涂组', '2'], ['清透组', '2']]),
    '厚涂组（2 条）',
    '0001 · 晨光',
    ('image', 'p1'),
    ('image', 'p2'),
    '@a, [@b7::0.8], @c, 1girl, solo, standing, notanartist, plainword',
    '画师串 3 位 ｜ 例图 2 张',
    '0002 · 夜色',
    ('image', 'p3'),
    '1girl, solo, sitting, notanartist, another plain',
    '画师串 0 位 ｜ 例图 1 张',
    '清透组（2 条）',
    '0003 · 微风',
    ('image', 'p4'),
    ('image', 'p5'),
    '[@a::0.5], @d, 1girl, solo, floating',
    '画师串 2 位 ｜ 例图 2 张',
    '0004 · 计数异常',
    ('image', 'p6'),
    '@e, @f, @g, 1girl, solo, close-up',
    '画师串 2 位 ｜ 例图 3 张',
]


def artist_rows(entry):
    return [(a['name'], a['weight'], a['weight_explicit'], a['order']) for a in entry['artists']]


def group_card(artists='', tags='standing'):
    return prompt((artists + ', ' + tags) if artists else tags)


def prompt(tags='full body, sitting', char='girl, coat', count='1girl'):
    return f'Base Prompt:\n```text\n{count}, solo, {tags}\n```\n\nCharacter 1:\n```text\n{char}\n```\n'


class Prompts(unittest.TestCase):
    def test_quiet_and_counts(self):
        for gender in ('girl', 'boy', 'other'):
            r = validate(prompt(char=gender, count='1' + gender), [])
            self.assertTrue(r['ok'] and r['full_body'])
            self.assertEqual([], r['warnings'])

    def test_invalid(self):
        for text in ['', prompt(char='boy'), prompt('1boy'), prompt('2girls'),
                     prompt('best quality'), prompt('@unknown'), prompt('artist:absent'),
                     prompt(char='girl, solo'), prompt('0.8::artist:sample7::'),
                     prompt('0.8::artist:sample7'), prompt('0.8::artist:absent7, ::'),
                     prompt()[:-4], prompt() + 'Character 2:\n```\nboy\n```',
                     prompt() + 'Character 1:\n```\ngirl\n```']:
            with self.subTest(text=text):
                self.assertFalse(validate(text, ['sample7'])['ok'])

    def test_artist_round_trip(self):
        mixed = 'artist:alpha (studio9), 0.8::artist:beta7, ::, [@gamma::1.2], @delta'
        self.assertEqual([('alpha (studio9)', None), ('beta7', 0.8), ('gamma', 1.2), ('delta', None)],
                         [row[:2] for row in parse_text_line(mixed)])
        token = '0.85::artist:sample7, ::'
        self.assertEqual(('sample7', 0.85), parse_text_line(token)[0][:2])
        r = validate(prompt(token + ', artist:plain9, 1.2::artist:alpha::'), ['sample7', 'plain9', 'alpha'])
        self.assertTrue(r['ok'], r)
        self.assertEqual(['0.85', None, '1.2'], [a['weight'] for a in r['artists_used']])

    def test_warnings_are_not_errors(self):
        r = validate(prompt('full body, upper body, coat'), [])
        self.assertTrue(r['ok'])
        self.assertEqual(2, len(r['warnings']))

    def test_series_opt_in(self):
        text = prompt('standing, backlight, from below') * 3
        self.assertFalse(validate(text, [])['warnings'])
        self.assertEqual(1, len(validate(text, [], True)['warnings']))
        self.assertEqual(1, len(validate(text + prompt(), [], True)['warnings']))
        distinct = ''.join(prompt(tags) for tags in (
            'standing, backlight, from below',
            'sitting, eye level, soft lighting',
            'running, wind, close-up',
        ))
        self.assertEqual([], validate(distinct, [], True)['warnings'])

    def test_fixtures(self):
        example = (ROOT / 'examples/sample-output.md').read_text(encoding='utf-8')
        for ext in ('csv', 'docx', 'xlsx', 'json', 'txt', 'md'):
            path = ROOT / 'examples' / ('' if ext == 'md' else 'fixtures') / f'sample-artists.{ext}'
            with self.subTest(ext=ext):
                artists = normalize(extract_any(path), str(path))['artists']
                self.assertEqual({'txt': 8, 'md': 18}.get(ext, 12), len(artists))
                if ext != 'txt':
                    r = validate(example, [a['name'] for a in artists])
                    self.assertTrue(r['ok'], r)
                    self.assertEqual([], r['warnings'])


class Series(unittest.TestCase):
    def test_duplicate_identical_and_artist_only_change(self):
        text = prompt('standing, backlight, smiling')
        self.assertEqual([], validate(text * 3, [])['warnings'])
        self.assertEqual(1, len(validate(text * 3, [], True)['warnings']))
        self.assertEqual(1, len(validate(text * 2, [], True)['warnings']))
        mixed = ''.join(
            prompt('standing, backlight, smiling, artist:' + name)
            for name in ('alpha', 'beta', 'gamma')
        )
        allowed = ['alpha', 'beta', 'gamma']
        self.assertEqual([], validate(mixed, allowed)['warnings'])
        self.assertEqual(1, len(validate(mixed, allowed, True)['warnings']))

    def test_duplicate_ignores_counts_solo_and_anime_illustration(self):
        one = prompt('standing, backlight, smiling, artist:alpha')
        two = prompt('standing, backlight, smiling, anime illustration, artist:beta')
        self.assertEqual([], validate(one + two, ['alpha', 'beta'])['warnings'])
        self.assertEqual(1, len(validate(one + two, ['alpha', 'beta'], True)['warnings']))
        girl = prompt('standing, backlight, smiling, artist:alpha', count='1girl')
        boy = prompt('standing, backlight, smiling, artist:beta', char='boy, coat', count='1boy')
        self.assertEqual([], validate(girl + boy, ['alpha', 'beta'])['warnings'])
        self.assertEqual(1, len(validate(girl + boy, ['alpha', 'beta'], True)['warnings']))

    def test_near_identical_thresholds(self):
        common = 'smiling, long hair, red ribbon, white shirt, blue skirt, soft lighting'
        other = prompt('serious, short hair, black jacket, jeans')
        near = prompt(common) + prompt(common + ', hat') + other
        self.assertEqual([], validate(near, [])['warnings'])
        self.assertEqual(1, len(validate(near, [], True)['warnings']))
        # 5 shared, union 9 -> Jaccard 0.56 < 0.8.
        low = prompt(common + ', hat') + prompt(
            'smiling, long hair, red ribbon, white shirt, blue skirt, serious, short hair'
        ) + other
        self.assertEqual([], validate(low, [], True)['warnings'])
        # 4 shared, union 5 -> Jaccard 0.8 but shared < 5.
        four = prompt('smiling, long hair, red ribbon, white shirt')
        five = prompt('smiling, long hair, red ribbon, white shirt, blue skirt')
        self.assertEqual([], validate(four + five + other, [], True)['warnings'])
        # 8 shared, union 10 -> Jaccard 0.8 and shared >= 5.
        eight = ('smiling, long hair, red ribbon, white shirt, blue skirt, soft lighting, '
                 'hair ornament, earrings')
        edge = prompt(eight + ', hat') + prompt(eight + ', gloves') + other
        self.assertEqual([], validate(edge, [])['warnings'])
        self.assertEqual(1, len(validate(edge, [], True)['warnings']))


class ArtistIndex(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='nai5-index-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.docx = self.tmp / 'styles.docx'
        self.index = self.tmp / 'styles.index.json'
        write_docx(self.docx, FIXTURE_BODY, FIXTURE_MEDIA)

    def build(self, doc=None, index=None):
        doc = doc or self.docx
        index = index or self.index
        code, out, err = run_cli(artist_main, [str(doc), '--index', str(index), '--json'])
        self.assertEqual(0, code, err)
        if index.exists():
            return json.loads(index.read_text(encoding='utf-8'))
        return cli_json(out)

    def test_index_entries_from_synthetic_docx(self):
        data = self.build()
        entries = data['entries']
        self.assertEqual(['0001', '0002', '0003', '0004'], [e['id'] for e in entries])
        self.assertEqual(['晨光', '夜色', '微风', '计数异常'], [e['title'] for e in entries])
        self.assertEqual(['厚涂组', '厚涂组', '清透组', '清透组'], [e['section'] for e in entries])
        entry_fields = {'id', 'title', 'section', 'prompt', 'note', 'images', 'artists', 'others', 'issues'}
        artist_fields = {'name', 'weight', 'weight_explicit', 'raw', 'order'}
        for entry in entries:
            self.assertTrue(entry_fields <= set(entry))
            for artist in entry['artists']:
                self.assertTrue(artist_fields <= set(artist))
        first = entries[0]
        self.assertEqual(
            '@a, [@b7::0.8], @c, 1girl, solo, standing, notanartist, plainword',
            first['prompt'],
        )
        self.assertEqual('画师串 3 位 ｜ 例图 2 张', first['note'])
        self.assertEqual(
            [('a', 1.0, False, 1), ('b7', 0.8, True, 2), ('c', 1.0, False, 3)],
            artist_rows(first),
        )
        self.assertEqual([], first['issues'])
        self.assertTrue(any('notanartist' in str(x) for x in first['others']))
        with zipfile.ZipFile(self.docx) as z:
            self.assertTrue(set(first['images']) <= set(z.namelist()), first['images'])
            self.assertEqual(
                [FIXTURE_MEDIA['p1'][1], FIXTURE_MEDIA['p2'][1]],
                [z.read(path) for path in first['images']],
            )
        zero = entries[1]
        self.assertEqual([], zero['artists'])
        self.assertEqual('画师串 0 位 ｜ 例图 1 张', zero['note'])
        self.assertEqual([], zero['issues'])
        cross = entries[2]
        self.assertEqual(
            [('a', 0.5, True, 1), ('d', 1.0, False, 2)],
            artist_rows(cross),
        )
        self.assertEqual([], cross['issues'])
        self.assertTrue(entries[3]['issues'])
        top = data['artists']
        self.assertTrue(all(isinstance(a, dict) and a.get('name') for a in top))
        names = [a['name'] for a in top]
        self.assertEqual({'a', 'b7', 'c', 'd', 'e', 'f', 'g'}, set(names))
        self.assertEqual(len(names), len({n.casefold() for n in names}))
        self.assertNotIn('厚涂组', names)

    def test_weight_tokens_nai5_and_top_level_quotes(self):
        doc = self.tmp / 'tokens.docx'
        index = self.tmp / 'tokens.index.json'
        write_docx(doc, [
            '单组（1 条）',
            '0001 · 混合 token',
            ('image', 'p1'),
            "[@artistname (id7)::0.01], [@name7::0.3], @'quoted', 1girl, solo, standing",
            '画师串 3 位 ｜ 例图 1 张',
        ], FIXTURE_MEDIA)
        data = self.build(doc, index)
        entry = data['entries'][0]
        self.assertEqual([
            ('artistname (id7)', 0.01, True, 1),
            ('name7', 0.3, True, 2),
            ("'quoted'", 1.0, False, 3),
        ], artist_rows(entry))
        self.assertEqual([], entry['issues'])
        top_names = [a['name'] for a in data['artists']]
        self.assertEqual({'artistname (id7)', 'name7', "'quoted'"}, set(top_names))
        code, out, err = run_cli(artist_main, [str(doc), '--index', str(index), '--ids', '0001'])
        self.assertEqual(0, code, err)
        candidate = cli_json(out)['candidates'][0]
        self.assertEqual(
            "0.01::artist:artistname (id7)::, 0.3::artist:name7, ::, artist:'quoted'",
            candidate['nai5'],
        )

    def test_section_count_anomaly_is_flagged(self):
        doc = self.tmp / 'bad-count.docx'
        write_docx(doc, [
            '测试组（3 条）',
            '0001 · 唯一',
            ('image', 'p1'),
            '@a, 1girl, solo, standing',
            '画师串 1 位 ｜ 例图 1 张',
            '0002 · 第二',
            ('image', 'p2'),
            '@b, 1girl, solo, sitting',
            '画师串 1 位 ｜ 例图 1 张',
        ], FIXTURE_MEDIA)
        data = self.build(doc, self.tmp / 'bad-count.index.json')
        self.assertEqual(['0001', '0002'], [e['id'] for e in data['entries']])
        self.assertTrue(data.get('issues') or any(e['issues'] for e in data['entries']))

    def test_modified_source_refreshes_index(self):
        data = self.build()
        self.assertEqual('晨光', data['entries'][0]['title'])
        write_docx(self.docx, [
            '更新后的说明段',
            '新组（1 条）',
            '0009 · 新标题',
            ('image', 'p6'),
            '@h, [@i::0.6], 1girl, solo, standing on a beach with a much longer prompt',
            '画师串 2 位 ｜ 例图 1 张',
        ], FIXTURE_MEDIA)
        data = self.build()
        self.assertEqual(['0009'], [e['id'] for e in data['entries']])
        entry = data['entries'][0]
        self.assertEqual('新标题', entry['title'])
        self.assertEqual([('h', 1.0, False, 1), ('i', 0.6, True, 2)], artist_rows(entry))
        self.assertEqual({'h', 'i'}, {a['name'] for a in data['artists']})

    def test_ids_filter_output_and_images_only(self):
        self.build()
        outdir = self.tmp / 'images'
        code, out, err = run_cli(artist_main, [
            str(self.docx), '--index', str(self.index), '--ids', '0001',
            '--images', str(outdir),
        ])
        self.assertEqual(0, code, err)
        selected = cli_json(out)
        self.assertEqual(['0001'], [e['id'] for e in selected['candidates']])
        unchanged = json.loads(self.index.read_text(encoding='utf-8'))
        self.assertEqual(['0001', '0002', '0003', '0004'],
                         [e['id'] for e in unchanged['entries']])
        files = [p for p in outdir.rglob('*') if p.is_file()]
        self.assertEqual({FIXTURE_MEDIA['p1'][1], FIXTURE_MEDIA['p2'][1]},
                         {p.read_bytes() for p in files})

    def test_images_requires_selection(self):
        self.build()
        outdir = self.tmp / 'no-selector-images'
        code, out, err = run_cli(artist_main, [
            str(self.docx), '--index', str(self.index), '--images', str(outdir),
        ])
        self.assertEqual(2, code)
        self.assertIn('--images', err)
        files = [p for p in outdir.rglob('*') if p.is_file()] if outdir.exists() else []
        self.assertEqual([], files)

    def test_out_refuses_source_path(self):
        before = self.docx.read_bytes()
        code, out, err = run_cli(artist_main, [str(self.docx), '--out', str(self.docx)])
        self.assertEqual(2, code)
        self.assertIn('--out', err)
        self.assertEqual(before, self.docx.read_bytes())


class CheckGroups(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='nai5-groups-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.docx = self.tmp / 'styles.docx'
        self.index = self.tmp / 'styles.index.json'
        self.prompts = self.tmp / 'prompts.md'
        write_docx(self.docx, FIXTURE_BODY, FIXTURE_MEDIA)
        code, out, err = run_cli(artist_main, [str(self.docx), '--index', str(self.index), '--json'])
        self.assertEqual(0, code, err)
        self.assertTrue(self.index.exists(), 'artist_set --index must write the index JSON')

    def run_groups(self, text, groups):
        self.prompts.write_text(text, encoding='utf-8')
        code, out, err = run_cli(check_main, [
            '--file', str(self.prompts), '--set', str(self.index),
            '--groups', groups, '--json',
        ])
        return code, out, err

    def assemble(self, draft, target):
        self.prompts.write_text(draft, encoding='utf-8-sig')
        return run_cli(check_main, ['--file', str(self.prompts), '--set', str(self.index),
                                    '--assemble', str(target), '--series'])

    def test_assemble_order_and_numeric_suffix(self):
        target = self.tmp / 'final.md'
        draft = 'Artist Group: 0003\n' + prompt() + 'Artist Group: 0001\n' + prompt('standing', 'boy, coat', '1boy')
        code, out, err = self.assemble(draft, target)
        self.assertEqual(0, code, out + err)
        self.assertEqual(prompt().replace('1girl', '0.5::artist:a::, artist:d, 1girl') +
                         prompt('standing', 'boy, coat', 'artist:a, 0.8::artist:b7, ::, artist:c, 1boy'),
                         target.read_text(encoding='utf-8'))
        for path in (target, self.index, self.prompts):
            self.assertEqual(2, self.assemble(draft, path)[0])

    def test_assemble_rejects_incomplete_drafts(self):
        target = self.tmp / 'final.md'
        for gid in ('0002', '0004', '0009', '1'):
            self.assertEqual(2, self.assemble(f'Artist Group: {gid}\n' + prompt(), target)[0])
        for text in (prompt('artist:a'), prompt('best quality'), prompt() + prompt()):
            self.assertNotEqual(0, self.assemble('Artist Group: 0001\n' + text, target)[0])
        self.assertFalse(target.exists())

    def test_private_notes(self):
        args = [str(self.index), '--notes', str(self.tmp / 'notes.json')]
        record = args + ['--record', '0001']
        self.assertEqual(2, run_cli(artist_main, record + ['--fit', 'portrait'])[0])
        self.assertEqual(0, run_cli(artist_main, record + ['--evidence', '01', '--traits', '轮廓'])[0])
        self.assertEqual(0, run_cli(artist_main, record + ['--feedback', 'test'])[0])
        code, out, err = run_cli(artist_main, args + ['--find', '轮廓'])
        self.assertEqual(0, code, err)
        self.assertEqual('test', json.loads(out)[0]['feedback'])
        data = json.loads(self.index.read_text(encoding='utf-8'))
        data['source'] = 'other.docx'
        self.index.write_text(json.dumps(data), encoding='utf-8')
        self.assertEqual(2, run_cli(artist_main, args + ['--find', '01'])[0])

    def test_groups_pass_in_card_order(self):
        text = (
            group_card('artist:a, 0.8::artist:b7, ::, artist:c') +
            group_card('', 'full body, sitting')
        )
        code, out, err = self.run_groups(text, '0001,0002')
        self.assertEqual(0, code, err)
        result = cli_json(out)
        self.assertTrue(result['ok'], result)

    def test_groups_order_weight_missing_and_extra_are_errors(self):
        cases = {
            'order': 'artist:c, artist:a, 0.8::artist:b7, ::',
            'weight': 'artist:a, 0.9::artist:b7, ::, artist:c',
            'missing': 'artist:a, 0.8::artist:b7, ::',
            'extra': 'artist:a, 0.8::artist:b7, ::, artist:c, artist:d',
        }
        for name, artists in cases.items():
            with self.subTest(case=name):
                code, out, err = self.run_groups(group_card(artists), '0001')
                self.assertEqual(1, code, err)
                result = cli_json(out)
                self.assertTrue(result['errors'], result)

    def test_groups_weight_explicitness(self):
        for artists in (
            '1.0::artist:a::, 0.8::artist:b7, ::, artist:c',
            'artist:a, artist:b7, artist:c',
        ):
            with self.subTest(artists=artists):
                code, out, err = self.run_groups(group_card(artists), '0001')
                self.assertEqual(1, code, err)
                result = cli_json(out)
                self.assertTrue(result['errors'], result)

    def test_groups_unknown_artist_uses_set(self):
        code, out, err = self.run_groups(
            group_card('artist:a, 0.8::artist:b7, ::, artist:ghost'), '0001'
        )
        self.assertEqual(1, code, err)
        result = cli_json(out)
        self.assertIn('ghost', '\n'.join(result['errors']))

    def test_groups_unknown_id_is_input_error(self):
        code, out, err = self.run_groups(group_card('artist:a'), '0009')
        self.assertEqual(2, code)
        self.assertIn('0009', err)
        self.assertIn('unknown group id', err)

    def test_groups_count_anomaly_entry_cannot_verify(self):
        code, out, err = self.run_groups(group_card('artist:e, artist:f, artist:g'), '0004')
        self.assertEqual(2, code)
        self.assertIn('cannot verify group', out + err)
        self.assertIn('0004', err)

    def test_groups_count_mismatch_is_error(self):
        code, out, err = self.run_groups(
            group_card('artist:a, 0.8::artist:b7, ::, artist:c'), '0001,0002'
        )
        self.assertEqual(1, code, err)
        result = cli_json(out)
        self.assertTrue(result['errors'], result)

    def test_groups_invalid_expected_artist_cannot_verify(self):
        custom = self.tmp / 'invalid.index.json'
        custom.write_text(json.dumps({
            'artists': [{'name': 'a'}, {'name': 'b'}],
            'entries': [
                {'id': '0001', 'artists': [
                    {'name': 'a', 'weight': 1.0, 'weight_explicit': False, 'valid': False},
                ]},
                {'id': '0002', 'artists': [
                    {'name': 'b', 'weight': 1.0, 'weight_explicit': False},
                ]},
            ],
        }, ensure_ascii=False), encoding='utf-8')
        self.prompts.write_text(group_card('artist:a') + group_card('artist:b'), encoding='utf-8')
        code, out, err = run_cli(check_main, [
            '--file', str(self.prompts), '--set', str(custom),
            '--groups', '0001,0002', '--json',
        ])
        self.assertEqual(1, code, err)
        result = cli_json(out)
        self.assertEqual(1, len(result['errors']), result)
        self.assertIn('cannot verify group', result['errors'][0])
        self.assertIn("'a'", result['errors'][0])

    def test_groups_invalid_token_from_engine_cannot_verify(self):
        doc = self.tmp / 'invalid-token.docx'
        index = self.tmp / 'invalid-token.index.json'
        write_docx(doc, [
            '异常组（1 条）',
            '0001 · 空名 token',
            ('image', 'p1'),
            '[@], @a, 1girl, solo, standing',
            '画师串 2 位 ｜ 例图 1 张',
            '正常组（1 条）',
            '0002 · 正常',
            ('image', 'p2'),
            '@b, 1girl, solo, sitting',
            '画师串 1 位 ｜ 例图 1 张',
        ], FIXTURE_MEDIA)
        code, out, err = run_cli(artist_main, [str(doc), '--index', str(index), '--json'])
        self.assertEqual(0, code, err)
        data = json.loads(index.read_text(encoding='utf-8'))
        self.assertEqual({'a', 'b'}, {a['name'] for a in data['artists']})
        invalid = data['entries'][0]
        self.assertTrue(invalid['issues'])
        self.assertTrue(any(a['name'] == '' and a.get('valid') is False for a in invalid['artists']))
        self.prompts.write_text(group_card('artist:ghost') + group_card('artist:b'), encoding='utf-8')
        code, out, err = run_cli(check_main, [
            '--file', str(self.prompts), '--set', str(index),
            '--groups', '0001,0002', '--json',
        ])
        self.assertEqual(1, code, err)
        result = cli_json(out)
        self.assertEqual(1, len(result['errors']), result)
        self.assertIn('cannot verify group', result['errors'][0])
        self.assertIn('<empty>', result['errors'][0])
        self.assertNotIn('not in supplied set', result['errors'][0])


class ArtistTokens(unittest.TestCase):
    def test_tiny_weight_round_trip(self):
        prompt = '[@tiny::0.00001], 1girl, solo'
        artists, others, issues, residual = parse_prompt_artists(prompt)
        self.assertEqual([('tiny', 0.00001, True, 1)], artist_rows({'artists': artists}))
        self.assertEqual([], issues)
        entry = {'artists': artists, 'issues': issues, 'others': others, 'prompt': prompt}
        self.assertEqual('0.00001::artist:tiny::', entry_nai5(entry))

    def test_comma_or_double_quote_names_are_invalid(self):
        for token in ('[@last, first::0.8]', '[@bad"name::0.8]'):
            with self.subTest(token=token):
                prompt = token + ', 1girl, solo'
                artists, others, issues, residual = parse_prompt_artists(prompt)
                self.assertEqual(1, len(artists))
                self.assertFalse(artists[0]['valid'])
                self.assertTrue(issues)
                entry = {'artists': artists, 'issues': issues, 'others': others, 'prompt': prompt}
                self.assertEqual('', entry_nai5(entry))
