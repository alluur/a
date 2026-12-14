#!/usr/bin/env python3
"""Differential test: compile every .a file with the x86-64 compiler and with the translated AArch64 compiler
(under qemu-aarch64) and compare the produced files, the messages and the exit codes byte for byte.

    python3 tools/ac-arm64/difftest.py build/ac build/ac-arm64 [-t TARGET]... [--quick] [--jobs N]
"""
import argparse, concurrent.futures, glob, os, shutil, subprocess, sys, tempfile

ap = argparse.ArgumentParser()
ap.add_argument('native')
ap.add_argument('translated')
ap.add_argument('-t', dest='targets', action='append')
ap.add_argument('--quick', action='store_true', help='every 8th file only')
ap.add_argument('--jobs', type=int, default=os.cpu_count())
ap.add_argument('--qemu', default='qemu-aarch64', help='empty string: run the translated compiler directly (on an ARM64 machine)')
args = ap.parse_args()
targets = args.targets or ['linux', 'android']
root = os.getcwd()
files = sorted(set(glob.glob('examples/**/*.a', recursive=True) + glob.glob('tests/*.a') + glob.glob('docs/book/samples/**/*.a', recursive=True)))
if args.quick:
    files = files[::8]
runner = [args.qemu] if args.qemu else []

def run(cmd, cwd):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, timeout=600)
    return p.returncode, p.stdout, p.stderr

def one(job):
    f, t = job
    with tempfile.TemporaryDirectory() as d:
        res = []
        for name, cmd0 in (('n', [os.path.abspath(args.native)]), ('q', runner + [os.path.abspath(args.translated)])):
            out = os.path.join(d, name + '.out')
            src_dir = os.path.dirname(os.path.join(root, f))
            rc, so, se = run(cmd0 + ['-t', t, os.path.basename(f), '-o', out, '-v', '1', '-r', 'release'], src_dir)
            data = open(out, 'rb').read() if os.path.exists(out) else None
            res.append((rc, so.replace(out.encode(), b'OUT'), se.replace(out.encode(), b'OUT'), data))
        return f, t, res[0] == res[1], res

bad = 0
jobs = [(f, t) for f in files for t in targets]
done = 0
with concurrent.futures.ThreadPoolExecutor(args.jobs) as ex:
    for f, t, same, res in ex.map(one, jobs):
        done += 1
        if not same:
            bad += 1
            print('DIFFERENT: %s [%s]  rc %s/%s  out %s/%s' % (f, t, res[0][0], res[1][0],
                  'none' if res[0][3] is None else len(res[0][3]), 'none' if res[1][3] is None else len(res[1][3])))
            if res[0][2] != res[1][2]:
                print('   stderr native: %r\n   stderr x2a   : %r' % (res[0][2][:200], res[1][2][:200]))
print('%d compilations (%d files x %d targets): %d different' % (len(jobs), len(files), len(targets), bad))
sys.exit(1 if bad else 0)
