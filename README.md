# NVR

NVR (Network Video Recorder) generates synthetic CCTV camera feeds from ordinary videos and publishes them over RTSP. It can transform source clips into CCTV-like footage, then stream them on a loop for use by NVR software or the `nvr-web` frontend.

**Tech stack:** Python 3.14, asyncio, aiofiles, FFmpeg (libx264/libx265 and VAAPI), RTSP/MediaMTX, Nix, and Svelte 5 + Vite + TypeScript for the web UI.

## Architecture

![NVR architecture](./arch.png)

- FFmpeg generates the synthetic cameras (camera 1–16) and publishes each feed as a looped RTSP stream.
- MediaMTX receives the RTSP streams and serves them to the browser over WebRTC.
- The browser uses a connection pool to manage the WebRTC sessions and share streams between players.
- Pooled streams are fanned out to the individual player tiles, so players reuse existing sessions instead of opening a new WebRTC connection per tile.

## Setup

### Prerequisites

#### [Nix](https://nixos.org/) (recommended)

The repository includes a [`flake.nix`](./flake.nix), which provides a reproducible
development shell with Python 3.14, the Python dependencies, FFmpeg, MediaMTX,
Intel VAAPI drivers, Prometheus.

```bash
nix develop
```

If flakes are not enabled on your system, run:

```bash
nix --extra-experimental-features 'nix-command flakes' develop
```

The shell hook sets `LIBVA_DRIVERS_PATH` and `LIBVA_DRIVER_NAME=iHD` for Intel
VAAPI hardware acceleration. VAAPI still requires access to a render device such
as `/dev/dri/renderD128`.

Notes:

- Start MediaMTX from the repository config before publishing streams:
  `mediamtx`.

#### Linux (manual setup)

Install the following system packages:

- Python 3.14
- FFmpeg built with `libx264`, `libx265`, and VAAPI support
- [MediaMTX](https://github.com/bluenviron/mediamtx/releases) (use a release
  binary if your distribution does not package it)
- Intel media driver for VAAPI acceleration (needed by `transform` and
  `--hwaccel vaapi`)

Package examples:

```bash
# Debian / Ubuntu
sudo apt install python3.14 python3.14-venv ffmpeg intel-media-va-driver

# Fedora
sudo dnf install python3.14 ffmpeg intel-media-driver

# Arch
sudo pacman -S python ffmpeg intel-media-driver
```

If Python 3.14 is not available from your distribution, install it with a
version manager such as `uv` or `pyenv`, then create the virtual environment
with that interpreter.

Create a virtual environment and install the Python dependencies:

```bash
python3.14 -m venv .venv
source .venv/bin/activate

# producer.py
pip install aiofiles

# metrics.py
pip install prometheus-client rich

# export_yolo.py (only needed to re-export the YOLO model)
pip install ultralytics
```

```bash
mediamtx ./mediamtx.yml
```

## Windows

No support for windows, i haven't tested it there


## NVR-WEB

The browser-based NVR frontend lives in [`nvr-web`](./nvr-web/README.md). See
[`nvr-web/README.md`](./nvr-web/README.md) for run instructions, the UI
architecture, WHEP stream session handling, YOLO detection overlay, and
connection pooling details.

## `producer.py`

`producer.py` provides two commands:

- `transform` — convert source videos into CCTV-like clips.
- `stream` — publish processed clips as looped RTSP streams.

### Transform

Transform ordinary videos into CCTV-like footage:

- Scales to 1280×720 while preserving aspect ratio.
- Converts to 15 fps.
- Adds noise, vignetting, blur, and mild contrast/brightness adjustments.
- Produces mostly color footage, with roughly 30% of clips converted to grayscale.
- Encodes with H.264 via VAAPI.

```text
$ python producer.py transform --help
usage: producer.py transform [-h] [--input INPUT] [--output OUTPUT]

options:
  -h, --help       show this help message and exit
  --input INPUT    directory of source videos (default: raw)
  --output OUTPUT  directory for transformed videos (default: processed)
```

Example:

```bash
python producer.py transform --input raw --output processed
```

## Stream

Publish processed videos as looped RTSP streams. An RTSP server such as MediaMTX should be running at the target address.

```text
$ python producer.py stream --help
usage: producer.py stream [-h] [--num-stream NUM_STREAM] [--rtsp-address RTSP_ADDRESS]
                          [--assets-dir ASSETS_DIR] [--codec {h264,h265}] [--hwaccel {none,vaapi,threads-1}]
                          [--burn-ts] [--with-sub] --btrt MBPS

options:
  -h, --help            show this help message and exit
  --num-stream NUM_STREAM
                        number of streams to publish
  --rtsp-address RTSP_ADDRESS
                        base RTSP URL; stream N publishes to <addr>/streamN
  --assets-dir ASSETS_DIR
                        directory of processed videos
  --codec {h264,h265}   video codec: h264 (default) or h265
  --hwaccel {none,vaapi}
                        hardware encoding backend: none (default) or vaapi
  --burn-ts             burn a live wall-clock timestamp into each stream
  --with-sub            also publish a low-resolution H.264 substream to <url>_sub
  --btrt MBPS           video bitrate cap in Mbps (integer)
```

