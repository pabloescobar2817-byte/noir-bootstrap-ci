"""Приёмка без установки .deb, распаковки на устройство и запуска содержимого."""
import hashlib
import io
import posixpath as posix
import re
import stat
import subprocess
import sys
import tarfile
import zipfile
from email.parser import Parser
from pathlib import Path

sys.path.insert(0, str(Path.cwd() / 'noir/tests'))
import check_paths as checks

APP = 'com.noir.terminal'
PREFIX = '/data/data/' + APP + '/files/usr'
VERSION = '1.46.0+really1.45.0-2'
OLD = 'a54c43a4a1982d636bb4152b95666e2302a9871e8c5795aee3e9f2deeb19e270'
CORE = {'bin/bash', 'bin/dash', 'bin/apt', 'bin/tar', 'bin/dpkg'}
OUT = Path('output')
PROOF = Path('../logs/termux-tools.sha256')


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def clean(name):
    require(name and not re.search(r'[\x00-\x1f\x7f\\]', name), 'Недопустимое имя')
    require(all(c not in ('', '.', '..') for c in name.split('/')), 'Небезопасный путь '+name)
    return name


def target(name, value):
    require(value and not re.search(r'[\x00-\x1f\x7f\\]', value), 'Пустая или неверная цель')
    require(posix.normpath(value) == value.removeprefix('./') and not value.startswith('//'),
            'Неоднозначный путь ссылки '+name)
    if value.startswith('/'):
        require(value.startswith(PREFIX + '/'), 'Чужой префикс ссылки '+name)
        value = value[len(PREFIX)+1:]
        require(not value.startswith('/'), 'Двойной разделитель')
    else:
        value = posix.join(posix.dirname(name), value)
    return clean(posix.normpath(value))


def link_map(raw, files, dirs):
    links = {}
    for line in raw.splitlines():
        parts = line.split('←')
        require(len(parts) == 2, 'Формат SYMLINKS.txt')
        name = clean(parts[1].removeprefix('./'))
        require(name not in files and name not in dirs and name not in links, 'Коллизия '+name)
        links[name] = target(name, parts[0])
    for name in files | dirs | links.keys():
        parent = posix.dirname(name)
        if parent:
            require(parent in dirs, 'Нет каталога для '+name)
    require(links.get('bin/sh') == 'bin/dash', 'Ожидалась ссылка sh на dash')
    for name in links:
        seen = set()
        cur = name
        while cur in links:
            require(cur not in seen and len(seen) < 40, 'Цикл или длинная цепочка '+name)
            seen.add(cur)
            cur = links[cur]
        require(cur != 'SYMLINKS.txt' and (cur in files or cur in dirs), 'Нет цели '+name)
    return links


def metadata(text):
    found = 0
    for block in re.split(r'\n\n+', text.strip()):
        fields = Parser().parsestr(block, headersonly=True)
        for key in ('Package','Architecture','Version','Status'):
            require(len(fields.get_all(key, [])) == 1, 'Неверное поле dpkg '+key)
        require(fields['Architecture'] in ('aarch64', 'all'), 'Чужая архитектура dpkg')
        if fields['Package'] == 'termux-tools':
            found += 1
            require(fields['Version'] == VERSION and fields['Architecture'] == 'aarch64'
                    and fields['Status'] == 'install ok installed', 'Версия или статус termux-tools')
    require(found == 1, 'Нужна ровно одна запись termux-tools')


def arch(raw, name):
    if raw.startswith(b'\x7fELF'):
        require(len(raw) >= 64 and raw[4:7] == b'\x02\x01\x01'
                and raw[18:20] == b'\xb7\x00', 'Неверный ELF64 LE AArch64 '+name)
        return True
    require(name not in CORE, 'Ожидался ELF '+name)
    return False


