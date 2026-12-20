"""Fastest run-length encoder.

Reads the single input file from MAKEFUN_INPUT_DIR (fallback /input),
writes the run-length encoding to the matching .out file in
MAKEFUN_OUTPUT_DIR (fallback /output).

Strategy, chosen by sampling how many distinct 8-byte chunks the input
holds at three positions:
- one repeated letter throughout: answer directly;
- very few distinct chunks (patterned input): memoised 64-byte chunks;
- few distinct chunks (small alphabet): memoised 8-byte chunks;
- otherwise: a tight per-byte loop with a precomputed pair table.
Chunk caches have a size cap; past it the rest falls back to the
per-byte loop, so a misleading sample cannot blow up the run time.
"""
import posix
import sys

# Pair table: T[letter][count] = b"<letter><count>" for counts < 20.
T = [None] * 256
for _k in range(97, 123):
    T[_k] = [bytes([_k]) + str(_c).encode() for _c in range(20)]


def manual(s, out, prev, cnt, T=T):
    """Encode bytes s continuing a run of prev already cnt long."""
    append = out.append
    for ch in s:
        if ch == prev:
            cnt += 1
        else:
            append(T[prev][cnt] if cnt < 20
                   else bytes([prev]) + str(cnt).encode())
            prev = ch
            cnt = 1
    append(T[prev][cnt] if cnt < 20 else bytes([prev]) + str(cnt).encode())
    return b''.join(out)


def chunk_info(chunk, T=T):
    """Summarise a chunk: (middle, first letter, first run length,
    last letter, last run length, first piece, single-run flag).
    Middle holds the fully encoded runs between the first and last."""
    runs = []
    prev = chunk[0]
    cnt = 1
    for ch in chunk[1:]:
        if ch == prev:
            cnt += 1
        else:
            runs.append((prev, cnt))
            prev = ch
            cnt = 1
    runs.append((prev, cnt))
    if len(runs) == 1:
        k, c = runs[0]
        return (b'', k, c, k, c, None, True)
    mid = b''.join(T[k][c] if c < 20 else bytes([k]) + str(c).encode()
                   for k, c in runs[1:-1])
    fl, fc = runs[0]
    ll, lc = runs[-1]
    first = T[fl][fc] if fc < 20 else bytes([fl]) + str(fc).encode()
    return (mid, fl, fc, ll, lc, first, False)


def chunked(s, size, limit, T=T):
    """Encode with memoised chunks of the given size (slice keys)."""
    n = len(s)
    full = n // size * size
    cache = {}
    get = cache.get
    out = []
    append = out.append
    cur = -1
    cur_len = 0
    cur_row = None
    i = 0
    while i < full:
        chunk = s[i:i + size]
        e = get(chunk)
        if e is None:
            if len(cache) >= limit:
                break
            e = chunk_info(chunk)
            cache[chunk] = e
        mid, fl, fc, ll, lc, first, single = e
        if single:
            if fl == cur:
                cur_len += fc
            else:
                if cur >= 0:
                    append(cur_row[cur_len] if cur_len < 20
                           else bytes([cur]) + str(cur_len).encode())
                cur, cur_len, cur_row = fl, fc, T[fl]
        elif fl == cur:
            cur_len += fc
            append(cur_row[cur_len] if cur_len < 20
                   else bytes([cur]) + str(cur_len).encode())
            if mid:
                append(mid)
            cur, cur_len, cur_row = ll, lc, T[ll]
        else:
            if cur >= 0:
                append(cur_row[cur_len] if cur_len < 20
                       else bytes([cur]) + str(cur_len).encode())
            append(first)
            if mid:
                append(mid)
            cur, cur_len, cur_row = ll, lc, T[ll]
        i += size
    if cur < 0:
        return manual(s[1:], out, s[0], 1)
    return manual(s[i:], out, cur, cur_len)


def chunked8(s, T=T):
    """Encode with memoised 8-byte chunks keyed by their int value."""
    n = len(s)
    full = n // 8 * 8
    cache = {}
    get = cache.get
    out = []
    append = out.append
    cur = -1
    cur_len = 0
    cur_row = None
    i = 0
    bo = sys.byteorder
    for q in memoryview(s[:full]).cast('Q'):
        e = get(q)
        if e is None:
            if len(cache) >= 8192:
                break
            e = chunk_info(q.to_bytes(8, bo))
            cache[q] = e
        mid, fl, fc, ll, lc, first, single = e
        if single:
            if fl == cur:
                cur_len += fc
            else:
                if cur >= 0:
                    append(cur_row[cur_len] if cur_len < 20
                           else bytes([cur]) + str(cur_len).encode())
                cur, cur_len, cur_row = fl, fc, T[fl]
        elif fl == cur:
            cur_len += fc
            append(cur_row[cur_len] if cur_len < 20
                   else bytes([cur]) + str(cur_len).encode())
            if mid:
                append(mid)
            cur, cur_len, cur_row = ll, lc, T[ll]
        else:
            if cur >= 0:
                append(cur_row[cur_len] if cur_len < 20
                       else bytes([cur]) + str(cur_len).encode())
            append(first)
            if mid:
                append(mid)
            cur, cur_len, cur_row = ll, lc, T[ll]
        i += 8
    if cur < 0:
        return manual(s[1:], out, s[0], 1)
    return manual(s[i:], out, cur, cur_len)


def encode(s):
    n = len(s)
    if n < 4096:
        return manual(s[1:], [], s[0], 1)
    # Sample distinct 8-byte chunks at the start, middle and end.
    dmax = 0
    uniform = True
    first = s[0]
    for pos in (0, n // 2 - 1024, n - 2048):
        smp = s[pos:pos + 2048]
        d = len(set(memoryview(smp).cast('Q')))
        if d > dmax:
            dmax = d
        if d != 1 or smp[0] != first:
            uniform = False
    if uniform and s.count(s[:1]) == n:
        return bytes([first]) + str(n).encode()
    if dmax <= 32:
        return chunked(s, 64, 1024)
    if dmax <= 180:
        return chunked8(s)
    return manual(s[1:], [], s[0], 1)


def main():
    environ = posix.environ
    in_dir = environ.get(b'MAKEFUN_INPUT_DIR', b'/input')
    out_dir = environ.get(b'MAKEFUN_OUTPUT_DIR', b'/output')
    name = posix.listdir(in_dir)[0]
    with open(in_dir + b'/' + name, 'rb') as f:
        data = f.read()
    if data.endswith(b'\n'):
        data = data[:-1]
    if data.endswith(b'\r'):
        data = data[:-1]
    result = encode(data) if data else b''
    if name.endswith(b'.in'):
        name = name[:-3] + b'.out'
    else:
        name = name + b'.out'
    with open(out_dir + b'/' + name, 'wb') as f:
        f.write(result)


if __name__ == '__main__':
    main()
