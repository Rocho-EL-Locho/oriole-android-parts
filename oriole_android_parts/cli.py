# SPDX-License-Identifier: GPL-3.0-or-later
"""oriole-android-parts: build the private Android packages of the Pixel 6 port from Google's factory image.

  oriole-android-parts build --factory FACTORY.zip --prebuilt DIR|URL --out OUTDIR [--key KEY.rsa]

OUTDIR becomes a local apk repository: OUTDIR/aarch64/*.apk, OUTDIR/aarch64/APKINDEX.tar.gz and the public key
OUTDIR/<key name>.rsa.pub. Without --key, a key found in OUTDIR is reused, otherwise a new one is created there.
"""
import argparse
import calendar
import glob
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request

from . import apk
from .build import BuildError, Builder, sha256
from .factory import Factory, FactoryError

VERSION = '1.0.0'
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MANIFEST = os.path.join(HERE, 'manifest')


def load(name):
    with open(os.path.join(MANIFEST, name)) as f:
        return json.load(f)


def packages():
    out = {}
    for p in sorted(glob.glob(os.path.join(MANIFEST, 'packages', '*.json'))):
        with open(p) as f:
            m = json.load(f)
        out[m['name']] = m
    return out


class Prebuilt:
    """Our programs from a directory (built with tools/build-prebuilt.sh) or a release archive."""

    def __init__(self, where, manifest, workdir, log=print):
        self.expected = manifest['files']
        self.strict = False
        if where.startswith(('https://', 'http://')):
            self.dir = self._download(where, manifest.get('archive', {}), workdir, log)
            self.strict = True      # release assets must be exactly the published programs
        else:
            self.dir = where
        missing = [n for n in self.expected if not os.path.isfile(os.path.join(self.dir, n))]
        if missing:
            raise BuildError('missing in %s: %s (build them with tools/build-prebuilt.sh)'
                             % (self.dir, ' '.join(missing)))

    @staticmethod
    def _download(url, archive, workdir, log):
        log('downloading %s ...' % url)
        with urllib.request.urlopen(url) as r:
            data = r.read()
        want = archive.get('sha256') if archive.get('url') in (None, url) else None
        if not want:
            raise BuildError('no sha256 for %s in manifest/prebuilt.json; refusing an unchecked download' % url)
        if hashlib.sha256(data).hexdigest() != want:
            raise BuildError('%s: sha256 does not match manifest/prebuilt.json' % url)
        dst = os.path.join(workdir, 'prebuilt')
        with tarfile.open(fileobj=io.BytesIO(data)) as t:
            t.extractall(dst, filter='data')
        tops = os.listdir(dst)
        return os.path.join(dst, tops[0]) if len(tops) == 1 and os.path.isdir(os.path.join(dst, tops[0])) else dst

    def get(self, name):
        with open(os.path.join(self.dir, name), 'rb') as f:
            return f.read()

    def check(self, name, data):
        want = self.expected.get(name, {}).get('sha256')
        if want and sha256(data) != want:
            msg = ('prebuilt %s: sha256 %s differs from the reference build (%s); other compiler versions '
                   'give other hashes' % (name, sha256(data), want))
            if self.strict:
                raise BuildError(msg)
            return msg
        return None


def find_key(out, given):
    if given:
        return apk.Key(os.path.abspath(given))
    keys = sorted(glob.glob(os.path.join(out, '*.rsa')))
    if keys:
        return apk.Key(keys[0])
    return apk.Key.create(out, 'oriole-local-%08x' % int(time.time()))


def cmd_build(a):
    t0 = time.time()
    ident = load('factory.json')
    pkgs = packages()
    wanted = a.package or list(pkgs)
    unknown = [n for n in wanted if n not in pkgs]
    if unknown:
        raise BuildError('unknown package(s): ' + ' '.join(unknown))
    factory = Factory(a.factory, ident, check=not a.skip_factory_check)
    out = os.path.abspath(a.out)
    arch = os.path.join(out, 'aarch64')
    os.makedirs(arch, exist_ok=True)
    key = find_key(out, a.key)
    with open(os.path.join(out, key.name), 'wb') as f:
        f.write(key.public_pem())
    builddate = int(os.environ.get('SOURCE_DATE_EPOCH') or calendar.timegm(time.strptime(ident['date'], '%Y-%m-%d')))

    warnings = []
    with tempfile.TemporaryDirectory(prefix='oriole-android-parts-') as work:
        prebuilt = Prebuilt(a.prebuilt, load('prebuilt.json'), work)
        builder = Builder(factory, prebuilt, warn=lambda w: (warnings.append(w), print('warning: ' + w)))
        for name in wanted:
            m = pkgs[name]
            print('== %s-%s-r%d' % (name, m['pkgver'], m['pkgrel']))
            entries = builder.package(m)
            data = apk.build_package(m, entries, key, builddate, 'oriole-android-parts ' + VERSION)
            for old in glob.glob(os.path.join(arch, name + '-*.apk')):
                if apk.read_pkginfo(open(old, 'rb').read())[0]['pkgname'] == [name]:
                    os.remove(old)
            path = os.path.join(arch, '%s-%s-r%d.apk' % (name, m['pkgver'], m['pkgrel']))
            with open(path, 'wb') as f:
                f.write(data)
            print('   %d entries, %.1f MB -> %s' % (len(entries), len(data) / 1e6, os.path.relpath(path, out)))
    names = apk.write_index(os.path.join(arch, 'APKINDEX.tar.gz'), sorted(glob.glob(os.path.join(arch, '*.apk'))),
                            'oriole-android-parts (local, private)', key, builddate)
    print('index: %d packages, signed with %s' % (len(names), key.name))
    print('done in %.0f s; %d warning(s)' % (time.time() - t0, len(warnings)))
    print('Do not share these packages: they contain Google\'s files.')


def main(argv=None):
    p = argparse.ArgumentParser(prog='oriole-android-parts', description=__doc__.split('\n\n')[0])
    p.add_argument('--version', action='version', version=VERSION)
    sub = p.add_subparsers(dest='cmd', required=True)
    b = sub.add_parser('build', help='build the packages into a local apk repository')
    b.add_argument('--factory', required=True, help='Google factory image zip of oriole CP3A.261005.002.A1 '
                   '(or the image-oriole-*.zip inside it)')
    b.add_argument('--prebuilt', required=True, help='directory from tools/build-prebuilt.sh, or URL of a release '
                   'archive listed in manifest/prebuilt.json')
    b.add_argument('--out', required=True, help='output directory (becomes a local apk repository)')
    b.add_argument('--key', help='private RSA key (*.rsa) to sign with; default: reuse or create one in --out')
    b.add_argument('--package', action='append', help='build only this package (repeatable)')
    b.add_argument('--skip-factory-check', action='store_true',
                   help='do not hash the factory zip (only its size is checked; for repeated runs)')
    a = p.parse_args(argv)
    try:
        if a.cmd == 'build':
            cmd_build(a)
    except ImportError as e:
        print('error: %s (numpy is needed for the HDRnet weights)' % e, file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as e:
        print('error: %s failed: %s' % (e.cmd[0], (e.stderr or b'').decode(errors='replace').strip()),
              file=sys.stderr)
        return 1
    except (BuildError, FactoryError, OSError, ValueError) as e:
        print('error: %s' % e, file=sys.stderr)
        return 1
    return 0
