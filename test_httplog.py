#!/usr/bin/env python3
"""Tests for httplog.py — stdlib only, no external deps."""

import io
import sys
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from httplog import parse_line, parse_since, fmt_bytes, print_summary, main


# Sample log lines for reuse
COMBINED = (
    '192.168.1.1 - frank [10/Oct/2023:13:55:36 -0700] '
    '"GET /index.html HTTP/1.1" 200 2326 '
    '"http://example.com/" "Mozilla/5.0"'
)
CLF = (
    '10.0.0.1 - - [10/Oct/2023:13:55:36 +0000] '
    '"POST /api/data HTTP/1.1" 201 512'
)
NOT_FOUND = (
    '10.0.0.2 - - [10/Oct/2023:14:00:00 +0000] '
    '"GET /missing HTTP/1.1" 404 0 "-" "-"'
)
SERVER_ERR = (
    '10.0.0.3 - - [10/Oct/2023:14:01:00 +0000] '
    '"GET /broken HTTP/1.1" 500 100 "-" "-"'
)
WITH_QUERY = (
    '1.2.3.4 - - [11/Oct/2023:08:00:00 +0000] '
    '"GET /search?q=hello&page=2 HTTP/1.1" 200 800 "-" "-"'
)
DASHES_BYTES = (
    '1.2.3.4 - - [11/Oct/2023:09:00:00 +0000] '
    '"HEAD / HTTP/1.1" 304 - "-" "-"'
)


class TestParseLine(unittest.TestCase):

    def test_combined_format(self):
        r = parse_line(COMBINED)
        self.assertIsNotNone(r)
        self.assertEqual(r['ip'], '192.168.1.1')
        self.assertEqual(r['method'], 'GET')
        self.assertEqual(r['path'], '/index.html')
        self.assertEqual(r['status'], 200)
        self.assertEqual(r['bytes'], 2326)

    def test_clf_format_no_referer_ua(self):
        r = parse_line(CLF)
        self.assertIsNotNone(r)
        self.assertEqual(r['ip'], '10.0.0.1')
        self.assertEqual(r['method'], 'POST')
        self.assertEqual(r['path'], '/api/data')
        self.assertEqual(r['status'], 201)
        self.assertEqual(r['bytes'], 512)

    def test_404_line(self):
        r = parse_line(NOT_FOUND)
        self.assertIsNotNone(r)
        self.assertEqual(r['status'], 404)
        self.assertEqual(r['path'], '/missing')

    def test_500_line(self):
        r = parse_line(SERVER_ERR)
        self.assertIsNotNone(r)
        self.assertEqual(r['status'], 500)

    def test_query_string_stripped_from_path(self):
        r = parse_line(WITH_QUERY)
        self.assertIsNotNone(r)
        self.assertEqual(r['path'], '/search')

    def test_dash_bytes_treated_as_zero(self):
        r = parse_line(DASHES_BYTES)
        self.assertIsNotNone(r)
        self.assertEqual(r['bytes'], 0)

    def test_invalid_line_returns_none(self):
        self.assertIsNone(parse_line('not a log line'))
        self.assertIsNone(parse_line(''))
        self.assertIsNone(parse_line('   '))
        self.assertIsNone(parse_line('# comment'))

    def test_raw_preserved(self):
        r = parse_line(COMBINED)
        self.assertEqual(r['raw'], COMBINED)

    def test_timestamp_parsed(self):
        r = parse_line(COMBINED)
        self.assertIsNotNone(r['ts'])
        self.assertEqual(r['ts'].year, 2023)
        self.assertEqual(r['ts'].month, 10)
        self.assertEqual(r['ts'].day, 10)

    def test_timestamp_utc_offset(self):
        r = parse_line(CLF)
        self.assertIsNotNone(r['ts'])
        self.assertEqual(r['ts'].tzinfo, timezone.utc)

    def test_trailing_newline_handled(self):
        r = parse_line(COMBINED + '\n')
        self.assertIsNotNone(r)

    def test_ipv4_address(self):
        r = parse_line(NOT_FOUND)
        self.assertEqual(r['ip'], '10.0.0.2')

    def test_head_request(self):
        r = parse_line(DASHES_BYTES)
        self.assertIsNotNone(r)
        self.assertEqual(r['method'], 'HEAD')
        self.assertEqual(r['status'], 304)

    def test_redirect_status(self):
        line = (
            '1.2.3.4 - - [11/Oct/2023:10:00:00 +0000] '
            '"GET /old HTTP/1.1" 301 0 "-" "-"'
        )
        r = parse_line(line)
        self.assertIsNotNone(r)
        self.assertEqual(r['status'], 301)

    def test_path_with_multiple_query_params(self):
        line = (
            '1.2.3.4 - - [11/Oct/2023:10:00:00 +0000] '
            '"GET /api/v2/items?sort=asc&limit=100&page=3 HTTP/2.0" 200 4096 "-" "-"'
        )
        r = parse_line(line)
        self.assertIsNotNone(r)
        self.assertEqual(r['path'], '/api/v2/items')