Example:

```bash
python producer.py stream \
  --btrt 3 \
  --assets-dir processed/ \
  --codec h264 \
  --hwaccel none \
  --burn-ts \
  --with-sub \
  --num-stream 16
```

## Complete flow

0. Start MediaMTX with the repository config (from the Nix shell or after
   installing MediaMTX):

```bash
mediamtx ./mediamtx.yml
```

1. Transform source videos into CCTV-like clips:

```bash
python producer.py transform --input raw --output processed
```

2. Start publishing the processed clips over RTSP:

```bash
python producer.py stream \
  --assets-dir processed/ \
  --num-stream 16 \
  --codec h264 \
  --hwaccel none \
  --burn-ts \
  --with-sub \
  --btrt 3
```

With `--num-stream N`, the producer publishes `N` main streams. When `--with-sub` is enabled, each main stream also receives a low-resolution H.264 substream, resulting in `2 × N` streams in total. Without `--with-sub`, it publishes `N` streams.

Each stream loops its assigned processed video. Stream `i` is published to `<rtsp-address>/cam_i`, and its substream, when enabled, to `<rtsp-address>/cam_i_sub`.

## Stream options

| Option | Default | Available values | Description |
| --- | --- | --- | --- |
| `--num-stream` | `3` | Positive integer | Number of main streams to publish. With `--with-sub`, the total number of published streams is doubled. |
| `--rtsp-address` | `rtsp://localhost:8554` | Any base RTSP URL | Base URL for published streams. Stream `i` goes to `<address>/cam_i`. |
| `--assets-dir` | `./processed` | Existing directory | Directory containing the processed videos. Videos are cycled across the requested streams. |
| `--codec` | `h264` | `h264`, `h265` | Video codec for main streams. Substreams are always H.264. |
| `--hwaccel` | `none` | `none`, `vaapi`, `threads-1` | Encoding backend. `none` uses `libx264`/`libx265`; `threads-1` is the software path with decoder, encoder, filter, and x265 pools capped to 1 thread; `vaapi` uses `h264_vaapi`/`hevc_vaapi` and requires a VAAPI device. |
| `--burn-ts` | Off | Flag | Burns the live wall-clock timestamp into the top-right corner of each main stream. |
| `--with-sub` | Off | Flag | Publishes an additional low-resolution H.264 substream to `<url>_sub`: max edge 480 px, 5 fps, GOP 10, 300 kbps. |
| `--btrt MBPS` | Required | Positive integer | Bitrate cap for main streams in Mbps. Applied as both target and maximum bitrate, with a 2× buffer. |

Main streams run at 15 fps with a GOP of 30.


## Metrics

### Bandwidth

Bandwidth is measured using the metrics exposed by mediamtx, it's measured over a time frame of 120s

[metrics.py](./metrics.py) was used to measure the bandwidth which uses the prometheus style exposed data to compute the metrics

| Stream    | RTSP In (bytes) | RTSP In (Mbps) | WebRTC Out (bytes) | WebRTC Out (Mbps) |
| --------- | --------------- | -------------- | ------------------ | ----------------- |
| cam_0     | 50,240,215      | 3.35           | 50,210,408         | 3.35              |
| cam_1     | 50,218,562      | 3.35           | 51,103,881         | 3.41              |
| cam_2     | 50,209,110      | 3.35           | 25,680,131         | 1.71              |
| cam_3     | 50,193,648      | 3.35           | 4,654,233          | 0.31              |
| cam_4     | 50,307,920      | 3.35           | 44,845,383         | 2.99              |
| cam_5     | 50,247,823      | 3.35           | 51,374,719         | 3.42              |
| cam_6     | 50,224,336      | 3.35           | 33,220,865         | 2.21              |
| cam_7     | 50,207,982      | 3.35           | 35,296,161         | 2.35              |
| cam_8     | 50,221,903      | 3.35           | 48,076,071         | 3.21              |
| cam_9     | 50,348,778      | 3.36           | 4,676,939          | 0.31              |
| cam_10    | 50,191,760      | 3.35           | 21,236,853         | 1.42              |
| cam_11    | 50,248,980      | 3.35           | 38,752,154         | 2.58              |
| cam_12    | 50,211,240      | 3.35           | 4,659,070          | 0.31              |
| cam_13    | 50,227,960      | 3.35           | 4,655,041          | 0.31              |
| cam_14    | 50,221,244      | 3.35           | 39,888,268         | 2.66              |
| cam_15    | 50,198,901      | 3.35           | 4,668,964          | 0.31              |
| **TOTAL** | **803,720,362** | **53.58**      | **462,999,141**    | **30.87**         |

**Total bandwitdh = 84.45 Mbps**

### Latency

**Observed e2e Latency = ~3s**

## Challenges

- h.265 encoding is not supported by browsers, so when streamed with h.265 in browser it faills with a error codec not supported (chrome and firefox)
- software encoding is very resourc intensive, 16 streams without hardware acceleration it is hogging up my system, with 100% cpu usage
- couldn't find a predictable and programtical way to measure end to end latency
