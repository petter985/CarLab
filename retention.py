"""Rotate only complete, unmodified-layout single runs. No permanent-delete fallback."""
import ctypes
import json
import os
import re
import stat
import uuid
from pathlib import Path

KEEP=5
CORE={'run.json','frames.csv','focus.json'}
KNOWN=CORE | {'splits.csv','raw.mp4','overlay.mp4'}


def ordinary(path):
    s=path.lstat()
    return not (stat.S_ISLNK(s.st_mode) or getattr(s,'st_file_attributes',0)&0x400)


def single(root,p):
    try:
        if not re.fullmatch(r'[0-9]{8}-[0-9]{6}-[0-9]{6}',p.name):
            return False
        if not ordinary(root) or not ordinary(p) or not p.is_dir() or p.resolve(strict=True).parent!=root.resolve(strict=True):
            return False
        files=list(p.iterdir())
        names={f.name for f in files}
        if not CORE<=names or not all(ordinary(f) and f.is_file() and
                (f.name in KNOWN or re.fullmatch(r'[0-9]{5}_(raw|overlay)\.png',f.name)) for f in files):
            return False
        if ('raw.mp4' in names)!=('overlay.mp4' in names):
            return False
        if any((p/n).stat().st_size==0 for n in CORE):
            return False
        info=json.loads((p/'run.json').read_text('utf8'))
        summary=info['summary']
        return isinstance(info['params'],dict) and 'course' in info and summary['frames']>0 and bool(summary['version'])
    except (OSError,KeyError,ValueError,TypeError):
        return False


def pending(locations):
    found=[]
    for root in {locations.runs,locations.legacy}:
        if root.is_dir():
            found.extend(p for p in root.iterdir() if single(root,p))
    found.sort(key=lambda p:(p.name,p==locations.latest),reverse=True)
    return [p for p in found[KEEP:] if p!=locations.latest]


def recycle_directory(path):
    """Use Windows Shell IFileOperation, local fixed disk only. No command interpreter."""
    if os.name!='nt':
        raise OSError('该平台不支持 Windows 回收站')
    c=ctypes
    ptr=c.c_void_p
    ole=c.OleDLL('ole32')
    shell=c.OleDLL('shell32')
    if c.windll.kernel32.GetDriveTypeW(c.c_wchar_p(path.anchor))!=3:
        raise OSError('仅清理本地固定磁盘')
    class Bin(c.Structure):
        _fields_=[('size',c.c_uint),('bytes',c.c_longlong),('items',c.c_longlong)]
    info=Bin()
    info.size=c.sizeof(info)
    # A restricted process unable to access this volume's bin must not delete.
    shell.SHQueryRecycleBinW(c.c_wchar_p(path.anchor),c.byref(info))
    def guid(value):
        return c.create_string_buffer(uuid.UUID(value).bytes_le)
    def invoke(obj,slot,types,*args):
        table=c.cast(obj,c.POINTER(c.POINTER(ptr))).contents
        call=c.WINFUNCTYPE(c.c_long,ptr,*types)(table[slot])
        result=call(obj,*args)
        if result<0:
            raise OSError(f'回收站操作失败 0x{result&0xffffffff:08X}')
    operation=ptr()
    item=ptr()
    ole.CoInitializeEx(None,2)
    try:
        ole.CoCreateInstance(guid('3ad05575-8857-4850-9277-11b85bdb8e09'),None,1,
                             guid('947aab5f-0a5c-4c13-b4d6-4bf7836fc9f8'),c.byref(operation))
        shell.SHCreateItemFromParsingName(c.c_wchar_p(str(path)),None,
                guid('43826d1e-e718-42ee-bc55-a1e261c37bfe'),c.byref(item))
        # Request recycling explicitly. Keep the shell warning for irreversible operations.
        recycle_only=0x00080000
        allow_undo=0x0040
        warn_permanent=0x4000
        invoke(operation,5,[c.c_uint],recycle_only|allow_undo|warn_permanent|0x0414)
        invoke(operation,18,[ptr,ptr],item,None)
        invoke(operation,21,[])
        aborted=c.c_int()
        invoke(operation,22,[ptr],c.byref(aborted))
        if aborted.value or path.exists():
            raise OSError('回收站未接收该目录')
    finally:
        for obj in (item,operation):
            if obj:invoke(obj,2,[])
        c.windll.ole32.CoUninitialize()


def rotate(locations):
    moved=0
    try:
        for path in pending(locations):
            root=path.parent
            if root not in (locations.runs,locations.legacy) or not single(root,path):
                continue
            target=path.resolve(strict=True)
            if target.parent!=root.resolve(strict=True) or target.name!=path.name:
                continue
            recycle_directory(target)
            moved+=1
    except Exception as e:
        return dict(recycled=moved,cleanup_error=str(e))
    return dict(recycled=moved)
