import os
import re
import struct
import zlib
from pathlib import Path

from fastapi import FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

TILES_DIR = Path(os.getenv("TILES_DIR", "/data/tiles"))
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")
LAYER_RE = re.compile(r"^[a-z0-9_-]+$")
CACHE = "public, max-age=86400"

app = FastAPI(title="GeoThree tiles")
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_methods=["GET"])


def transparent_png(size: int = 256) -> bytes:
    """Прозрачный PNG size x size, отдаётся вместо отсутствующих тайлов."""
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)  # RGBA
    raw = b"".join(b"\x00" + b"\x00" * size * 4 for _ in range(size))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


EMPTY_TILE = transparent_png()


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/layers")
def layers():
    result = []
    for layer_dir in sorted(p for p in TILES_DIR.iterdir() if p.is_dir()):
        zooms = sorted(int(z.name) for z in layer_dir.iterdir() if z.name.isdigit())
        result.append({
            "id": layer_dir.name,
            "minZoom": zooms[0] if zooms else None,
            "maxZoom": zooms[-1] if zooms else None,
            "url": f"/tiles/{layer_dir.name}/{{z}}/{{x}}/{{y}}.png",
        })
    return result


@app.get("/tiles/{layer}/{z}/{x}/{y}.png")
def tile(layer: str, z: int, x: int, y: int):
    if not LAYER_RE.match(layer) or not (TILES_DIR / layer).is_dir():
        raise HTTPException(404, "Layer not found")
    if z < 0 or not (0 <= x < 2**z and 0 <= y < 2**z):
        raise HTTPException(400, "Tile out of range")

    path = TILES_DIR / layer / str(z) / str(x) / f"{y}.png"
    if not path.is_file():
        return Response(EMPTY_TILE, media_type="image/png", headers={"Cache-Control": CACHE})
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": CACHE})