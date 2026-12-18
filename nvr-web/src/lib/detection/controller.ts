import type { YOLO } from "@ultralytics/yolo";
import { loadModel, toDetections } from "./model";
import { clearOverlay, drawDetections } from "./overlay";

const MAX_INPUT_DIMENSION = 640;
const MIN_INTERVAL_MS = 50;
const MAX_CONSECUTIVE_ERRORS = 3;

export type DetectionStatus = "idle" | "loading" | "running" | "error";

export interface DetectionControllerOptions {
    onStatusChange?: (status: DetectionStatus) => void;
    onError?: (error: unknown) => void;
}

type VideoFrameVideo = HTMLVideoElement & {
    requestVideoFrameCallback?: (callback: VideoFrameRequestCallback) => number;
    cancelVideoFrameCallback?: (handle: number) => void;
};

/**
 * Runs YOLO detection against one video element and paints boxes on an overlay
 * canvas. Framework-agnostic: create it, call `start()`, call `stop()` to clean up.
 */
export class DetectionController {
    readonly #video: HTMLVideoElement;
    readonly #overlay: HTMLCanvasElement;
    readonly #options: DetectionControllerOptions;

    #model: YOLO | null = null;
    #active = false;
    #status: DetectionStatus = "idle";
    #generation = 0;
    #frameHandle: number | null = null;
    #rafHandle: number | null = null;
    #inFlight = false;
    #lastRun = 0;
    #failures = 0;
    #workCanvas: HTMLCanvasElement | null = null;
    #workCtx: CanvasRenderingContext2D | null = null;

    constructor(
        video: HTMLVideoElement,
        overlay: HTMLCanvasElement,
        options: DetectionControllerOptions = {},
    ) {
        this.#video = video;
        this.#overlay = overlay;
        this.#options = options;
    }

    start(): void {
        if (this.#active) return;
        this.#active = true;
        const generation = ++this.#generation;

        clearOverlay(this.#overlay);
        this.#setStatus("loading");

        void loadModel()
            .then((model) => {
                if (!this.#active || generation !== this.#generation) return;
                this.#model = model;
                this.#failures = 0;
                this.#setStatus("running");
                this.#schedule();
            })
            .catch((error) => {
                if (!this.#active || generation !== this.#generation) return;
                this.#fail(error);
            });
    }

    stop(): void {
        this.#active = false;
        this.#generation++;
        this.#cancelFrame();
        clearOverlay(this.#overlay);
        this.#setStatus("idle");
    }

    #setStatus(status: DetectionStatus): void {
        if (this.#status === status) return;
        this.#status = status;
        this.#options.onStatusChange?.(status);
    }

    #fail(error: unknown): void {
        this.#active = false;
        this.#generation++;
        this.#cancelFrame();
        clearOverlay(this.#overlay);
        this.#setStatus("error");
        this.#options.onError?.(error);
    }

    #cancelFrame(): void {
        if (this.#frameHandle !== null) {
            (this.#video as VideoFrameVideo).cancelVideoFrameCallback?.(this.#frameHandle);
            this.#frameHandle = null;
        }
        if (this.#rafHandle !== null) {
            cancelAnimationFrame(this.#rafHandle);
            this.#rafHandle = null;
        }
    }

    #schedule(): void {
        if (!this.#active || !this.#model || this.#inFlight) return;
        if (this.#frameHandle !== null || this.#rafHandle !== null) return;

        const video = this.#video as VideoFrameVideo;
        if (typeof video.requestVideoFrameCallback === "function") {
            this.#frameHandle = video.requestVideoFrameCallback(() => {
                this.#frameHandle = null;
                if (!this.#active) return;
                void this.#processFrame();
            });
        } else {
            this.#rafHandle = requestAnimationFrame(() => {
                this.#rafHandle = null;
                if (!this.#active) return;
                void this.#processFrame();
            });
        }
    }

    #prepareInput(): HTMLVideoElement | HTMLCanvasElement {
        const video = this.#video;
        const videoWidth = video.videoWidth;
        const videoHeight = video.videoHeight;
        const maxDimension = Math.max(videoWidth, videoHeight);

        if (maxDimension <= MAX_INPUT_DIMENSION) return video;

        const scale = MAX_INPUT_DIMENSION / maxDimension;
        const width = Math.max(1, Math.round(videoWidth * scale));
        const height = Math.max(1, Math.round(videoHeight * scale));

        if (!this.#workCanvas) {
            this.#workCanvas = document.createElement("canvas");
            this.#workCtx = this.#workCanvas.getContext("2d", { alpha: false });
        }
        const canvas = this.#workCanvas;
        const ctx = this.#workCtx;
        if (!ctx) return video;

        if (canvas.width !== width) canvas.width = width;
        if (canvas.height !== height) canvas.height = height;
        ctx.drawImage(video, 0, 0, width, height);
        return canvas;
    }

    async #processFrame(): Promise<void> {
        if (!this.#active || !this.#model || this.#inFlight) return;
        const video = this.#video;

        if (video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA) {
            this.#schedule();
            return;
        }

        const now = performance.now();
        if (now - this.#lastRun < MIN_INTERVAL_MS) {
            this.#schedule();
            return;
        }

        const generation = this.#generation;
        this.#lastRun = now;
        this.#inFlight = true;

        try {
            const input = this.#prepareInput();
            const results = await this.#model.predict(input);
            if (!this.#active || generation !== this.#generation) return;
            this.#failures = 0;
            drawDetections(this.#overlay, this.#video, toDetections(results));
        } catch (error) {
            if (!this.#active || generation !== this.#generation) return;
            this.#failures++;
            console.error("YOLO detection failed:", error);
            if (this.#failures >= MAX_CONSECUTIVE_ERRORS) {
                this.#fail(error);
                return;
            }
        } finally {
            this.#inFlight = false;
            if (this.#active && generation === this.#generation) {
                this.#schedule();
            }
        }
    }
}
