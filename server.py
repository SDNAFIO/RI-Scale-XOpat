from __future__ import annotations

import base64
import os
import re
import socket
import zlib
import logging

from flask import (
    Flask, abort, make_response, render_template,
    request, jsonify, send_file, redirect,
)
from io import BytesIO
from unicodedata import normalize

import numpy as np
from PIL import Image, ImageCms
from flask_cors import CORS

from openslide import open_slide
from openslide.deepzoom import DeepZoomGenerator

logger = logging.getLogger(__name__)

# ── ICC / colour management ──────────────────────────────────────────────────
# Optimised sRGB v2 profile (CC0-1.0)
# https://github.com/saucecontrol/Compact-ICC-Profiles/blob/bdd84663/profiles/sRGB-v2-micro.icc
SRGB_PROFILE_BYTES = zlib.decompress(
    base64.b64decode(
        'eNpjYGA8kZOcW8wkwMCQm1dSFOTupBARGaXA/oiBmUGEgZOBj0E2Mbm4wDfYLYQBCIoT'
        'y4uTS4pyGFDAt2sMjCD6sm5GYl7K3IkMtg4NG2wdSnQa5y1V6mPADzhTUouTgfQHII5P'
        'LigqYWBg5AGyecpLCkBsCSBbpAjoKCBbB8ROh7AdQOwkCDsErCYkyBnIzgCyE9KR2ElI'
        'bKhdIMBaCvQsskNKUitKQLSzswEDKAwgop9DwH5jFDuJEMtfwMBg8YmBgbkfIZY0jYFh'
        'eycDg8QthJgKUB1/KwPDtiPJpUVlUGu0gLiG4QfjHKZS5maWk2x+HEJcEjxJfF8Ez4t8'
        'k8iS0VNwVlmjmaVXZ/zacrP9NbdwX7OQshjxFNmcttKwut4OnUlmc1Yv79l0e9/MU8ev'
        'pz4p//jz/38AR4Nk5Q=='
    )
)
SRGB_PROFILE = ImageCms.getOpenProfile(BytesIO(SRGB_PROFILE_BYTES))

# ── Data root ────────────────────────────────────────────────────────────────
BROWSE_ROOT = os.environ.get('DATA_DIR') or os.environ.get('DATA') or '/data'

WSI_EXTENSIONS = {'.svs', '.tif', '.tiff', '.dicom', '.ndpi', '.mrxs', '.vms', '.scn', '.bif'}
IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png'}
ALL_BROWSE_EXTENSIONS = WSI_EXTENSIONS | IMAGE_EXTENSIONS


