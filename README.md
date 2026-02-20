# RI-Scale-XOpat

A self-contained Whole Slide Image (WSI) browser with integrated [xOpat](https://github.com/RationAI/xopat) viewer. Browse a directory of slides, click one, and it opens in the full-featured xOpat viewer — no dataset registration or configuration required.

## Screenshots

<img src="file_browser.png" height="300" alt="File browser"/><br>
<em>File browser — navigate your slide directory, filter by name, and click any WSI to open it.</em>

<br><br>

<img src="xopat.png" height="300" alt="xOpat viewer"/><br>
<em>xOpat viewer — full-resolution tile streaming with annotation support.</em>

## Architecture

| Component | Tech | Port |
|-----------|------|------|
| File browser UI + tile server | Python / Flask | 60005 |
| WSI viewer | xOpat (Node.js) | 9000 |

The tile server speaks the [DeepZoom](https://docs.microsoft.com/en-us/previous-versions/windows/silverlight/dotnet-windows-silverlight/cc645077(v=vs.95)) protocol; xOpat uses it to stream tiles on demand.

## Supported slide formats

`.svs`, `.tif`, `.tiff`, `.ndpi`, `.mrxs`, `.dicom`, `.vms`, `.scn`, `.bif`

## Quick start

### 1. Build the container

```bash
# From the project directory
apptainer build container.sif container.def
```

Build takes several minutes (downloads xOpat and its dependencies). Internet access is required during build.

### 2. Run

```bash
# Bind your data directory to /data inside the container
apptainer run --bind /path/to/slides:/data container.sif
```

If your data lives under a different path, either bind it to `/data` (as above) or export `DATA_DIR`:

```bash
DATA_DIR=/mnt/nfs/slides apptainer run \
    --bind /mnt/nfs/slides \
    container.sif
```

The container reads `$DATA_DIR` first, then `$DATA`, then falls back to `/data`.

### 3. Open the browser

Navigate to **http://localhost:60005/slides** in your browser.

## Port forwarding (MUSICA)

When the container runs on a remote MUSICA node, forward both ports to your machine before opening the browser:

```bash
ssh -N \
    -L 9000:localhost:9000 \
    -L 60005:localhost:60005 \
    <compute-node-hostname>
```

Then open **http://localhost:60005/slides** locally.

## Running as a background instance

```bash
# Start
apptainer instance start \
    --bind /path/to/slides:/data \
    container.sif viewer

# Stop
apptainer instance stop viewer
```

## Configuration

### xOpat environment (`xopat_env.json`)

Controls how xOpat connects to the tile server. The default configuration points both the image server and data server at `http://127.0.0.1:60005`. Edit this file before building the container if you need a different network topology (e.g. non-localhost access).

### Tile server options

```
python3 server.py --help

  -l, --listen     Listen address (default: 0.0.0.0)
  -p, --port       Port (default: 60005)
  --xopat-url      xOpat base URL shown in links (default: http://localhost:9000)
  -d, --debug      Flask debug mode
```

## Project layout

```
ri-scale-xopat/
├── server.py            Flask tile server + file browser API
├── templates/
│   └── index.html       Browser UI (file browser + experiments panel)
├── xopat/               xOpat viewer (git submodule)
├── xopat_env.json       xOpat static configuration
├── custom_patches/      Patches applied to xOpat internals
├── requirements.txt     Python dependencies
├── container.def        Singularity/Apptainer build definition
├── run.sh               Local launch script (non-containerised)
└── README.md
```