def deb(path):
    for key, expected in [('Package','termux-tools'), ('Version',VERSION), ('Architecture','aarch64')]:
        value = subprocess.check_output(['dpkg-deb', '-f', path, key], text=True).strip()
        require(value == expected, 'Неверное поле .deb '+key)
    payload, links = {}, {}
    root = PREFIX.lstrip('/') + '/'
    for control, flag in [(False, '--fsys-tarfile'), (True, '--ctrl-tarfile')]:
        raw = subprocess.check_output(['dpkg-deb', flag, path])
        seen = set()
        with tarfile.open(fileobj=io.BytesIO(raw), mode='r:') as tar:
            for item in tar:
                if item.isdir() and item.name in ('.','./'):
                    continue
                key = clean(item.name.removeprefix('./'))
                require(key not in seen, 'Повтор в .deb '+key)
                seen.add(key)
                if item.isdir():
                    require(control or key.startswith(root) or root.startswith(key+'/'), 'Каталог .deb '+key)
                    continue
                require(control or key.startswith(root), 'Чужой путь .deb '+key)
                name = key if control else key[len(root):]
                if not control and item.issym():
                    links[name] = target(name, item.linkname)
                    continue
                require(item.isfile(), 'Тип записи .deb '+key)
                data = tar.extractfile(item).read()
                require(b'/data/data/com.termux/' not in data and b'/data/user/0/com.termux/' not in data,
                        'Старый путь .deb '+key)
                arch(data, name)
                if control:
                    if name != 'preinst':
                        continue
                    name = checks.PRE
                if name.startswith('bin/'):
                    require(item.mode & 0o100, 'Нет права исполнения .deb '+name)
                require(name not in payload, 'Повтор файла '+name)
                payload[name] = data
    text = {n:payload[n].decode() for n in checks.REQUIRED if n in payload}
    issues = checks.check(text, APP)
    require(not issues, '\n'.join(issues))
    print('DEB OK', VERSION, 'aarch64', len(payload), 'files', len(links), 'links')
    return payload, links


def structure(z):
    files, dirs = set(), set()
    count = 0
    for info in z.infolist():
        name = clean(info.filename.removesuffix('/'))
        require(info.orig_filename == info.filename and name not in files and name not in dirs,
                'Повтор или обрезанное имя '+name)
        mode = info.external_attr >> 16
        if info.is_dir():
            require(stat.S_ISDIR(mode), 'Тип каталога '+name)
            dirs.add(name)
        else:
            require(stat.S_ISREG(mode), 'Тип файла '+name)
            files.add(name)
            with z.open(info) as f:
                head = f.read(64)
            count += int(arch(head, name))
            if name in CORE or name in checks.REQUIRED and name.startswith('bin/'):
                require(mode & 0o100, 'Нет права исполнения ZIP '+name)
    require(CORE <= files and count >= len(CORE), 'Нет основных программ AArch64')
    links = link_map(z.read('SYMLINKS.txt').decode(), files, dirs)
    print('ZIP STRUCTURE OK', len(files), 'files', len(dirs), 'dirs', count, 'ELF', len(links), 'links')
    return links


def candidate(path, payload, expected_links):
    require(digest(path) != OLD, 'Получен действующий Bootstrap')
    issues = checks.from_zip(path, APP)
    require(not issues, '\n'.join(issues))
    with zipfile.ZipFile(path) as z:
        links = structure(z)
        metadata(z.read('var/lib/dpkg/status').decode())
        for name, value in payload.items():
            require(z.read(name) == value, 'Содержимое .deb и ZIP различается '+name)
        for name, expected in expected_links.items():
            require(links.get(name) == expected, 'Ссылка .deb и ZIP различается '+name)
    print('ZIP OK', VERSION, digest(path))


def main(mode):
    matches = list(OUT.glob('termux-tools_*.deb'))
    require(len(matches) == 1, 'Нужен один пакет termux-tools')
    path = matches[0]
    require(path.name == 'termux-tools_'+VERSION+'_aarch64.deb' and not path.is_symlink(),
            'Неверное имя .deb')
    proof = digest(path)+'  '+str(path)+'\n'
    if mode == 'verify':
        require(PROOF.read_text() == proof, 'Пакет изменился при сборке')
    issues = checks.check_makefile(OUT/'noir-tools.Makefile', APP)
    require(not issues, '\n'.join(issues))
    payload, links = deb(path)
    if mode == 'deb':
        with PROOF.open('x') as out:
            out.write(proof)
    else:
        zip_path = OUT/'bootstrap-aarch64.zip'
        require(zip_path.is_file() and not zip_path.is_symlink(), 'Нет обычного ZIP')
        candidate(zip_path, payload, links)


if __name__ == '__main__':
    require(sys.argv[1:] in (['deb'], ['verify']), 'deb или verify')
    main(sys.argv[1])
