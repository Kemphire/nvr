# NVR

NVR (Network Video Recorder) generates synthetic CCTV camera feeds from ordinary videos and publishes them over RTSP. It can transform source clips into CCTV-like footage, then stream them on a loop for use by NVR software or the `nvr-web` frontend.

**Tech stack:** Python 3.14, asyncio, aiofiles, FFmpeg (libx264/libx265 and VAAPI), RTSP/MediaMTX, Nix, and Svelte 5 + Vite + TypeScript for the web UI.

## Architecture

![NVR architecture](./arch.png)

## `producer.py`

`producer.py` provides two commands:

- `transform` — convert source videos into CCTV-like clips.
- `stream` — publish processed clips as looped RTSP streams.

## NVR-WEB

The browser-based NVR frontend lives in [`nvr-web`](./nvr-web/README.md). See
[`nvr-web/README.md`](./nvr-web/README.md) for run instructions, the UI
architecture, WHEP stream session handling, YOLO detection overlay, and
connection pooling details.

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

### Stream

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
