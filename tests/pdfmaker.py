"""A tiny text PDF for tests (no PDF library needed to write one): pages of plain lines in Helvetica."""
from __future__ import annotations


def text_pdf(*pages: list[str]) -> bytes:
    objs: list[bytes] = [b'<< /Type /Catalog /Pages 2 0 R >>', b'']      # 2: the page tree, filled in below
    font = 3
    objs.append(b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>')
    kids = []
    for lines in pages:
        ops = ['BT', '/F1 10 Tf', '12 TL', '50 760 Td']
        for line in lines:
            safe = line.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')
            ops.append('(%s) Tj T*' % safe)
        ops.append('ET')
        stream = '\n'.join(ops).encode('latin-1')
        objs.append(b'<< /Length %d >>\nstream\n' % len(stream) + stream + b'\nendstream')
        content = len(objs)
        objs.append(b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents %d 0 R '
                    b'/Resources << /Font << /F1 %d 0 R >> >> >>' % (content, font))
        kids.append(len(objs))
    objs[1] = b'<< /Type /Pages /Kids [%s] /Count %d >>' % (b' '.join(b'%d 0 R' % k for k in kids), len(kids))
    out = bytearray(b'%PDF-1.4\n')
    offsets = []
    for n, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b'%d 0 obj\n' % n + body + b'\nendobj\n'
    xref = len(out)
    out += b'xref\n0 %d\n0000000000 65535 f \n' % (len(objs) + 1)
    for off in offsets:
        out += b'%010d 00000 n \n' % off
    out += b'trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (len(objs) + 1, xref)
    return bytes(out)
