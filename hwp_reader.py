"""한글 파일(.hwpx, .hwp)의 글을 줄 단위로 읽는 함수 모음. make_dharma.py 가 사용합니다.

- 빈 줄도 빈 글('')로 돌려줍니다. (법회와 법회 사이를 나누는 데 씁니다.)
- 표 안의 글은 칸마다 한 줄로 읽습니다.
- 머리말 · 꼬리말 · 각주는 읽지 않습니다.
"""
import re
import struct
import xml.etree.ElementTree as ET
import zipfile
import zlib

HWPX_SKIP = {'header', 'footer', 'footNote', 'endNote', 'hiddenComment'}
HWP_SKIP = {b'daeh', b'toof', b'  nf', b'  ne', b'tmct'}   # 위와 같은 것 (글자가 거꾸로 저장됨)


def _name(node):
    return node.tag.rsplit('}', 1)[-1]


def _hwpx_text(t):
    out = [t.text or '']
    for c in t:
        n = _name(c)
        if n == 'lineBreak':
            out.append('\n')
        elif n in ('tab', 'nbSpace', 'fwSpace'):
            out.append(' ')
        elif n == 'hyphen':
            out.append('-')
        out.append(c.tail or '')
    return ''.join(out)


def _hwpx_walk(node, lines):
    for child in node:
        n = _name(child)
        if n in HWPX_SKIP:
            continue
        if n != 'p':
            _hwpx_walk(child, lines)
            continue
        text, inner = [], []
        for run in child:
            if _name(run) != 'run':
                continue
            for c in run:
                if _name(c) == 't':
                    text.append(_hwpx_text(c))
                else:
                    _hwpx_walk(c, inner)
        lines.extend(''.join(text).split('\n'))
        lines.extend(inner)


def read_hwpx(path):
    lines = []
    with zipfile.ZipFile(path) as z:
        names = [n for n in z.namelist() if re.search(r'section\d+\.xml$', n)]
        for n in sorted(names, key=lambda n: int(re.search(r'(\d+)\.xml$', n).group(1))):
            _hwpx_walk(ET.fromstring(z.read(n)), lines)
    return [x.strip() for x in lines]


def _hwp_text(rec):
    """문단 글 기록 하나를 글자로 바꿉니다."""
    out, j = bytearray(), 0
    while j + 2 <= len(rec):
        c = struct.unpack_from('<H', rec, j)[0]
        if c >= 32:
            out += rec[j:j + 2]
            j += 2
            continue
        if c in (10, 13):
            out += '\n'.encode('utf-16-le')
        elif c == 24:
            out += '-'.encode('utf-16-le')
        elif c in (9, 30, 31):
            out += ' '.encode('utf-16-le')
        # 0 · 10 · 13 · 24~31 은 한 글자, 나머지 조절 글자는 여덟 글자 자리를 차지합니다.
        j += 2 if c in (0, 10, 13) or c >= 24 else 16
    text = out.decode('utf-16-le', 'replace')
    return text[:-1] if text.endswith('\n') else text      # 끝의 문단 나눔 표시


def hwp_section_lines(data):
    """압축을 푼 본문 구역 하나를 줄 목록으로 바꿉니다."""
    paras, i, skip = [], 0, None
    while i + 4 <= len(data):
        h = struct.unpack_from('<I', data, i)[0]
        i += 4
        tag, level, size = h & 0x3FF, (h >> 10) & 0x3FF, (h >> 20) & 0xFFF
        if size == 0xFFF:
            size = struct.unpack_from('<I', data, i)[0]
            i += 4
        rec = data[i:i + size]
        i += size
        if skip is not None:
            if level > skip:
                continue
            skip = None
        if tag == 71 and rec[:4] in HWP_SKIP:
            skip = level
        elif tag == 66:                 # 문단 시작 (글이 없으면 빈 줄로 남음)
            paras.append('')
        elif tag == 67 and paras:       # 문단의 글
            paras[-1] = _hwp_text(rec)
    return [x.strip() for p in paras for x in p.split('\n')]


def read_hwp(path):
    import olefile
    lines = []
    with olefile.OleFileIO(path) as ole:
        flags = ole.openstream('FileHeader').read()[36]
        if flags & 2:
            raise ValueError('암호가 걸린 한글 파일입니다')
        if flags & 4:
            raise ValueError('배포용 한글 파일입니다')
        sections = [s for s in ole.listdir() if s[0] == 'BodyText']
        for s in sorted(sections, key=lambda s: int(re.sub(r'\D', '', s[-1]) or 0)):
            data = ole.openstream(s).read()
            if flags & 1:
                data = zlib.decompress(data, -15)
            lines.extend(hwp_section_lines(data))
    return lines
