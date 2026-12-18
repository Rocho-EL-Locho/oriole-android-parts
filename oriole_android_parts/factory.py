# SPDX-License-Identifier: GPL-3.0-or-later
"""Access to the files of Google's factory image, straight from the zip (nothing is extracted to disk).

Sources are named in manifest/factory.json, e.g. "vendor" (vendor.img) or "camera" (an APEX payload inside
vendor.img). A file is addressed as "<source>:<absolute path>", e.g. "vendor:/bin/hw/gpsd".
"""
import hashlib
import os

from .ext4 import Ext4
from .zipread import BytesReader, FileReader, Zip


class FactoryError(Exception):
    pass


def sha256_file(path, progress=None):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            b = f.read(8 << 20)
            if not b:
                break
            h.update(b)
            if progress:
                progress(len(b))
    return h.hexdigest()


class Factory:
    def __init__(self, path, ident, log=print, check=True):
        """ident: contents of manifest/factory.json. Accepts the factory zip or the image zip inside it."""
        self.ident, self.log = ident, log
        outer, inner = ident['factory_zip'], ident['image_zip']
        size = os.path.getsize(path)
        if size not in (outer['size'], inner['size']):
            raise FactoryError('%s: size %d matches neither %s nor %s' % (path, size, outer['name'], inner['name']))
        if check:
            log('checking sha256 of %s (%.1f GB) ...' % (os.path.basename(path), size / 1e9))
            digest = sha256_file(path)
            if digest not in (outer['sha256'], inner['sha256']):
                raise FactoryError('%s: sha256 %s is not the expected image %s (%s)'
                                   % (path, digest, ident['build'], outer['name']))
        r = FileReader(path)
        z = Zip(r)
        if inner['member'] in z.names():
            z = Zip(z.member(inner['member']))
        self.zip = z
        self._images, self._sources = {}, {}

    def image(self, name):
        if name not in self._images:
            self.log('opening %s ...' % name)
            self._images[name] = Ext4(self.zip.member(name))
        return self._images[name]

    def source(self, name):
        """ext4 file system of a source from factory.json (an image or an APEX payload in an image)."""
        if name not in self._sources:
            spec = self.ident['sources'].get(name)
            if spec is None:
                raise FactoryError('unknown source ' + name)
            fs = self.image(spec['image'])
            if 'apex' in spec:
                apex = Zip(fs.reader(fs.lookup(spec['apex'])))
                if 'original_apex' in apex.names():        # compressed APEX: the real one is wrapped
                    apex = Zip(BytesReader(apex.read('original_apex')))
                fs = Ext4(apex.member('apex_payload.img'))
            self._sources[name] = fs
        return self._sources[name]

    @staticmethod
    def split(ref):
        src, _, path = ref.partition(':')
        if not path.startswith('/'):
            raise FactoryError('bad file reference ' + ref)
        return src, path

    def inode(self, ref):
        src, path = self.split(ref)
        fs = self.source(src)
        try:
            return fs, fs.lookup(path)
        except FileNotFoundError:
            raise FactoryError('not in the image: ' + ref) from None

    def read(self, ref):
        fs, node = self.inode(ref)
        if not node.is_file():
            raise FactoryError('not a regular file: ' + ref)
        return fs.read(node)

    def readlink(self, ref):
        fs, node = self.inode(ref)
        if not node.is_link():
            raise FactoryError('not a symlink: ' + ref)
        return fs.readlink(node)

    def tree(self, ref):
        """All entries below a directory: list of (relative path, 'dir'|'file'|'link', None|bytes|target)."""
        src, path = self.split(ref)
        fs = self.source(src)
        out = []
        for rel, node in fs.walk(path):
            if node.is_dir():
                out.append((rel, 'dir', None))
            elif node.is_link():
                out.append((rel, 'link', fs.readlink(node)))
            elif node.is_file():
                out.append((rel, 'file', fs.read(node)))
        return out