class TestParseSince(unittest.TestCase):

    def test_hours_suffix(self):
        result = parse_since('2h')
        self.assertIsNotNone(result)
        now = datetime.now(tz=timezone.utc)
        diff = now - result
        self.assertAlmostEqual(diff.total_seconds() / 3600, 2, delta=0.1)

    def test_days_suffix(self):
        result = parse_since('1d')
        self.assertIsNotNone(result)
        now = datetime.now(tz=timezone.utc)
        diff = now - result
        self.assertAlmostEqual(diff.total_seconds() / 86400, 1, delta=0.1)

    def test_iso_date(self):
        result = parse_since('2026-05-16')
        self.assertIsNotNone(result)
        self.assertEqual(result.year, 2026)
        self.assertEqual(result.month, 5)
        self.assertEqual(result.day, 16)

    def test_iso_datetime(self):
        result = parse_since('2026-05-16 08:30:00')
        self.assertIsNotNone(result)
        self.assertEqual(result.hour, 8)
        self.assertEqual(result.minute, 30)

    def test_iso_datetime_t_separator(self):
        result = parse_since('2026-05-16T08:30:00')
        self.assertIsNotNone(result)
        self.assertEqual(result.hour, 8)

    def test_invalid_returns_none(self):
        self.assertIsNone(parse_since('yesterday'))
        self.assertIsNone(parse_since('last week'))
        self.assertIsNone(parse_since('xh'))
        self.assertIsNone(parse_since(''))

    def test_large_hours(self):
        result = parse_since('24h')
        self.assertIsNotNone(result)

    def test_large_days(self):
        result = parse_since('30d')
        self.assertIsNotNone(result)

    def test_zero_hours(self):
        result = parse_since('0h')
        self.assertIsNotNone(result)


class TestFmtBytes(unittest.TestCase):

    def test_bytes(self):
        self.assertEqual(fmt_bytes(0), '0 B')
        self.assertEqual(fmt_bytes(512), '512 B')
        self.assertEqual(fmt_bytes(1023), '1023 B')

    def test_kilobytes(self):
        result = fmt_bytes(1024)
        self.assertIn('KB', result)

    def test_megabytes(self):
        result = fmt_bytes(1024 * 1024)
        self.assertIn('MB', result)

    def test_gigabytes(self):
        result = fmt_bytes(1024 ** 3)
        self.assertIn('GB', result)

    def test_terabytes(self):
        result = fmt_bytes(1024 ** 4)
        self.assertIn('TB', result)

    def test_fractional_kb(self):
        result = fmt_bytes(1536)  # 1.5 KB
        self.assertIn('1.5', result)
        self.assertIn('KB', result)


