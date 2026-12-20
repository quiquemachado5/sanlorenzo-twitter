"""Regenerar y comprobar publicaciones completas con sockets y procesos bloqueados.

La reserva original no se modifica. En GitHub Actions se ejecuta además dentro
de un espacio de red aislado de Linux mediante unshare --net.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import socket
import sys
import tempfile
from zoneinfo import ZoneInfo

ROOT = Path(__file__).parent


class NetworkBlocked(RuntimeError):
    pass


class NetworkGuard:
    """Block audited network operations, including attempts to use subprocesses."""
    def __init__(self):
        self.active = False
        self.attempts = []

    def _audit(self, event, args):
        if self.active and (event.startswith(('socket.connect', 'socket.get', 'socket.send'))
                            or event in ('subprocess.Popen', 'os.system', 'os.posix_spawn')):
            self.attempts.append(event)
            raise NetworkBlocked('Operación no permitida durante la prueba sin red: ' + event)

    def __enter__(self):
        sys.addaudithook(self._audit)
        self.active = True
        # Demonstrate that this interpreter really enforces the audit hook.
        try:
            socket.getaddrinfo('localhost', 9)
        except NetworkBlocked:
            self.attempts.clear()
        else:
            self.active = False
            raise RuntimeError('No se pudo bloquear la resolución de red')
        return self

    def __exit__(self, *exc):
        self.active = False


def namespace_isolated(parent_namespace=None):
    try:
        current=os.readlink('/proc/self/ns/net')
        # A non-root runner may not inspect PID 1's namespace. The workflow
        # records its own namespace before unshare, then passes that identity.
        original=parent_namespace if parent_namespace is not None else os.readlink('/proc/1/ns/net')
        return bool(re.fullmatch(r'net:\[\d+\]',original) and current!=original)
    except OSError:
        return False


def _copy_reserve(source, destination):
    """Copy only the bounded data directories needed to reproduce a plan."""
    source, destination = Path(source), Path(destination)
    if source.is_symlink():
        raise ValueError('La reserva no puede ser un enlace simbólico')
    total = 0
    candidates = [source / name for name in ('evangelios.json', 'evangelios.json.bak',
                                            'publicaciones.json', 'publicaciones.json.bak')]
    for directory in ('biblia', 'imagenes'):
        path = source / directory
        if path.is_symlink():
            raise ValueError('La caché no puede ser un enlace simbólico')
        if path.exists():
            candidates.extend(path.iterdir())
    for path in candidates:
        if path.is_symlink():
            raise ValueError('Archivo de caché enlazado')
        if not path.exists():
            continue
        if not path.is_file() or path.suffix not in ('.json', '.bak', '.jpg'):
            continue
        size = path.stat().st_size
        total += size
        if size > 16_000_000 or total > 70_000_000:
            raise ValueError('Reserva local superior al límite de la prueba')
        target = destination / path.relative_to(source)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
    return total


def verify(start, horizon, out, *, reserve=ROOT / 'reserva', require_netns=False,parent_namespace=None):
    if not 1 <= horizon <= 31:
        raise ValueError('El horizonte debe estar entre 1 y 31 días')
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    report = {'start': start.isoformat(), 'horizon': horizon, 'complete': False,
              'socket_guard': False, 'network_namespace_isolated': namespace_isolated(parent_namespace),
              'network_attempts': [], 'published': False}
    guard = NetworkGuard()
    try:
        if require_netns and not report['network_namespace_isolated']:
            raise RuntimeError('No se ha aplicado el aislamiento de red de Linux')
        with guard, tempfile.TemporaryDirectory(prefix='sanlorenzo-offline-') as temporary:
            report['socket_guard'] = True
            copied = Path(temporary) / 'reserva'
            report['copied_bytes'] = _copy_reserve(reserve, copied)
            # Imports occur after isolation, so module initialization cannot
            # silently contact any provider either.
            from preparar_publicaciones import build as prepare, weighted_length
            from simular import build as simulate
            _, missing_texts = prepare(start, horizon, offline=True,
                                       store=copied / 'publicaciones.json', cache=copied / 'biblia',
                                       refs_path=copied / 'evangelios.json')
            missing_images = simulate(start, horizon, out, offline=True,
                                      refs_path=copied / 'evangelios.json',
                                      posts_path=copied / 'publicaciones.json',
                                      bible_cache=copied / 'biblia', image_cache=copied / 'imagenes')
            report['missing'] = sorted(set(missing_texts + missing_images))
            plan = json.loads((out / 'plan.json').read_text(encoding='utf-8'))
            gospels = [row for row in plan if row.get('id', '').startswith('evangelio-')]
            expected = {(start + dt.timedelta(days=i)).isoformat() for i in range(horizon)}
            if len(gospels) != horizon or {r['fecha'] for r in gospels} != expected or report['missing']:
                raise ValueError('La reserva no produce un Evangelio completo para cada día solicitado')
            for row in gospels:
                name = row.get('image_file', '')
                if not name or Path(name).name != name:
                    raise ValueError('Ruta de imagen no válida en el plan')
                actual_hash = hashlib.sha256((out / name).read_bytes()).hexdigest()
                if row.get('image_sha256') != actual_hash or weighted_length(row['texto']) > 280:
                    raise ValueError('Imagen o longitud del texto no íntegra')
            if guard.attempts:
                raise RuntimeError('Se intentó usar red o un proceso externo en la regeneración')
            report.update(complete=True, gospels_ready=len(gospels), posts_total=len(plan))
    except Exception as exc:
        report['error'] = f'{type(exc).__name__}: {exc}'
    finally:
        report['network_attempts'] = list(guard.attempts)
        (out / 'prueba-offline.json').write_text(
            json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--start', type=dt.date.fromisoformat,
                        default=dt.datetime.now(ZoneInfo('Europe/Madrid')).date())
    parser.add_argument('--horizon', type=int, default=31)
    parser.add_argument('--out', type=Path, default=Path('simulacion-offline'))
    parser.add_argument('--reserve', type=Path, default=ROOT / 'reserva')
    parser.add_argument('--require-netns', action='store_true')
    parser.add_argument('--parent-netns',help='Identidad de /proc/self/ns/net capturada antes de unshare')
    args = parser.parse_args()
    if not 1 <= args.horizon <= 31:
        parser.error('Horizonte inválido')
    report = verify(args.start, args.horizon, args.out, reserve=args.reserve, require_netns=args.require_netns,parent_namespace=args.parent_netns)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not report['complete']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
