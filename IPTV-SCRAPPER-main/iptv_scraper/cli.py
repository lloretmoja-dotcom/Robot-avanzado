"""Compilador global de canales TDT e IPTV en abierto.
Descarga listas públicas de todo el mundo, elimina duplicados,
verifica qué enlaces responden y exporta channels.m3u y channels.json.
"""

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

# Fuentes públicas globales (TDT España + Free-TV + iptv-org mundial)
DEFAULT_SOURCES = [
    # España (TDT en abierto)
    "https://www.tdtchannels.com/lists/tv.m3u8",
    # Free-TV internacional
    "https://raw.githubusercontent.com/Free-TV/IPTV/master/playlist.m3u8",
    # Todo el mundo (Europa, América, Latinoamérica, Países Árabes, Asia, África)
    "https://iptv-org.github.io/iptv/index.m3u",
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; IPTV-Bot/2.0)",
    "Accept": "*/*",
}


def fetch_text(url: str, timeout: int = 20) -> str:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def parse_m3u(content: str, source_url: str) -> list[dict]:
    channels = []
    lines = [line.strip() for line in content.splitlines() if line.strip()]
    current = None

    for line in lines:
        if line.startswith("#EXTINF"):
            name = line.split(",")[-1].strip() if "," in line else "Sin nombre"
            logo_m = re.search(r'tvg-logo="([^"]*)"', line)
            group_m = re.search(r'group-title="([^"]*)"', line)
            id_m = re.search(r'tvg-id="([^"]*)"', line)
            country_m = re.search(r'tvg-country="([^"]*)"', line)

            current = {
                "name": name,
                "id": id_m.group(1).strip() if id_m else "",
                "logo": logo_m.group(1).strip() if logo_m else "",
                "group": group_m.group(1).strip() if group_m else "General",
                "country": country_m.group(1).strip() if country_m else "",
                "source": source_url,
                "url": "",
            }
        elif line.startswith(("http://", "https://")) and current is not None:
            current["url"] = line
            channels.append(current)
            current = None

    return channels


def check_stream(channel: dict, timeout: int = 6) -> bool:
    url = channel["url"]
    for method in ("HEAD", "GET"):
        try:
            req = urllib.request.Request(url, headers=HEADERS, method=method)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if 200 <= resp.status < 400:
                    return True
        except Exception:
            if method == "GET":
                return False
    return False


def write_outputs(channels: list[dict], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)

    # Guardar JSON
    json_path = out_dir / "channels.json"
    json_path.write_text(
        json.dumps(channels, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # Guardar M3U
    m3u_lines = ["#EXTM3U"]
    for ch in channels:
        attrs = []
        if ch.get("id"):
            attrs.append(f'tvg-id="{ch["id"]}"')
        if ch.get("logo"):
            attrs.append(f'tvg-logo="{ch["logo"]}"')
        if ch.get("country"):
            attrs.append(f'tvg-country="{ch["country"]}"')
        group = ch.get("group") or "General"
        attrs.append(f'group-title="{group}"')
        attr_str = " ".join(attrs)
        m3u_lines.append(f'#EXTINF:-1 {attr_str},{ch["name"]}')
        m3u_lines.append(ch["url"])

    m3u_path = out_dir / "channels.m3u"
    m3u_path.write_text("\n".join(m3u_lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Compilador global de canales IPTV/TDT")
    parser.add_argument("--out", default="output", help="Carpeta de salida")
    parser.add_argument(
        "--skip-check",
        action="store_true",
        help="No comprobar si los enlaces están vivos (más rápido)",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=30,
        help="Número de comprobaciones simultáneas",
    )
    args = parser.parse_args()

    all_channels = []
    seen_urls = set()

    for src in DEFAULT_SOURCES:
        print(f"Descargando: {src}")
        try:
            text = fetch_text(src)
            parsed = parse_m3u(text, src)
            added = 0
            for ch in parsed:
                if ch["url"] not in seen_urls:
                    seen_urls.add(ch["url"])
                    all_channels.append(ch)
                    added += 1
            print(f"  -> {added} canales únicos añadidos")
        except Exception as e:
            print(f"  -> Error al leer {src}: {e}", file=sys.stderr)

    print(f"Total antes de comprobar: {len(all_channels)}")

    if args.skip_check:
        valid_channels = all_channels
    else:
        valid_channels = []
        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            futures = {
                executor.submit(check_stream, ch): ch for ch in all_channels
            }
            for future in as_completed(futures):
                ch = futures[future]
                try:
                    if future.result():
                        valid_channels.append(ch)
                except Exception:
                    pass
        print(f"Total canales activos verificados: {len(valid_channels)}")

    # Ordenar por grupo/país y nombre
    valid_channels.sort(key=lambda c: (c.get("group", "").lower(), c.get("name", "").lower()))

    out_dir = Path(args.out)
    write_outputs(valid_channels, out_dir)
    print(f"Guardado en: {out_dir}/channels.m3u y {out_dir}/channels.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
