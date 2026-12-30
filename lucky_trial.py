"""Create a temporary, source-checked Lucky variant without editing the car project."""
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from native import CACHE, LEGACY_PROJECT as PROJECT, ROOT

EXPECTED = {
    'image.c': '474683f3577c772947c09ce89176f108d78986accf5128fdc4188ff57acbc5ea',
    'camer.c': '7451647a23bf05a1835bc8e0aa5736e722d66a0fdaac789a8f471f5c180017b2',
}

def compatible(source):
    try:
        return all(sha256((source/name).read_text('utf-8-sig').encode()).hexdigest()==digest
                   for name,digest in EXPECTED.items())
    except (OSError,UnicodeError):
        return False

@contextmanager
def trial_source(source,repair=True):
    CACHE.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=CACHE) as tmp:
        dest=Path(tmp)
        for name in PROJECT:
            (dest/name).write_bytes((source/name).read_bytes())
        if not compatible(dest):
            raise ValueError('本机 C 源码已变化，请重新核对补线实验适配。')
        # The loop already bounds both coordinates. Preserve the original black-pixel pointer.
        camera=dest/'camer.c'
        camera.write_bytes(camera.read_bytes().replace(b'(uint8)get_ipm_pixel(y, x)',b'*PerImg_ip[y][x]'))
        if repair:
            camera.write_bytes(camera.read_bytes()+b"""
/* A dark sample and an out-of-view lookup must remain distinguishable. */
int lucky_in_view(int y,int x)
{
    return y>=0 && y<MT9V03X_H && x>=0 && x<MT9V03X_W && PerImg_ip[y][x]!=&blackPixel;
}
""")
            image=dest/'image.c'
            helper=(ROOT/'lucky_gap.c').read_bytes()+b'\n'+(ROOT/'lucky_ring.c').read_bytes()
            patch=image.read_bytes().replace(b'void image_process(void)',helper+b'\nvoid image_process(void)')
            image.write_bytes(patch.replace(b'get_mid_line();',b'get_mid_line();\n        if (!ring_side) repair_wide_gap();\n        ring_update();'))
        yield dest
