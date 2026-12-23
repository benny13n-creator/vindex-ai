"""Repair bootstrap tooling only in an explicitly selected disposable LAB venv.

Does not install application deps; continue with scripts/install_dependencies.py.
No global interpreter, production configuration or audit policy changes.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import importlib.metadata as metadata


def admit(expected):
    actual = Path(sys.prefix).resolve()
    if sys.prefix == sys.base_prefix or actual != Path(expected).resolve():
        raise ValueError('EXPLICIT_DISPOSABLE_VENV_REQUIRED')
    if not (actual / 'pyvenv.cfg').is_file():
        raise ValueError('VENV_DESCRIPTOR_REQUIRED')
    return actual


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--disposable-venv', required=True)
    args = parser.parse_args()
    admit(args.disposable_venv)
    import certifi
    subprocess.run([sys.executable, '-m', 'pip', '--isolated', 'install',
                    '--index-url', 'https://pypi.org/simple', '--cert', certifi.where(),
                    '--only-binary=:all:', '--require-hashes', '--no-deps',
                    '-r', str(Path(__file__).with_name('bootstrap-requirements.txt'))], check=True)
    print(json.dumps({'python': sys.version, 'prefix': sys.prefix,
                      'setuptools': metadata.version('setuptools'),
                      'boundary': 'DISPOSABLE_BOOTSTRAP_ONLY_NOT_SECURITY_PASS'}))


if __name__ == '__main__':
    main()
