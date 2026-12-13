"""Проверка структуры и порядка шагов в подготовленном YAML без сети."""
import json
from pathlib import Path
import re
import subprocess

root = Path(__file__).resolve().parents[1]
file = root/'.github/workflows/noir_bootstrap_stage_3.yml'


def check(ok, where):
    if not ok:
        raise ValueError(where)


def main():
    perl = ('my $doc=CPAN::Meta::YAML->read($ARGV[0]) or die CPAN::Meta::YAML->errstr;'
            'die unless @$doc==1; print encode_json($doc->[0]);')
    data = json.loads(subprocess.check_output(['perl','-MCPAN::Meta::YAML','-MJSON::PP','-e',perl,file]))
    check(list(data['on']) == ['workflow_dispatch'], 'Запуск')
    inp = data['on']['workflow_dispatch']['inputs']['build_bootstrap']
    check(inp['type'] == 'boolean' and inp['default'] == 'false', 'Переключатель')
    check(data['permissions'] == {'contents':'read'}, 'Права')
    check(list(data['jobs']) == ['arm64'], 'Изоляция')
    job = data['jobs']['arm64']
    check(job['runs-on'] == 'ubuntu-24.04' and int(job['timeout-minutes']) == 360, 'Runner')
    steps = job['steps']
    check([s['name'] for s in steps] == ['Start','Checkout verification kit','Verify kit',
          'Checkout clean package tree','Verify sources and patches','Build termux-tools and dependencies',
          'Verify deb','Build bootstrap','Verify candidate','Upload verified candidate',
          'Record status','Upload logs'], 'Порядок')
    for s in steps:
        check(('uses' in s) != ('run' in s) and 'continue-on-error' not in s, s['name'])
        if 'run' in s:
            subprocess.run(['bash','-n','-c',re.sub(r'\$\{\{[^}]+\}\}', 'success', s['run'])],check=True)
        else:
            check(re.fullmatch(r'actions/(checkout|upload-artifact)@[a-f0-9]{40}', s['uses']), 'SHA action')
    for n, folder in [(1,'kit'),(3,'packages')]:
        config = steps[n]['with']
        check(config['path'] == folder and config['persist-credentials'] == 'false', 'Checkout')
    check(steps[3]['with']['ref'] == '983a24a5a4c99d1626bbccf29dd86ab4cd804405'
          and steps[3]['with']['repository'] == 'termux/termux-packages', 'База')
    for n, name in enumerate(('prepare','tools','deb','bootstrap','verify'),4):
        check(steps[n]['run'] == 'bash kit/noir-ci/phase.sh '+name, name)
    check(all('if' not in s for s in steps[:5]), 'Проверка обязательна')
    check(all(s['if'] == 'inputs.build_bootstrap' for s in steps[5:9]), 'Защита сборки')
    check(steps[9]['if'] == 'success() && inputs.build_bootstrap', 'Публикация кандидата')
    check(steps[10]['if'] == steps[11]['if'] == 'always()', 'Журнал при ошибке')
    for n,path in [(9,'candidate/'),(11,'logs/')]:
        config = steps[n]['with']
        check(config['path'] == path and config['if-no-files-found'] == 'error'
              and int(config['retention-days']) == 7, 'Артефакты')
    check(steps[9]['with']['name'] != steps[11]['with']['name'], 'Имена')
    for f in (root/'noir-ci').glob('*.sh'):
        subprocess.run(['bash','-n',f],check=True)
    for f in (root/'noir-ci').glob('*.py'):
        compile(f.read_bytes(), str(f), 'exec')
    print('YAML OK, 12 steps, manual only, 5 phases, Bash and Python OK')


if __name__ == '__main__':
    main()
