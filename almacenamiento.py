"""Small durable JSON stores with one validated recovery copy per file.

A missing store starts empty. A broken existing store never silently starts
empty: it is recovered from a valid sibling ``.bak`` or raises StoreError.
Only the previous valid revision is retained; temporary files are unique and
removed on failure. This does not replace the workflow's single-writer lock.
"""
import errno
import json
import os
from pathlib import Path
import tempfile
import warnings

MAX_BYTES = 16_000_000


class StoreError(ValueError):
    """The current store and its recovery copy cannot be trusted."""


def backup_path(path):
    path = Path(path)
    return path.with_name(path.name + '.bak')


def _pairs(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise StoreError('JSON con claves duplicadas')
        value[key] = item
    return value


def _constant(value):
    raise StoreError('Constante JSON no válida: ' + value)


def _decode(raw, validator=None):
    if len(raw) > MAX_BYTES:
        raise StoreError('Almacén JSON demasiado grande')
    try:
        data = json.loads(raw.decode('utf-8'), object_pairs_hook=_pairs,
                          parse_constant=_constant)
        if not isinstance(data, dict):
            raise StoreError('El almacén JSON debe ser un objeto')
        if validator is not None and not validator(data):
            raise StoreError('El almacén JSON no cumple su esquema')
        return data
    except (UnicodeError, json.JSONDecodeError, TypeError) as exc:
        raise StoreError('Almacén JSON ilegible') from exc


def _read(path, validator=None):
    with Path(path).open('rb') as stream:
        raw = stream.read(MAX_BYTES + 1)
    return _decode(raw, validator), raw


def _sync_directory(path):
    if not hasattr(os, 'O_DIRECTORY'):
        return
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        try:
            os.fsync(fd)
        except OSError as exc:
            if exc.errno not in (errno.EINVAL, errno.ENOTSUP):
                raise
    finally:
        os.close(fd)


def _atomic_bytes(path, raw):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='wb', dir=path.parent,
                prefix='.' + path.name + '.', suffix='.tmp', delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        _sync_directory(path.parent)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def read_json(path, validator=None):
    path = Path(path)
    backup = backup_path(path)
    try:
        return _read(path, validator)[0]
    except FileNotFoundError:
        if not backup.exists():
            return {}
    except StoreError:
        pass
    try:
        data, raw = _read(backup, validator)
    except (FileNotFoundError, StoreError) as exc:
        raise StoreError('Sin copia válida para recuperar ' + path.name) from exc
    _atomic_bytes(path, raw)
    warnings.warn('Almacén recuperado desde su respaldo: ' + path.name,
                  RuntimeWarning, stacklevel=2)
    return data


def _encode(data, validator=None):
    try:
        raw = (json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True,
                          allow_nan=False) + '\n').encode('utf-8')
    except (TypeError, ValueError) as exc:
        raise StoreError('Datos no serializables como JSON estricto') from exc
    _decode(raw, validator)
    return raw


def write_json(data, path, validator=None):
    path = Path(path)
    raw = _encode(data, validator)
    old_raw = None
    if path.exists() or backup_path(path).exists():
        # read_json repairs an interrupted/corrupt write before rotating backup.
        old = read_json(path, validator)
        old_raw = path.read_bytes()
        if old == data:
            if not backup_path(path).exists():
                _atomic_bytes(backup_path(path), old_raw)
            return
    if old_raw is not None:
        _atomic_bytes(backup_path(path), old_raw)
    _atomic_bytes(path, raw)
    if old_raw is None:
        _atomic_bytes(backup_path(path), raw)


def replace_from_verified_source(data, path, validator):
    """Repair reproducible cache data only after validating the full new object.

    For example a downloaded CC0 Bible chapter needs identity, chapter, licence
    and verse checks supplied by its caller. Do not use for accumulated stores
    such as the daily reserve: one partial download cannot replace that store.
    """
    if not callable(validator):
        raise StoreError('La reparación requiere un validador de la fuente')
    raw = _encode(data, validator)
    path = Path(path)
    try:
        write_json(data, path, validator)
    except StoreError:
        # Both durable copies contain the newly validated complete object. The
        # bad primary is left untouched until its atomic replacement succeeds.
        _atomic_bytes(backup_path(path), raw)
        _atomic_bytes(path, raw)
