"""Install disposable build/test dependencies with a verified JSON replacement.

Never run against a live service process. The excluded native engine is removed,
not hidden from vulnerability scanning. All installed packages remain auditable.
"""
from pathlib import Path
import importlib.metadata
import subprocess
import sys

UV_VERSION = '0.13.14'
ROOT = Path(__file__).resolve().parents[1]


def main(arguments=None):
    arguments = sys.argv[1:] if arguments is None else arguments
    excluded = ROOT/'requirements-excluded-native.txt'
    entries = [line.strip() for line in excluded.read_text(encoding='utf-8').splitlines()
               if line.strip() and not line.lstrip().startswith('#')]
    if entries != ['orjson']:
        raise RuntimeError('UNREVIEWED_DEPENDENCY_EXCLUSION')
    try:
        installed = importlib.metadata.version('uv')
    except importlib.metadata.PackageNotFoundError:
        installed = None
    if installed != UV_VERSION:
        subprocess.run([sys.executable, '-m', 'pip', '--isolated', 'install',
                        '--index-url', 'https://pypi.org/simple', 'uv==' + UV_VERSION], check=True)
    tool = [sys.executable, '-m', 'uv', '--no-config', 'pip']
    subprocess.run([*tool, 'uninstall', '--python', sys.executable, 'orjson'], check=True)
    subprocess.run([*tool, 'install', '--python', sys.executable,
                    '--default-index', 'https://pypi.org/simple', '--exclude', str(excluded),
                    *(arguments or ['-r', str(ROOT/'requirements.txt')])], check=True)
    # Fresh process: the official .pth compatibility package must take effect.
    subprocess.run([sys.executable, str(ROOT/'scripts/verify_json_backend.py')], check=True)


if __name__ == '__main__':
    main()
