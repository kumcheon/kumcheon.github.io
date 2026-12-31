"""dharma/ 폴더의 한글 파일(.hwpx, .hwp, .txt)을 읽어 법회 달력(dharma.json)에 반영합니다.

한글 파일 쓰는 법 (자세한 것은 dharma/README.md)
- 법회 하나는 '날짜 + 제목' 줄로 시작하고, 그 아래 줄들이 내용입니다. 법회 사이는 한 줄 띄웁니다.
    3월 1일 동지기도
    이 내용은 테스트 입니다.

    3월 10일 ~ 3월 16일 [참회기도]
    기도 시간 : 오전 10시
- 2027년 3월 1일, 2027.03.01, 2027-03-01 처럼 연도를 적어도 됩니다.
- 연도가 없으면 파일을 올린 날을 기준으로 정합니다. (90일 전까지는 지난 날, 그 밖에는 다가오는 날)
- 제목을 [대괄호] 로 감싸면 중요 법회로 표시됩니다. 제목 앞에 [중요] 를 적어도 같습니다.

반영 규칙
- 파일에서 온 법회에는 'file' 에 파일 이름을 적어 둡니다. 돌 때마다 폴더의 파일 그대로 다시 만들므로,
  파일을 고치면 달력도 바뀌고 파일을 지우면 그 법회도 달력에서 빠집니다.
- 'file' 이 없는 법회(직접 적은 것)는 그대로 둡니다. 날짜와 제목이 같은 법회가 파일에 있으면 파일 내용으로 바뀝니다.
- 읽지 못한 파일이 있으면 그 파일의 법회는 예전 그대로 두고, 까닭을 적은 뒤 실패(1)로 끝냅니다.
"""
import datetime
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, 'dharma')
OUT = os.path.join(ROOT, 'dharma.json')

sys.path.insert(0, ROOT)
from hwp_reader import read_hwpx, read_hwp  # noqa: E402

FULL = re.compile(r'(\d{4})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})(?!\d)(?:\s*일|\.)?')
SHORT = re.compile(r'(\d{1,2})\s*월\s*(\d{1,2})\s*일')
DAY = re.compile(r'(\d{1,2})\s*일')
WEEKDAY = re.compile(r'\s*\([월화수목금토일](?:요일)?\)')
IMPORTANT = re.compile(r'\s*[\[(]중요[\])]\s*')
BRACKET = re.compile(r'[\[［【]\s*([^\[\]［］【】]+?)\s*[\]］】]$')   # 제목 전체가 대괄호 안에 있을 때만
TO = re.compile(r'\s*(?:[~～〜∼]|부터|에서|[-–—](?=\s*\d))\s*')
MARKS = '●○◎■□◆◇▶▷☆★ '
SEPARATORS = ' \t:：,·-–—'


def read_txt(path):
    with open(path, encoding='utf-8-sig') as f:
        return f.read().splitlines()


READERS = {'.hwpx': read_hwpx, '.hwp': read_hwp, '.txt': read_txt}


def take_date(s):
    """글 맨 앞의 날짜를 떼어 (연도 또는 None, 월, 일, 나머지 글, 요일이 있었나) 로 돌려줍니다."""
    m = FULL.match(s)
    if m:
        y, mo, d = (int(x) for x in m.groups())
    else:
        m = SHORT.match(s)
        if not m:
            return None
        y, mo, d = None, int(m.group(1)), int(m.group(2))
    rest = s[m.end():]
    w = WEEKDAY.match(rest)
    return y, mo, d, rest[w.end():] if w else rest, bool(w)


def make_date(y, m, d, ref):
    """연도가 없으면 올린 날(ref)의 90일 전부터 처음 만나는 그 날짜로 정합니다."""
    try:
        datetime.date(y or 2024, m, d)        # 2024년은 2월 29일이 있는 해
    except ValueError:
        raise ValueError('달력에 없는 날짜입니다') from None
    if y:
        return datetime.date(y, m, d)
    if m == 2 and d == 29:
        years = [n for n in range(ref.year - 1, ref.year + 5) if n % 4 == 0]
    else:
        years = [ref.year - 1, ref.year, ref.year + 1]
    days = [datetime.date(n, m, d) for n in years]
    return next(x for x in days if x >= ref - datetime.timedelta(days=90))


def read_heading(line, ref):
    """'날짜 제목' 줄이면 (시작, 끝, 제목, 중요) 를, 아니면 None 을 돌려줍니다. 없는 날짜면 ValueError."""
    line = line.lstrip(MARKS)
    front = IMPORTANT.match(line)             # [중요] 는 날짜 앞에 적어도 됩니다.
    got = take_date(line[front.end():] if front else line)
    if not got:
        return None
    y, m, d, rest, closed = got
    end = None
    to = TO.match(rest)
    if to:
        tail = rest[to.end():]
        got = take_date(tail)
        if got:
            end, rest, closed = got[:3], got[3], got[4]
        else:
            n = DAY.match(tail)
            if n:
                end, rest = (y, m, int(n.group(1))), tail[n.end():]
                w = WEEKDAY.match(rest)
                rest, closed = (rest[w.end():], True) if w else (rest, False)
        if end and rest.startswith('까지'):
            rest, closed = rest[2:], True
    # '3월 1일은 …' 처럼 글자가 바로 이어지면 날짜 줄이 아니라 보통 글입니다.
    if rest and not closed and rest[0] not in SEPARATORS + '[(':
        return None
    start = make_date(y, m, d, ref)
    if end:
        last = make_date(end[0] or start.year, end[1], end[2], ref)
        if last < start and not end[0]:
            last = datetime.date(last.year + 1, last.month, last.day)
        if last < start:
            raise ValueError('끝나는 날이 시작하는 날보다 빠릅니다')
    else:
        last = start
    title = rest.strip(SEPARATORS)
    mark = IMPORTANT.match(title)
    if mark:
        title = title[mark.end():].strip(SEPARATORS)
    return start, last, title, bool(front or mark)


