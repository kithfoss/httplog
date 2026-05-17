#!/usr/bin/env python3
"""httplog — parse and summarize nginx/apache access logs.

Usage:
  httplog [OPTIONS] [LOGFILE]

Reads from LOGFILE or stdin if no file given.
Supports Apache/nginx combined log format and common log format (CLF).
"""

import re
import sys
import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone

# Apache/nginx combined log format (also accepts CLF without referer/UA)
_LOG_RE = re.compile(
    r'(\S+)'           # 1: client ip/host
    r' \S+ \S+'        # ident, auth user (ignored)
    r' \[([^\]]+)\]'   # 2: timestamp
    r' "([^"]*)"'      # 3: request line
    r' (\d{3})'        # 4: status code
    r' (\S+)'          # 5: bytes ('-' or integer)
    r'(?:'
        r' "([^"]*)"'  # 6: referer (optional, combined format)
        r' "([^"]*)"'  # 7: user-agent (optional, combined format)
    r')?'
)

_TS_FMT = '%d/%b/%Y:%H:%M:%S %z'


def parse_line(line: str) -> dict | None:
    m = _LOG_RE.match(line.strip())
    if not m:
        return None
    ip, ts_str, request, status_str, bytes_str = m.group(1, 2, 3, 4, 5)
    try:
        ts = datetime.strptime(ts_str, _TS_FMT)
    except ValueError:
        ts = None
    parts = request.split()
    method = parts[0] if parts else ''
    raw_path = parts[1] if len(parts) >= 2 else request
    path = raw_path.split('?')[0]  # strip query string for grouping
    try:
        byte_count = int(bytes_str)
    except (ValueError, TypeError):
        byte_count = 0
    return {
        'ip': ip,
        'ts': ts,
        'method': method,
        'path': path,
        'status': int(status_str),
        'bytes': byte_count,
        'raw': line.rstrip(),
    }


def parse_since(since_str: str) -> datetime | None:
    """Parse --since argument into a timezone-aware datetime.

    Accepts: '2h' (2 hours ago), '1d' (1 day ago), 'YYYY-MM-DD', 'YYYY-MM-DD HH:MM:SS'.
    """
    s = since_str.strip()
    now = datetime.now(tz=timezone.utc)
    if s.endswith('h'):
        try:
            return now - timedelta(hours=int(s[:-1]))
        except ValueError:
            pass
    if s.endswith('d'):
        try:
            return now - timedelta(days=int(s[:-1]))
        except ValueError:
            pass
    for fmt in ('%Y-%m-%dT%H:%M:%S', '%Y-%m-%d %H:%M:%S', '%Y-%m-%d'):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    return None


def fmt_bytes(n: int) -> str:
    for unit in ('B', 'KB', 'MB', 'GB', 'TB'):
        if n < 1024 or unit == 'TB':
            return f'{n} {unit}' if unit == 'B' else f'{n:.1f} {unit}'
        n /= 1024
    return f'{n:.1f} PB'


def _bar(pct: float, width: int = 20) -> str:
    filled = min(int(pct / 100 * width), width)
    return '█' * filled + '░' * (width - filled)


def print_summary(records: list, top_n: int) -> None:
    total = len(records)
    total_bytes = sum(r['bytes'] for r in records)
    status_counts = Counter(r['status'] for r in records)
    ip_counts = Counter(r['ip'] for r in records)
    path_counts = Counter(r['path'] for r in records)

    class_counts: Counter = Counter()
    for status, count in status_counts.items():
        class_counts[f'{status // 100}xx'] += count

    print(f'── httplog summary {"─" * 40}')
    print(f'  Requests : {total:,}')
    print(f'  Bandwidth: {fmt_bytes(total_bytes)}')
    if records:
        timestamps = [r['ts'] for r in records if r['ts']]
        if timestamps:
            earliest = min(timestamps)
            latest = max(timestamps)
            print(f'  From     : {earliest.strftime("%Y-%m-%d %H:%M:%S %Z")}')
            print(f'  To       : {latest.strftime("%Y-%m-%d %H:%M:%S %Z")}')

    print(f'\n── Status codes {"─" * 43}')
    for cls in sorted(class_counts):
        count = class_counts[cls]
        pct = 100 * count / total if total else 0
        print(f'  {cls}  {count:>7,}  {pct:5.1f}%  {_bar(pct)}')

    notable = {s: c for s, c in status_counts.items() if s >= 400}
    if notable:
        print()
        for status in sorted(notable):
            print(f'    {status}  {notable[status]:,}')

    print(f'\n── Top {top_n} URLs {"─" * 41}')
    for path, count in path_counts.most_common(top_n):
        pct = 100 * count / total if total else 0
        short = path if len(path) <= 50 else path[:47] + '...'
        print(f'  {count:>7,}  {pct:5.1f}%  {short}')

    print(f'\n── Top {top_n} IPs {"─" * 42}')
    for ip, count in ip_counts.most_common(top_n):
        pct = 100 * count / total if total else 0
        print(f'  {count:>7,}  {pct:5.1f}%  {ip}')


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog='httplog',
        description='Parse and summarize nginx/apache access logs.',
        epilog='Supports combined log format and CLF. Reads from LOGFILE or stdin.',
    )
    parser.add_argument('logfile', nargs='?', help='log file to parse (default: stdin)')
    parser.add_argument('--errors', action='store_true',
                        help='show only 4xx/5xx lines; exit 1 if any found')
    parser.add_argument('--top', type=int, default=10, metavar='N',
                        help='show top N items in each list (default: 10)')
    parser.add_argument('--since', metavar='WHEN',
                        help='filter to entries since WHEN (e.g. 2h, 1d, 2026-05-16)')
    args = parser.parse_args(argv)

    since_dt = None
    if args.since:
        since_dt = parse_since(args.since)
        if since_dt is None:
            print(f'httplog: cannot parse --since value: {args.since!r}', file=sys.stderr)
            return 2

    try:
        if args.logfile:
            with open(args.logfile) as f:
                lines = f.readlines()
        else:
            lines = sys.stdin.readlines()
    except OSError as e:
        print(f'httplog: {e}', file=sys.stderr)
        return 2

    records = []
    skipped = 0
    for line in lines:
        if not line.strip():
            continue
        r = parse_line(line)
        if r is None:
            skipped += 1
            continue
        if since_dt and r['ts'] and r['ts'] < since_dt:
            continue
        records.append(r)

    if skipped:
        print(f'httplog: skipped {skipped} unrecognized line(s)', file=sys.stderr)

    if not records:
        print('httplog: no records to summarize', file=sys.stderr)
        return 0

    if args.errors:
        errors = [r for r in records if r['status'] >= 400]
        if not errors:
            print('httplog: no errors found')
            return 0
        for r in errors:
            print(r['raw'])
        return 1

    print_summary(records, args.top)
    return 0


if __name__ == '__main__':
    sys.exit(main())