def create_app(config=None):
    app = Flask(__name__)
    CORS(app)
    app.config.from_mapping(
        DEEPZOOM_FORMAT='jpeg',
        DEEPZOOM_TILE_SIZE=254,
        DEEPZOOM_OVERLAP=1,
        DEEPZOOM_LIMIT_BOUNDS=True,
        DEEPZOOM_TILE_QUALITY=75,
        XOPAT_URL='http://localhost:9000',
    )
    if config is not None:
        app.config.from_mapping(config)

    app.deepzoom_opts = {
        'tile_size': app.config['DEEPZOOM_TILE_SIZE'],
        'overlap': app.config['DEEPZOOM_OVERLAP'],
        'limit_bounds': app.config['DEEPZOOM_LIMIT_BOUNDS'],
    }

    # Slide registries (populated lazily when files are opened)
    app.openslides = {}   # slug → openslide handle
    app.slides = {}       # slug → DeepZoomGenerator
    app.slide_props = {}  # slug → openslide properties

    # ── Port-forwarding banner ────────────────────────────────────────────
    hostname = socket.gethostname()
    fwd_cmd = (
        f"lsof -ti:9000 -ti:60005 -ti:7000 | xargs kill -9 2>/dev/null; "
        f"ssh -N "
        f"-L 9000:localhost:9000 "
        f"-L 60005:localhost:60005 "
        f"-L 7000:localhost:7000 "
        f"{hostname}"
    )
    print(
        "\n"
        "╔══════════════════════════════════════════════════════════════════╗\n"
        "║  Run this on your LOCAL machine to forward all viewer ports:   ║\n"
        "╚══════════════════════════════════════════════════════════════════╝\n"
        f"\n  {fwd_cmd}\n\n"
        f"  Browsing: {BROWSE_ROOT}\n"
        f"  Tile server: http://localhost:60005\n"
        f"  xOpat:       {app.config['XOPAT_URL']}\n"
    )

    # ── Helpers ───────────────────────────────────────────────────────────

    def _path_to_slug(file_path: str) -> str:
        """Derive a unique, URL-safe slug from an absolute file path."""
        rel = os.path.relpath(
            os.path.realpath(file_path),
            os.path.realpath(BROWSE_ROOT),
        )
        stem = os.path.splitext(rel)[0]
        slug = stem.replace(os.sep, '--')
        slug = re.sub(r'[^a-zA-Z0-9_.\-]', '-', slug)
        return slug

    # ── Core routes ───────────────────────────────────────────────────────

    @app.route('/')
    def index():
        return redirect('/slides')

    @app.route('/slides')
    def slide_browser():
        resp = make_response(render_template(
            'index.html',
            xopat_url=app.config['XOPAT_URL'],
            browse_root=BROWSE_ROOT,
        ))
        resp.headers['Cache-Control'] = 'no-store'
        return resp

    # ── Slide management APIs ─────────────────────────────────────────────

    @app.route('/api/load_path', methods=['POST'])
    def load_path():
        """Load a WSI by absolute file path; return its xOpat viewer URL."""
        data = request.get_json(silent=True)
        if not data or 'path' not in data:
            return jsonify({'error': 'Request body must contain a "path" field.'}), 400

        file_path = data['path'].strip()
        real_path = os.path.realpath(file_path)

        if not real_path.startswith(os.path.realpath(BROWSE_ROOT)):
            return jsonify({'error': 'Access denied.'}), 403
        if not os.path.isfile(real_path):
            return jsonify({'error': 'File not found.'}), 404

        ext = os.path.splitext(real_path)[1].lower()
        if ext not in WSI_EXTENSIONS:
            return jsonify({'error': 'Not a supported WSI format.'}), 400

        slug = _path_to_slug(real_path)

        if slug not in app.slides:
            try:
                logger.info("Opening slide: %s", real_path)
                osl = open_slide(real_path)
                app.openslides[slug] = osl
                app.slides[slug] = DeepZoomGenerator(osl, **app.deepzoom_opts)
                app.slide_props[slug] = osl.properties
            except Exception as e:
                logger.exception("Failed to open %s", real_path)
                return jsonify({'error': f'Failed to open slide: {e}'}), 500

        xopat_url = app.config['XOPAT_URL']
        return jsonify({
            'success': True,
            'id': slug,
            'url': f'{xopat_url}/?slides={slug}',
        })

    @app.route('/api/loaded', methods=['GET'])
    def loaded_slides():
        return jsonify({'slides': sorted(app.slides.keys())})

    @app.route('/api/unload', methods=['POST'])
    def unload_slide():
        """Drop a slide from memory.

        We do NOT call openslide.close() to avoid race conditions with
        in-flight tile requests on concurrent Flask threads.
        """
        data = request.get_json(silent=True)
        if not data or 'id' not in data:
            return jsonify({'error': 'Need "id" field.'}), 400
        sid = data['id'].strip()
        if sid not in app.slides:
            return jsonify({'error': f'Slide "{sid}" is not loaded.'}), 404
        app.openslides.pop(sid, None)
        app.slides.pop(sid, None)
        app.slide_props.pop(sid, None)
        return jsonify({'success': True, 'id': sid})

    @app.route('/api/unload_all', methods=['POST'])
    def unload_all():
        count = len(app.slides)
        app.openslides.clear()
        app.slides.clear()
        app.slide_props.clear()
        return jsonify({'success': True, 'count': count})

    # ── File browser APIs ─────────────────────────────────────────────────

    @app.route('/api/browse', methods=['GET'])
    def browse():
        """List directories and slide/image files under BROWSE_ROOT."""
        req_path = request.args.get('path', BROWSE_ROOT)
        real_path = os.path.realpath(req_path)

        if not real_path.startswith(os.path.realpath(BROWSE_ROOT)):
            return jsonify({'error': 'Access denied.'}), 403
        if not os.path.isdir(real_path):
            return jsonify({'error': 'Not a directory.'}), 404

        dirs, files = [], []
        try:
            for entry in sorted(os.scandir(real_path), key=lambda e: e.name.lower()):
                if entry.name.startswith('.'):
                    continue
                if entry.is_dir(follow_symlinks=True):
                    dirs.append({'name': entry.name, 'path': entry.path})
                elif entry.is_file(follow_symlinks=True):
                    ext = os.path.splitext(entry.name)[1].lower()
                    if ext in WSI_EXTENSIONS:
                        files.append({'name': entry.name, 'path': entry.path, 'type': 'wsi'})
                    elif ext in IMAGE_EXTENSIONS:
                        files.append({'name': entry.name, 'path': entry.path, 'type': 'image'})
        except PermissionError:
            return jsonify({'error': 'Permission denied.'}), 403

        parent = os.path.dirname(real_path)
        if not parent.startswith(os.path.realpath(BROWSE_ROOT)):
            parent = None

        return jsonify({'current': real_path, 'parent': parent, 'dirs': dirs, 'files': files})

    @app.route('/api/search', methods=['GET'])
    def search():
        """Recursively search for matching files/folders under BROWSE_ROOT."""
        query = request.args.get('q', '').strip().lower()
        root = request.args.get('path', BROWSE_ROOT)
        limit = min(int(request.args.get('limit', 200)), 500)

        if not query:
            return jsonify({'dirs': [], 'files': []})

        real_root = os.path.realpath(root)
        if not real_root.startswith(os.path.realpath(BROWSE_ROOT)):
            return jsonify({'error': 'Access denied.'}), 403

        dirs, files, count = [], [], 0
        try:
            for dirpath, dirnames, filenames in os.walk(real_root, followlinks=True):
                dirnames[:] = sorted([d for d in dirnames if not d.startswith('.')], key=str.lower)
                for dname in dirnames:
                    if query in dname.lower():
                        full = os.path.join(dirpath, dname)
                        dirs.append({'name': dname, 'path': full, 'rel': os.path.relpath(full, real_root)})
                        count += 1
                        if count >= limit:
                            break
                if count >= limit:
                    break
                for fname in sorted(filenames, key=str.lower):
                    if fname.startswith('.'):
                        continue
                    ext = os.path.splitext(fname)[1].lower()
                    if ext in WSI_EXTENSIONS:
                        ftype = 'wsi'
                    elif ext in IMAGE_EXTENSIONS:
                        ftype = 'image'
                    else:
                        continue
                    if query in fname.lower():
                        full = os.path.join(dirpath, fname)
                        files.append({'name': fname, 'path': full, 'rel': os.path.relpath(full, real_root), 'type': ftype})
                        count += 1
                        if count >= limit:
                            break
                if count >= limit:
                    break
        except PermissionError:
            pass

        return jsonify({'dirs': dirs, 'files': files, 'truncated': count >= limit})

    @app.route('/api/image')
    def serve_image():
        """Serve a raw jpg/png from within the browse root."""
        file_path = request.args.get('path', '')
        real_path = os.path.realpath(file_path)
        if not real_path.startswith(os.path.realpath(BROWSE_ROOT)):
            abort(403)
        if not os.path.isfile(real_path):
            abort(404)
        ext = os.path.splitext(real_path)[1].lower()
        if ext not in IMAGE_EXTENSIONS:
            abort(400)
        resp = send_file(real_path, conditional=False)
        resp.headers['Cache-Control'] = 'no-store'
        resp.headers['Accept-Ranges'] = 'none'
        return resp

    # ── DZI tile-serving routes ───────────────────────────────────────────

    @app.route('/<path:slug>.dzi')
    def dzi(slug):
        if slug not in app.slides:
            abort(404)
        fmt = app.config['DEEPZOOM_FORMAT']
        try:
            resp = make_response(app.slides[slug].get_dzi(fmt))
            resp.mimetype = 'application/xml'
            return resp
        except KeyError:
            abort(404)

    @app.route('/<path:slug>_files/<int:level>/<int:col>_<int:row>.<fmt>')
    def tile(slug, level, col, row, fmt):
        if slug not in app.slides:
            abort(404)
        fmt = fmt.lower()
        if fmt not in ('jpeg', 'png'):
            abort(404)
        try:
            t = app.slides[slug].get_tile(level, (col, row))
        except (KeyError, ValueError):
            abort(404)
        buf = BytesIO()
        t.save(buf, fmt,
               quality=app.config['DEEPZOOM_TILE_QUALITY'],
               icc_profile=t.info.get('icc_profile'))
        resp = make_response(buf.getvalue())
        resp.mimetype = f'image/{fmt}'
        return resp

    return app


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description='ri-scale-xopat tile server')
    parser.add_argument('-l', '--listen', default='0.0.0.0', dest='host')
    parser.add_argument('-p', '--port', default=60005, type=int, dest='port')
    parser.add_argument('--xopat-url', default='http://localhost:9000', dest='xopat_url')
    parser.add_argument('-d', '--debug', action='store_true', dest='DEBUG')
    args = parser.parse_args()

    cfg = {}
    if args.xopat_url:
        cfg['XOPAT_URL'] = args.xopat_url
    if args.DEBUG:
        cfg['DEBUG'] = True

    logging.basicConfig(level=logging.INFO)
    app = create_app(cfg)
    app.run(host=args.host, port=args.port, threaded=True)
