#!/usr/bin/env python3
"""Float literal fuzz: random decimal literals (many digits, huge and tiny exponents, denormals, ties) compiled by the x86-64
compiler and by the translated one must give identical files. This exercises the software x87 code of the translation.

    python3 tools/ac-arm64/fuzzfloat.py build/ac build/ac-arm64 [--count N] [--qemu qemu-aarch64]
"""
import argparse, os, random, subprocess, sys, tempfile

ap = argparse.ArgumentParser()
ap.add_argument('native')
ap.add_argument('translated')
ap.add_argument('--count', type=int, default=3000)
ap.add_argument('--seed', type=int, default=1)
ap.add_argument('--qemu', default='qemu-aarch64')
a = ap.parse_args()
rnd = random.Random(a.seed)

lits = ['1e22', '1e23', '5e-324', '4.9e-324', '2.4703282292062327e-324', '2.4703282292062328e-324', '2.2250738585072014e-308',
        '2.2250738585072011e-308', '1.7976931348623157e308', '1.7976931348623158e308', '1.7976931348623159e308', '9007199254740993',
        '9007199254740992.5', '0.1', '0.3', '123456789012345678901234567890', '1e300', '1e-300', '1e308', '1e309', '1e-320',
        '3.14159265358979323846264338327950288', '8.41e21', '0.000000000000000000000000000000000001', '4.35', '2.5e-5']
while len(lits) < a.count:
    nd = rnd.choice([1, 2, 5, 10, 16, 17, 18, 19, 25, 40, 60])
    digs = ''.join(rnd.choice('0123456789') for _ in range(nd)).lstrip('0') or '7'
    p = rnd.randint(0, len(digs))
    m = digs[:p] + '.' + digs[p:] if p < len(digs) else digs
    if m.endswith('.'):
        m = m[:-1]
    if m.startswith('.'):
        m = '0' + m
    e = rnd.choice([None, rnd.randint(-30, 30), rnd.randint(-340, 320), rnd.randint(-330, -300), rnd.randint(290, 315)])
    lits.append(m if e is None else '%se%d' % (m, e))

def compile_with(cmd, src, out):
    p = subprocess.run(cmd + [src, '-o', out], capture_output=True, cwd=os.path.dirname(src))
    return p.returncode, p.stdout, p.stderr.replace(out.encode(), b'OUT'), (open(out, 'rb').read() if os.path.exists(out) else None)

bad = 0
with tempfile.TemporaryDirectory() as d:
    for k in range(0, len(lits), 50):
        chunk = lits[k:k + 50]
        src = os.path.join(d, 'f%d.a' % k)
        open(src, 'w').write(''.join('double g%d = %s;\n' % (j, v) for j, v in enumerate(chunk)) + 'int main() { return 0; }\n')
        n = compile_with([os.path.abspath(a.native)], src, os.path.join(d, 'n.out'))
        q = compile_with(([a.qemu] if a.qemu else []) + [os.path.abspath(a.translated)], src, os.path.join(d, 'q.out'))
        if n != q:
            bad += 1
            # find the literal
            for v in chunk:
                s1 = os.path.join(d, 's.a')
                open(s1, 'w').write('double g = %s;\nint main() { return 0; }\n' % v)
                n1 = compile_with([os.path.abspath(a.native)], s1, os.path.join(d, 'n1.out'))
                q1 = compile_with(([a.qemu] if a.qemu else []) + [os.path.abspath(a.translated)], s1, os.path.join(d, 'q1.out'))
                if n1 != q1:
                    print('DIFFERENT for the literal', v)
print('%d literals: %s' % (len(lits), 'all identical' if not bad else '%d chunk(s) differ' % bad))
sys.exit(1 if bad else 0)
