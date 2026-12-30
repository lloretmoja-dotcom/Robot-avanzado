"""Compilador de canales: lee listas M3U, filtra, comprueba y exporta.

Solo lee las listas que se le indican (por defecto, listas públicas de
canales en abierto). No rastrea páginas ni servidores ajenos.
Usa únicamente la biblioteca estándar de Python.
"""

import argparse
import json
import re
import sys
import threading
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

DEFAULT_SOURCES = [
    "https://www.tdtchannels.com/lists/tv.m3u8",
    "https://raw.githubusercontent.com/Free-TV/IPTV/master/playlist.m3u8",
]
COUNTRY_SOURCE = "https://iptv-org.github.io/iptv/countries/{code}.m3u"
USER_AGENT = "VLC/3.0.20 LibVLC/3.0.20"
MAX_LIST_BYTES = 20 * 1024 * 1024
PER_HOST = 8
ADULT = re.compile(r"\b(xxx|adult|adultos|porn|nsfw)\b|\+18|18\+", re.IGNORECASE)
ATTR = re.compile(r'([\w-]+)="([^"]*)"')

_hosts = {}
_hosts_lock = threading.Lock()


def read_source(source, timeout=60):
    """Devuelve el texto de una lista (enlace http/https o archivo local)."""
    if source.startswith(("http://", "https://")):
        request = urllib.request.Request(source, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = response.read(MAX_LIST_BYTES + 1)
    else:
        data = Path(source).read_bytes()
    if len(data) > MAX_LIST_BYTES:
        raise ValueError("la lista pasa de 20 MB")
    return data.decode("utf-8", errors="replace")


def parse_m3u(text):
    channels, pending = [], None
    for raw in text.lstrip("\ufeff").splitlines():
        line = raw.strip()
        if line.upper().startswith("#EXTINF"):
            attrs = dict(ATTR.findall(line))
            # El nombre va tras la primera coma que no está entre comillas.
            rest = ATTR.sub("", line)
            pending = {
                "name": rest.split(",", 1)[1].strip() if "," in rest else "",
                "group": attrs.get("group-title", ""),
                "logo": attrs.get("tvg-logo", ""),
            }
        elif line and not line.startswith("#"):
            if pending and line.startswith(("http://", "https://")):
                channels.append({**pending, "name": pending["name"] or "Sin nombre", "url": line})
            pending = None
    return channels


def filter_channels(channels, search=None, group=None, allow_adult=False):
    result, seen = [], set()
    for channel in channels:
        if channel["url"] in seen:
            continue
        if not allow_adult and ADULT.search(f"{channel['name']} {channel['group']}"):
            continue
        if search and search.casefold() not in channel["name"].casefold():
            continue
        if group and group.casefold() not in channel["group"].casefold():
            continue
        seen.add(channel["url"])
        result.append(channel)
    return result


def _host_turn(url):
    host = urllib.parse.urlparse(url).netloc.lower()
    with _hosts_lock:
        return _hosts.setdefault(host, threading.Semaphore(PER_HOST))


def is_alive(url, timeout=8, depth=2):
    """True si el enlace entrega vídeo o una lista de vídeo con contenido."""
    try:
        with _host_turn(url):
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=timeout) as response:
                content_type = response.headers.get("Content-Type", "").lower()
                head = response.read(65536)
                final_url = response.geturl()
        text = head.decode("utf-8", errors="ignore").lstrip("\ufeff \r\n")
        if text.startswith("#EXTM3U"):
            lines = [l.strip() for l in text.splitlines() if l.strip()]
            entry = next((l for l in lines if not l.startswith("#")), None)
            if entry is None:
                return False
            if depth > 0 and any(l.startswith("#EXT-X-STREAM-INF") for l in lines):
                return is_alive(urllib.parse.urljoin(final_url, entry), timeout, depth - 1)
            return True
        if text.startswith("<") or "html" in content_type or "json" in content_type:
            return False
        return len(head) > 32
    except Exception:  # cualquier fallo de red o de enlace cuenta como caído
        return False


def validate(channels, workers=64, timeout=8):
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        results = pool.map(lambda c: is_alive(c["url"], timeout), channels)
        return [c for c, ok in zip(channels, results) if ok]


def export(channels, out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    lines = ["#EXTM3U"]
    for c in channels:
        logo = c["logo"].replace('"', "")
        group = c["group"].replace('"', "")
        lines.append(f'#EXTINF:-1 tvg-logo="{logo}" group-title="{group}",{c["name"]}')
        lines.append(c["url"])
    (out / "channels.m3u").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out / "channels.json").write_text(
        json.dumps(channels, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def build_parser():
    p = argparse.ArgumentParser(prog="iptv-scraper", description="Compila canales en abierto.")
    p.add_argument("--source", action="append", default=[], help="enlace o archivo M3U (repetible)")
    p.add_argument("--country", action="append", default=[], help="código de país, p. ej. es (repetible)")
    p.add_argument("--search", help="solo canales cuyo nombre contenga este texto")
    p.add_argument("--group", help="solo canales cuyo grupo contenga este texto")
    p.add_argument("--no-check", action="store_true", help="no comprobar si emiten")
    p.add_argument("--allow-adult", action="store_true", help="no quitar los canales para adultos")
    p.add_argument("--workers", type=int, default=64, help="comprobaciones a la vez")
    p.add_argument("--timeout", type=float, default=8, help="segundos de espera por canal")
    p.add_argument("--out", default="output", help="carpeta de salida")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    sources = list(args.source)
    sources += [COUNTRY_SOURCE.format(code=c.lower()) for c in args.country]
    sources = sources or DEFAULT_SOURCES

    channels = []
    for source in sources:
        try:
            found = parse_m3u(read_source(source))
        except Exception as error:  # una lista caída no detiene las demás
            print(f"No se pudo leer {source}: {error}", file=sys.stderr)
            continue
        print(f"{len(found):6d}  {source}")
        channels += found

    channels = filter_channels(channels, args.search, args.group, args.allow_adult)
    print(f"Tras filtrar: {len(channels)}")
    if not args.no_check:
        channels = validate(channels, args.workers, args.timeout)
        print(f"Funcionan: {len(channels)}")
    if not channels:
        print("Sin canales: se conserva la lista anterior.", file=sys.stderr)
        return 1
    export(channels, args.out)
    print(f"Guardado en {args.out}/channels.m3u y channels.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