class TestPrintSummary(unittest.TestCase):

    def _capture(self, records, top_n=10):
        buf = io.StringIO()
        with patch('sys.stdout', buf):
            print_summary(records, top_n)
        return buf.getvalue()

    def _make_records(self, lines):
        return [r for line in lines if (r := parse_line(line))]

    def test_summary_contains_requests(self):
        records = self._make_records([COMBINED, CLF, NOT_FOUND])
        out = self._capture(records)
        self.assertIn('3', out)  # 3 requests
        self.assertIn('Requests', out)

    def test_summary_shows_status_classes(self):
        records = self._make_records([COMBINED, NOT_FOUND, SERVER_ERR])
        out = self._capture(records)
        self.assertIn('2xx', out)
        self.assertIn('4xx', out)
        self.assertIn('5xx', out)

    def test_summary_shows_top_urls(self):
        records = self._make_records([COMBINED, CLF, NOT_FOUND])
        out = self._capture(records)
        self.assertIn('/index.html', out)

    def test_summary_shows_top_ips(self):
        records = self._make_records([COMBINED, CLF])
        out = self._capture(records)
        self.assertIn('192.168.1.1', out)
        self.assertIn('10.0.0.1', out)

    def test_bandwidth_shown(self):
        records = self._make_records([COMBINED])
        out = self._capture(records)
        self.assertIn('Bandwidth', out)

    def test_top_n_respected(self):
        # Generate 20 distinct paths, then request top 5
        lines = []
        for i in range(20):
            lines.append(
                f'1.2.3.4 - - [11/Oct/2023:10:00:00 +0000] '
                f'"GET /path/{i} HTTP/1.1" 200 100 "-" "-"'
            )
        records = self._make_records(lines)
        out = self._capture(records, top_n=5)
        # Should show exactly 5 paths in URL section, not 20
        # Count /path/ occurrences
        path_lines = [l for l in out.split('\n') if '/path/' in l]
        self.assertLessEqual(len(path_lines), 5)

    def test_error_status_details_shown(self):
        records = self._make_records([NOT_FOUND, SERVER_ERR])
        out = self._capture(records)
        self.assertIn('404', out)
        self.assertIn('500', out)

    def test_single_record(self):
        records = self._make_records([COMBINED])
        out = self._capture(records)
        self.assertIn('1', out)


