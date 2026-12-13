"""Локальные тесты на текстовых шаблонах и фиктивных контейнерах без компилятора."""
import io
from pathlib import Path
import re
import tarfile
import subprocess
from tempfile import mkdtemp
import unittest
import zipfile

import audit as a

GOOD_STATUS = ('Package: termux-tools\nVersion: '+a.VERSION+
               '\nArchitecture: aarch64\nStatus: install ok installed\n')
HEAD = b'\x7fELF\x02\x01\x01'+bytes(11)+b'\xb7\x00'+bytes(44)
LINK = 'dash←./bin/sh\n'


def tar(items):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode='w:gz') as t:
        for name, data in items.items():
            entry = tarfile.TarInfo('./'+name)
            entry.size = len(data)
            entry.mode = 0o700
            t.addfile(entry, io.BytesIO(data))
    return buf.getvalue()


def archive(items):
    out = bytearray(b'!<arch>\n')
    for key, data in items.items():
        out.extend(f'{key:<16}{0:<12}{0:<6}{0:<6}{"100644":<8}{len(data):<10}\x60\n'.encode())
        out.extend(data)
        if len(data) % 2:
            out.extend(b'\n')
    return out


def model(work):
    templates = work/'templates'
    paths = {key:templates/'scripts'/key[4:] for key in a.checks.REQUIRED if key.startswith('bin/')}
    paths.update({a.checks.PRE:templates/'preinst', a.checks.EXAMPLE:work/'source/termux.properties',
                  a.checks.PROFILE:templates/'init-termux-properties.sh',
                  'etc/termux-login.sh':templates/'termux-login.sh', 'etc/motd.sh':templates/'motds/motd.sh'})
    return {k:re.sub(br'\A#!/bin/', b'#!'+a.PREFIX.encode()+b'/bin/', p.read_bytes())
            for k,p in paths.items()}


def sample_zip(path, payload):
    entries = {**payload, **{n:HEAD for n in a.CORE},
               'SYMLINKS.txt':LINK.encode(), 'var/lib/dpkg/status':GOOD_STATUS.encode()}
    with zipfile.ZipFile(path, 'x') as z:
        dirs = {str(q) for n in entries for q in Path(n).parents if str(q) != '.'}
        for d in sorted(dirs):
            z.mkdir(d+'/')
        for n,b in entries.items():
            zi = zipfile.ZipInfo(n)
            zi.external_attr = 0o100700 << 16
            z.writestr(zi,b)


class TestAcceptance(unittest.TestCase):
    def test_links(self):
        files, dirs = {'bin/dash'}, {'bin','lib'}
        ok = LINK+'../bin/sh←lib/shell\n'+a.PREFIX+'/bin/dash←bin/shell'
        self.assertEqual(len(a.link_map(ok, files, dirs)), 3)
        for bad in ['bad','x←bin/sh','sh←../bad','sh←/bin/x','sh←bin/dash','../../x←bin/x',
                    'x←bin/x','z←bin/y\ny←bin/z','/system/bin/sh←bin/x','missing←bin/x',
                    'absent/../dash←bin/z','dash←bin//z','dash←bin/z\\a','sh←bin/sh/z']:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                a.link_map(LINK+bad, files, dirs)

    def test_dpkg(self):
        a.metadata(GOOD_STATUS)
        for bad in [GOOD_STATUS.replace('-2','-1'), GOOD_STATUS.replace('aarch64','amd64'),
                    GOOD_STATUS.replace('installed','broken'), GOOD_STATUS+'\n'+GOOD_STATUS,
                    GOOD_STATUS.replace('termux-tools','other')]:
            with self.assertRaises(ValueError):
                a.metadata(bad)

    def test_elf(self):
        self.assertTrue(a.arch(HEAD,'bin/bash'))
        for data in [b'fake', HEAD[:20], HEAD.replace(b'\xb7', b'\x3e'),
                     HEAD.replace(b'\x02',b'\x01'), HEAD[:5]+b'\x02'+HEAD[6:]]:
            with self.assertRaises(ValueError):
                a.arch(data,'bin/bash')

    def test_configure_hook(self):
        for app in ('com.noir.terminal','com.termux'):
            work, = list(Path('noir/checks').glob('check-*/'+app))
            output = Path(mkdtemp(dir=work, prefix='makefile-'))
            command = (
                'set -eu; TERMUX_SCRIPTDIR=$PWD; TERMUX_PKG_BUILDDIR=$1; TERMUX_OUTPUT_DIR=$2; '
                'source packages/termux-tools/build.sh; '
                '[[ "$TERMUX_PKG_SRCURL" = "file://$PWD/noir/termux-tools-v1.45.0.tar.gz" ]]; '
                '[[ -f "${TERMUX_PKG_SRCURL#file://}" ]]; termux_step_post_configure'
            )
            p = subprocess.run(['bash','--noprofile','--norc','-c',command,'test',
                                work/'templates',output],capture_output=True)
            self.assertEqual(p.returncode == 0, app == a.APP, p.stderr)
            proof = output/'noir-tools.Makefile'
            self.assertEqual(proof.exists(), app == a.APP)
            if proof.exists():
                self.assertEqual(proof.read_bytes(), (work/'templates/scripts/Makefile').read_bytes())

    def test_archives(self):
        work, = list(Path('noir/checks').glob('check-*/com.noir.terminal'))
        fake = model(work)
        fixture = Path(mkdtemp(dir=work, prefix='fixtures-'))
        deb = fixture/'synthetic-deb.fixture'
        zip_path = fixture/'synthetic-zip.fixture'
        fields = GOOD_STATUS.split('Status:')[0]+'Maintainer: NOIR\nDescription: Synthetic fixture\n'
        control = {'control':fields.encode(), 'preinst':fake[a.checks.PRE]}
        content = {a.PREFIX[1:]+'/'+n:v for n,v in fake.items() if n != a.checks.PRE}
        with deb.open('xb') as f:
            f.write(archive({'debian-binary':b'2.0\n','control.tar.gz':tar(control),'data.tar.gz':tar(content)}))
        print('SYNTHETIC TEST ONLY', flush=True)
        payload, links = a.deb(deb)
        self.assertEqual(fake, payload)
        sample_zip(zip_path, fake)
        a.candidate(zip_path, payload, links)
        with self.assertRaisesRegex(ValueError,'различается'):
            a.candidate(zip_path, {**payload, 'bin/login':b'invalid'}, links)


if __name__ == '__main__':
    unittest.main(verbosity=2)
