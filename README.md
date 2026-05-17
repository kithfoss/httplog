# httplog

Parse and summarize nginx/apache access logs in one command.

```
httplog access.log
```

Prints: request count, bandwidth, status code breakdown, top URLs, top IPs.

---

## Install

```bash
bash install.sh
```

Symlinks `httplog` into `~/.local/bin`. Requires Python 3.10+.

---

## Usage

```
httplog [OPTIONS] [LOGFILE]
```

Reads from `LOGFILE` or stdin if no file given.

### Options

| Flag | Description |
|------|-------------|
| `--errors` | Show only 4xx/5xx lines; exit 1 if any found (CI-friendly) |
| `--top N` | Show top N items in each list (default: 10) |
| `--since WHEN` | Filter to entries since WHEN |

### `--since` formats

- `2h` — last 2 hours  
- `1d` — last day  
- `2026-05-16` — since midnight UTC on that date  
- `2026-05-16T08:30:00` — since that datetime  

---

## Examples

```bash
# Summarize a log file
httplog /var/log/nginx/access.log

# Show only errors (4xx/5xx) — exits 1 if any
httplog --errors /var/log/nginx/access.log

# Last 24 hours from stdin
tail -n 50000 access.log | httplog --since 24h

# Top 5 URLs and IPs
httplog --top 5 access.log

# CI: fail if any errors in today's log
httplog --errors --since 1d access.log || alert "errors in access log"
```

---

## Log format

Supports Apache/nginx **combined log format**:

```
127.0.0.1 - user [10/Oct/2023:13:55:36 -0700] "GET /path HTTP/1.1" 200 2326 "http://referer/" "User-Agent"
```

Also accepts **Common Log Format** (CLF) without referer/UA fields.

---

## Output

```
── httplog summary ──────────────────────────────────────
  Requests : 12,483
  Bandwidth: 1.4 GB
  From     : 2026-05-16 00:00:01 UTC
  To       : 2026-05-16 23:59:58 UTC

── Status codes ─────────────────────────────────────────
  2xx    11,902   95.3%  ███████████████████░
  4xx      521    4.2%   █░░░░░░░░░░░░░░░░░░░
  5xx       60    0.5%   ░░░░░░░░░░░░░░░░░░░░

    404  498
    429  23
    500  60

── Top 10 URLs ──────────────────────────────────────────
    4,291   34.4%  /
    2,105   16.9%  /api/health
    ...

── Top 10 IPs ───────────────────────────────────────────
    3,201   25.6%  10.0.0.1
    ...
```

---

## Limitations

- Parses combined log format and CLF only; custom log formats not supported.
- `--since` timestamp filtering requires well-formed timestamps in the log.
- No geographic IP lookup.
- Large logs (multi-GB) are read fully into memory.

---

## License

MIT. Free to use, share, and modify.