def parse(lines, ref):
    """줄 목록을 (법회 목록, 문제 목록) 으로 바꿉니다."""
    events, problems = [], []
    cur, gap = None, True
    for raw in lines:
        line = re.sub(r'[\u00a0\u3000\t]', ' ', raw).strip()
        if not line:
            gap = True
            continue
        try:
            head = read_heading(line, ref)
        except ValueError as e:
            problems.append('날짜를 확인해 주세요: "%s" (%s)' % (line, e))
            if gap:                           # 이 법회는 건너뜁니다. 앞 법회의 내용에 섞이지 않게 합니다.
                cur, gap = None, False
                continue
            head = None
        # 빈 줄 없이 이어진 줄이 그 법회 기간 안의 날짜로 시작하면 내용입니다. (예: 3월 1일 오전 10시 입재)
        if head and cur and not gap and cur['title'] and cur['date'] <= head[0].isoformat() <= cur['_last']:
            head = None
        gap = False
        if head:
            start, last, title, important = head
            cur = {'date': start.isoformat(), '_last': last.isoformat(), 'title': title, 'body': []}
            if important:
                cur['important'] = True
            events.append(cur)
        elif cur is None:
            continue                      # 첫 날짜 줄 앞의 글은 읽지 않습니다.
        elif not cur['title']:
            cur['title'] = line           # 날짜만 있는 줄이면 다음 줄이 제목입니다.
        else:
            cur['body'].append(line)
    out = []
    for e in events:
        if not e['title']:
            problems.append('제목이 없습니다: %s' % e['date'])
            continue
        whole = BRACKET.match(e['title'])     # [동지기도] 처럼 제목을 감싸면 중요 법회입니다.
        if whole:
            e['title'], e['important'] = whole.group(1), True
        item = {'date': e['date']}
        if e['_last'] != e['date']:
            item['through'] = e['_last']
        item['title'] = e['title']
        item['body'] = e['body']
        if e.get('important'):
            item['important'] = True
        out.append(item)
    if not out and not problems:
        problems.append('날짜로 시작하는 줄이 없습니다. "3월 1일 기도 이름" 처럼 적어 주세요')
    return out, problems


def upload_date(name):
    """파일을 마지막으로 올린 날. 알 수 없으면 오늘."""
    try:
        out = subprocess.run(['git', 'log', '-1', '--format=%cs', '--', 'dharma/' + name],
                             cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
        return datetime.date.fromisoformat(out)
    except (OSError, ValueError, subprocess.CalledProcessError):
        return datetime.date.today()


def main():
    old = []
    if os.path.exists(OUT):
        with open(OUT, encoding='utf-8') as f:
            old = json.load(f)['events']      # 깨져 있으면 여기서 멈춥니다. (빈 달력으로 덮어쓰지 않게)

    new, problems, unread = {}, [], set()
    for name in sorted(os.listdir(SRC)) if os.path.isdir(SRC) else []:
        path = os.path.join(SRC, name)
        ext = os.path.splitext(name)[1].lower()
        if name.startswith(('.', '~')) or ext == '.md' or not os.path.isfile(path):
            continue
        if ext not in READERS:
            problems.append((name, '한글 파일(.hwpx, .hwp)이 아니라서 읽지 않았습니다'))
            continue
        try:
            events, bad = parse(READERS[ext](path), upload_date(name))
        except Exception as e:                # 파일 하나가 잘못되어도 나머지는 반영합니다.
            problems.append((name, '파일을 읽지 못했습니다: %s' % e))
            unread.add(name)
            continue
        problems += [(name, b) for b in bad]
        for e in events:
            e['file'] = name
            new[(e['date'], e['title'])] = e

    kept = [e for e in old if (not e.get('file') or e['file'] in unread) and (e['date'], e['title']) not in new]
    events = sorted(kept + list(new.values()), key=lambda e: e['date'])
    with open(OUT, 'w', encoding='utf-8', newline='\n') as f:
        json.dump({'events': events}, f, ensure_ascii=False, indent=2)
        f.write('\n')

    print('달력의 법회 %d건, 그 가운데 한글 파일에서 온 것 %d건' % (len(events), len(new)))
    for e in sorted(new.values(), key=lambda e: e['date']):
        print('  %s%s  %s  (%s)' % (e['date'], ' ~ ' + e['through'] if 'through' in e else '', e['title'], e['file']))
    for name, why in problems:
        print('::error::%s - %s' % (name, why))
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
