"""User exports live outside the installation. Only open known folders."""
import os
import re
from pathlib import Path

from native import ROOT


def data_root():
    override = os.environ.get('CARLAB_DATA')
    if override:
        path = Path(override)
        if not path.is_absolute():
            raise ValueError('CARLAB_DATA 需使用绝对路径')
        return path
    return Path('D:/codex/CarLab') if os.name == 'nt' else ROOT


def newest(directory):
    # A batch parent or interrupted export is not a single saved run.
    try:
        for p in sorted(directory.iterdir(), reverse=True):
            if (re.fullmatch(r'[0-9]{8}-[0-9]{6}-[0-9]{6}', p.name)
                    and all((p/f).is_file() for f in ('run.json','frames.csv','focus.json'))
                    and p.resolve().parent == directory.resolve()):
                return p
    except OSError:
        pass
    return None


class Locations:
    def __init__(self, data, previous):
        self.runs = data/'runs'
        self.exports = data/'exports'
        self.legacy = previous/'runs'
        self.latest = newest(self.runs)
        if self.legacy != self.runs and self.latest is None:
            self.latest = newest(self.legacy)

    def info(self):
        return dict(path=str(self.latest or self.runs), runs=str(self.runs),
                    legacy=str(self.legacy) if self.legacy != self.runs and self.legacy.is_dir() else None,
                    saved=self.latest is not None,
                    can_rebuild=bool(self.latest and self.latest.parent==self.runs and
                                     not any((self.latest/n).exists() for n in ('raw.mp4','overlay.mp4'))))

    def open(self, target):
        # No path, command or filename is supplied by the browser.
        if target == 'latest':
            path = self.latest or self.runs
        elif target == 'runs':
            path = self.runs
        elif target == 'legacy' and self.legacy != self.runs:
            path = self.legacy
        else:
            raise ValueError('未知的记录目录')
        if path == self.runs:
            path.mkdir(parents=True, exist_ok=True)
        if not path.is_dir():
            raise ValueError('目录已移动或不存在，请查看全部记录')
        resolved = path.resolve(strict=True)
        if path == self.latest and resolved.parent != path.parent.resolve():
            raise ValueError('记录目录指向了其他位置')
        if os.name != 'nt':
            raise ValueError('请复制路径后打开文件夹')
        os.startfile(str(resolved), 'open')
        return dict(path=str(path))