class TestMain(unittest.TestCase):

    def _run(self, args, stdin_text=None):
        buf_out = io.StringIO()
        buf_err = io.StringIO()
        with patch('sys.stdout', buf_out), patch('sys.stderr', buf_err):
            if stdin_text is not None:
                with patch('sys.stdin', io.StringIO(stdin_text)):
                    code = main(args)
            else:
                code = main(args)
        return code, buf_out.getvalue(), buf_err.getvalue()

    def _log_text(self, lines):
        return '\n'.join(lines) + '\n'

    def test_reads_from_stdin(self):
        text = self._log_text([COMBINED, CLF])
        code, out, _ = self._run([], stdin_text=text)
        self.assertEqual(code, 0)
        self.assertIn('Requests', out)

    def test_reads_from_file(self, tmp_path=None):
        import tempfile, os
        text = self._log_text([COMBINED, CLF, NOT_FOUND])
        with tempfile.NamedTemporaryFile(mode='w', suffix='.log', delete=False) as f:
            f.write(text)
            fname = f.name
        try:
            code, out, _ = self._run([fname])
            self.assertEqual(code, 0)
            self.assertIn('Requests', out)
        finally:
            os.unlink(fname)

    def test_missing_file_exits_2(self):
        code, _, err = self._run(['/nonexistent/path.log'])
        self.assertEqual(code, 2)
        self.assertIn('httplog:', err)

    def test_errors_flag_no_errors(self):
        text = self._log_text([COMBINED, CLF])
        code, out, _ = self._run(['--errors'], stdin_text=text)
        self.assertEqual(code, 0)
        self.assertIn('no errors', out)

    def test_errors_flag_with_errors(self):
        text = self._log_text([COMBINED, NOT_FOUND, SERVER_ERR])
        code, out, _ = self._run(['--errors'], stdin_text=text)
        self.assertEqual(code, 1)
        self.assertIn('/missing', out)
        self.assertIn('/broken', out)
        self.assertNotIn('/index.html', out)  # 200 should be excluded

    def test_errors_flag_raw_lines(self):
        text = self._log_text([NOT_FOUND])
        code, out, _ = self._run(['--errors'], stdin_text=text)
        self.assertEqual(code, 1)
        self.assertIn(NOT_FOUND, out)

    def test_top_flag(self):
        lines = [
            f'1.2.3.4 - - [11/Oct/2023:10:00:00 +0000] '
            f'"GET /p/{i} HTTP/1.1" 200 100 "-" "-"'
            for i in range(20)
        ]
        text = self._log_text(lines)
        code, out, _ = self._run(['--top', '3'], stdin_text=text)
        self.assertEqual(code, 0)
        path_lines = [l for l in out.split('\n') if '/p/' in l]
        self.assertLessEqual(len(path_lines), 3)

    def test_since_flag_filters(self):
        # Two log lines from 2023, filter with since=2026 → should get 0 records
        text = self._log_text([COMBINED, CLF])
        code, out, err = self._run(['--since', '2026-01-01'], stdin_text=text)
        self.assertEqual(code, 0)
        self.assertIn('no records', err)

    def test_since_flag_invalid(self):
        text = self._log_text([COMBINED])
        code, out, err = self._run(['--since', 'yesterday'], stdin_text=text)
        self.assertEqual(code, 2)
        self.assertIn('cannot parse', err)

    def test_empty_input(self):
        code, out, err = self._run([], stdin_text='')
        self.assertEqual(code, 0)
        self.assertIn('no records', err)

    def test_only_blank_lines(self):
        code, out, err = self._run([], stdin_text='\n\n\n')
        self.assertEqual(code, 0)
        self.assertIn('no records', err)

    def test_skipped_lines_reported(self):
        text = 'not a log line\n' + COMBINED + '\n'
        code, out, err = self._run([], stdin_text=text)
        self.assertEqual(code, 0)
        self.assertIn('skipped 1', err)

    def test_summary_normal_exit_0(self):
        text = self._log_text([COMBINED, CLF, NOT_FOUND])
        code, out, _ = self._run([], stdin_text=text)
        self.assertEqual(code, 0)

    def test_mixed_status_codes(self):
        lines = [COMBINED, CLF, NOT_FOUND, SERVER_ERR,
                 '1.2.3.4 - - [10/Oct/2023:15:00:00 +0000] "GET / HTTP/1.1" 301 0 "-" "-"']
        text = self._log_text(lines)
        code, out, _ = self._run([], stdin_text=text)
        self.assertEqual(code, 0)
        self.assertIn('2xx', out)
        self.assertIn('3xx', out)
        self.assertIn('4xx', out)
        self.assertIn('5xx', out)

    def test_high_request_volume(self):
        lines = [COMBINED] * 500
        text = self._log_text(lines)
        code, out, _ = self._run([], stdin_text=text)
        self.assertEqual(code, 0)
        self.assertIn('500', out)

    def test_single_line_input(self):
        text = COMBINED + '\n'
        code, out, _ = self._run([], stdin_text=text)
        self.assertEqual(code, 0)
        self.assertIn('1', out)

    def test_bytes_aggregated(self):
        # COMBINED has 2326 bytes, CLF has 512
        text = self._log_text([COMBINED, CLF])
        code, out, _ = self._run([], stdin_text=text)
        self.assertEqual(code, 0)
        self.assertIn('Bandwidth', out)

    def test_since_2h_passes_2023_lines(self):
        # --since 2h from now (2026) filters out 2023 lines — no records
        text = self._log_text([COMBINED, CLF])
        code, out, err = self._run(['--since', '2h'], stdin_text=text)
        self.assertEqual(code, 0)
        self.assertIn('no records', err)


if __name__ == '__main__':
    unittest.main()
