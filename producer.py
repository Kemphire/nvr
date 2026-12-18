import argparse
import asyncio
import random
import sys
from itertools import cycle
from pathlib import Path
from typing import ClassVar

import aiofiles
from aiofiles import os

LOG_DIR = Path("/tmp/nvr")


def file_link(path: Path, text: str) -> str:
    """Wrap text in an OSC-8 hyperlink to a local file; plain text if not a TTY."""
    if not sys.stdout.isatty():
        return text
    return f"\x1b]8;;{path.as_uri()}\x1b\\{text}\x1b]8;;\x1b\\"


class VideoPool:
    def __init__(self, dir: Path):
        self.files = sorted(f for f in dir.iterdir() if f.is_file())

    def __iter__(self):
        yield from cycle(self.files)

    def __getitem__(self, index: slice) -> list[Path]:
        if isinstance(index, slice):
            start = index.start if index.start is not None else 0
            stop = index.stop
            step = index.step or 1

            return [self.files[i % len(self.files)] for i in range(start, stop, step)]


class VideoTransformer:
    SCALE_FILTER = (
        "scale_vaapi=w=1280:h=720:"
        "force_original_aspect_ratio=decrease:force_divisible_by=2"
    )

    TRANSFORM_FILTERS = (
        "noise=alls=25:allf=t,vignette=PI/4,gblur=sigma=0.4,eq=contrast=1.05:brightness=-0.02",
        "format=gray,noise=alls=25:allf=t,vignette=PI/4,gblur=sigma=0.4,eq=contrast=1.05:brightness=-0.02",
    )

    def __init__(self, video_pool: VideoPool):
        self.video_pool = video_pool

    async def transform(self, processed_vids_path: Path) -> list[Path]:
        processed_vids_path.mkdir(parents=True, exist_ok=True)
        outputs: list[Path] = []

        for src in self.video_pool.files:
            effect = (
                self.TRANSFORM_FILTERS[0]
                if random.random() < 0.7
                else self.TRANSFORM_FILTERS[1]
            )
            vf = (
                f"{self.SCALE_FILTER},hwdownload,format=nv12,"
                f"fps=15,{effect},format=nv12,hwupload"
            )
            out = processed_vids_path / src.name
            print(f">> transforming {src.name} -> {out} (filter: {vf})")

            proc = await asyncio.create_subprocess_exec(
                "ffmpeg",
                "-hide_banner",
                "-y",
                "-init_hw_device",
                "vaapi=va:/dev/dri/renderD128",
                "-filter_hw_device",
                "va",
                "-hwaccel",
                "vaapi",
                "-hwaccel_device",
                "va",
                "-hwaccel_output_format",
                "vaapi",
                "-i",
                str(src),
                "-vf",
                vf,
                "-r",
                "15",
                "-c:v",
                "h264_vaapi",
                "-qp",
                "25",
                "-g",
                "30",
                str(out),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await proc.wait()

            if proc.returncode != 0:
                out.unlink(missing_ok=True)
                raise RuntimeError(
                    f"ffmpeg transform failed for {src} (exit {proc.returncode})"
                )

            outputs.append(out)

        return outputs


class StreamHandler:
    ENCODERS: ClassVar[dict[tuple[str, str], str]] = {
        ("h264", "none"): "libx264",
        ("h265", "none"): "libx265",
        ("h264", "vaapi"): "h264_vaapi",
        ("h265", "vaapi"): "hevc_vaapi",
    }
    TIMESTAMP_FILTER = (
        "drawtext=font='DejaVu Sans Mono':"
        "text='%{localtime\\:%Y-%m-%d %H\\\\\\:%M\\\\\\:%S}':"
        "x=w-tw-20:y=20:fontsize=24:fontcolor=white:"
        "borderw=2:bordercolor=black@0.7"
    )
    SUB_MAX_EDGE = 480
    SUB_FPS = 5
    SUB_GOP = 10
    SUB_BITRATE_KBPS = 300

    def __init__(
        self,
        video_pool: VideoPool,
        num_stream: int,
        rtsp_address: str,
        bitrate_mbps: int,
        stream_suffix: str = "cam",
        codec: str = "h264",
        hwaccel: str = "none",
        burn_ts: bool = False,
        with_sub: bool = False,
    ):
        self._processed_videos = video_pool[:num_stream]
        self._rtsp_address = rtsp_address
        self._stream_suffix = stream_suffix
        self._codec = codec
        self.num_threads: int | None = 1 if hwaccel == "threads-1" else None
        self._hwaccel = "none" if self.num_threads is not None else hwaccel
        self._burn_ts = burn_ts
        self._with_sub = with_sub
        self._bitrate_mbps = bitrate_mbps
        self._publishers: list[asyncio.subprocess.Process] = []

    def _codec_args(
        self,
        *,
        codec: str,
        bitrate_kbps: int,
        fps: int,
        gop: int,
        sub: bool = False,
    ) -> list[str]:
        is_vaapi = self._hwaccel == "vaapi"
        encoder = self.ENCODERS[(codec, self._hwaccel)]
        args: list[str] = []

        if is_vaapi:
            args += ["-c:v", encoder, "-bf", "0"]
            if codec == "h264":
                args += ["-profile:v", "constrained_baseline"]
        else:
            args += ["-c:v", encoder, "-preset", "veryfast"]
            if sub:
                args += ["-tune", "zerolatency", "-threads", "1"]
            elif self.num_threads is not None:
                args += ["-threads", str(self.num_threads)]
            if codec == "h264":
                # Browsers are not good in handling default=high streams
                args += ["-profile:v", "baseline"]
            elif self.num_threads is not None:
                args += [
                    "-x265-params",
                    f"pools={self.num_threads}:frame-threads={self.num_threads}",
                ]

        rate = f"{bitrate_kbps}k"
        args += [
            "-b:v",
            rate,
            "-maxrate",
            rate,
            "-bufsize",
            f"{bitrate_kbps * 2}k",
        ]

        if not is_vaapi:
            args += ["-pix_fmt", "yuv420p"]
        args += ["-r", str(fps), "-g", str(gop), "-an"]
        return args

    def _filter_graph(self) -> tuple[str, str, str]:
        box = self.SUB_MAX_EDGE
        if self._hwaccel == "vaapi":
            sub_scale = (
                f"scale_vaapi=w={box}:h={box}:"
                "force_original_aspect_ratio=decrease:force_divisible_by=2"
            )
        else:
            sub_scale = (
                f"scale=w={box}:h={box}:"
                "force_original_aspect_ratio=decrease:force_divisible_by=2"
            )

        if not self._burn_ts:
            graph = f"[0:v]split=2[main][low];[low]{sub_scale}[sub]"
            return graph, "[main]", "[sub]"

        main_ts = self.TIMESTAMP_FILTER
        if self._hwaccel == "vaapi":
            main_chain = f"hwdownload,format=nv12,{main_ts},format=nv12,hwupload"
        else:
            main_chain = main_ts

        graph = (
            f"[0:v]split=2[main0][low0];"
            f"[main0]{main_chain}[main];"
            f"[low0]{sub_scale}[sub]"
        )
        return graph, "[main]", "[sub]"

    async def _publish(
        self, src: Path, url: str, log_path: Path
    ) -> asyncio.subprocess.Process:
        is_vaapi = self._hwaccel == "vaapi"
        hw_args: list[str] = []
        if is_vaapi:
            hw_args = [
                "-init_hw_device",
                "vaapi=va:/dev/dri/renderD128",
                "-filter_hw_device",
                "va",
                "-hwaccel",
                "vaapi",
                "-hwaccel_device",
                "va",
                "-hwaccel_output_format",
                "vaapi",
            ]
        elif self.num_threads is not None:
            hw_args = ["-threads", str(self.num_threads)]

        filter_args: list[str] = []
        if not is_vaapi and self.num_threads is not None:
            filter_args = [
                "-filter_threads",
                str(self.num_threads),
                "-filter_complex_threads",
                str(self.num_threads),
            ]

        main_args = self._codec_args(
            codec=self._codec,
            bitrate_kbps=self._bitrate_mbps * 1000,
            fps=15,
            gop=30,
        )

        if self._with_sub:
            graph, main_label, sub_label = self._filter_graph()
            sub_args = self._codec_args(
                codec="h264",
                bitrate_kbps=self.SUB_BITRATE_KBPS,
                fps=self.SUB_FPS,
                gop=self.SUB_GOP,
                sub=True,
            )
            output_args = [
                "-filter_complex",
                graph,
                "-map",
                main_label,
                *main_args,
                "-f",
                "rtsp",
                "-rtsp_transport",
                "tcp",
                url,
                "-map",
                sub_label,
                *sub_args,
                "-f",
                "rtsp",
                "-rtsp_transport",
                "tcp",
                f"{url}_sub",
            ]
        else:
            vf_args: list[str] = []
            if self._burn_ts:
                ts_filter = self.TIMESTAMP_FILTER
                if is_vaapi:
                    ts_filter = (
                        f"hwdownload,format=nv12,{ts_filter},format=nv12,hwupload"
                    )
                vf_args = ["-vf", ts_filter]
            output_args = [
                "-map",
                "0:v:0",
                *vf_args,
                *main_args,
                "-f",
                "rtsp",
                "-rtsp_transport",
                "tcp",
                url,
            ]

        await os.makedirs(LOG_DIR, exist_ok=True)
        async with aiofiles.open(log_path, "wb") as log_file:
            proc = await asyncio.create_subprocess_exec(
                "ffmpeg",
                "-hide_banner",
                "-nostdin",
                *filter_args,
                "-re",
                "-stream_loop",
                "-1",
                *hw_args,
                "-i",
                str(src),
                *output_args,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=log_file.fileno(),
                stderr=log_file.fileno(),
            )
        self._publishers.append(proc)
        return proc

    # ---- orchestration ----
    async def start(self) -> None:
        urls = [
            f"{self._rtsp_address}/{self._stream_suffix}_{i}"
            for i in range(len(self._processed_videos))
        ]
        targets = [
            (src, url, LOG_DIR / f"{self._stream_suffix}_{i}.log")
            for i, (src, url) in enumerate(zip(self._processed_videos, urls))
        ]
        for src, url, log_path in targets:
            sub_note = f" + {url}_sub" if self._with_sub else ""
            print(
                file_link(
                    log_path,
                    f">> publishing {src.name} to {url}{sub_note} "
                    f"(looped, {self._codec}/{self._hwaccel}, "
                    f"{self._bitrate_mbps} Mbps, video-only)",
                )
            )

        await asyncio.gather(
            *(self._publish(src, url, log_path) for src, url, log_path in targets)
        )
        stream_count = len(self._publishers) * (2 if self._with_sub else 1)
        print(f">> {stream_count} stream(s) running")

    async def stop(self) -> None:
        for proc in self._publishers:
            if proc.returncode is None:
                try:
                    proc.terminate()
                except ProcessLookupError:
                    pass
        await asyncio.gather(
            *(p.wait() for p in self._publishers), return_exceptions=True
        )
        self._publishers.clear()


class ArgumentHandlers:
    @staticmethod
    async def run_transform(args: argparse.Namespace) -> None:
        pool = VideoPool(dir=args.input)
        transformer = VideoTransformer(video_pool=pool)
        await transformer.transform(args.output)

    @staticmethod
    async def run_streams(args: argparse.Namespace) -> None:
        if not args.assets_dir.exists():
            raise SystemExit(f"no assets dir at {args.assets_dir}")

        pool = VideoPool(dir=args.assets_dir)
        handler = StreamHandler(
            video_pool=pool,
            num_stream=args.num_stream,
            rtsp_address=args.rtsp_address,
            bitrate_mbps=args.btrt,
            codec=args.codec,
            hwaccel=args.hwaccel,
            burn_ts=args.burn_ts,
            with_sub=args.with_sub,
        )

        await handler.start()

        try:
            await asyncio.Event().wait()  # run until interrupted
        finally:
            await handler.stop()

    @staticmethod
    def dir_exists(value: str) -> Path:
        path = Path(value)
        if not path.is_dir():
            raise argparse.ArgumentTypeError(f"not a directory: {path}")
        return path

    @staticmethod
    def positive_int(value: str) -> int:
        try:
            number = int(value)
        except ValueError:
            raise argparse.ArgumentTypeError(f"not an integer: {value}") from None
        if number <= 0:
            raise argparse.ArgumentTypeError(f"must be > 0: {value}")
        return number


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="publish looped RTSP streams")
    subparsers = parser.add_subparsers(dest="command")
    stream_subparser = subparsers.add_parser("stream", help="loop RTSP streams")
    stream_subparser.add_argument(
        "--num-stream", type=int, default=3, help="number of streams to publish"
    )
    stream_subparser.add_argument(
        "--rtsp-address",
        default="rtsp://localhost:8554",
        help="base RTSP URL; stream N publishes to <addr>/streamN",
    )
    stream_subparser.add_argument(
        "--assets-dir",
        type=ArgumentHandlers.dir_exists,
        default=Path.cwd() / "processed",
        help="directory of processed videos",
    )
    stream_subparser.add_argument(
        "--codec",
        choices=("h264", "h265"),
        default="h264",
        help="video codec: h264 (default) or h265",
    )
    stream_subparser.add_argument(
        "--hwaccel",
        choices=("none", "vaapi", "threads-1"),
        default="none",
        help=(
            "encoding backend: none (default), vaapi, or threads-1 "
            "(software encoding with 1 thread per worker)"
        ),
    )
    stream_subparser.add_argument(
        "--burn-ts",
        action="store_true",
        default=False,
        help="burn a live wall-clock timestamp into each stream",
    )
    stream_subparser.add_argument(
        "--with-sub",
        action="store_true",
        default=False,
        help="also publish a low-resolution H.264 substream to <url>_sub",
    )
    stream_subparser.add_argument(
        "--btrt",
        type=ArgumentHandlers.positive_int,
        required=True,
        metavar="MBPS",
        help="video bitrate cap in Mbps (integer)",
    )

    transform_parser = subparsers.add_parser(
        "transform", help="apply random filters to videos"
    )
    transform_parser.add_argument(
        "--input",
        type=ArgumentHandlers.dir_exists,
        default="raw",
        help="directory of source videos (default: raw)",
    )
    transform_parser.add_argument(
        "--output",
        type=Path,
        default="processed",
        help="directory for transformed videos (default: processed)",
    )
    transform_parser.set_defaults(func=ArgumentHandlers.run_transform)
    parser.set_defaults(func=ArgumentHandlers.run_streams)

    return parser.parse_args(argv)


async def main() -> None:
    args = parse_args()
    await args.func(args)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
