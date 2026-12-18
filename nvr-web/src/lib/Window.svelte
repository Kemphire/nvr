<script lang="ts">
    import { getStreams } from "./streams-context";
    import type { StreamQuality, StreamSession } from "./streams.svelte";
    import { DetectionController, type DetectionStatus } from "./detection/controller";

    let { id, quality = "low", allowFullscreen = false, detect = false, onDetectChange, onclick }: {
        id: number;
        quality?: StreamQuality;
        allowFullscreen?: boolean;
        detect?: boolean;
        onDetectChange?: (enabled: boolean) => void;
        onclick?: () => void;
    } = $props();

    const streams = getStreams();
    const session = $derived(streams.session(id, quality));

    let windowEl = $state<HTMLDivElement | null>(null);
    let videoEl = $state<HTMLVideoElement | null>(null);
    let overlayEl = $state<HTMLCanvasElement | null>(null);
    let isFullscreen = $state(false);
    let detectionStatus = $state<DetectionStatus>("idle");

    $effect(() => streams.acquire(id, quality));

    $effect(() => {
        const stream = session.stream;
        const video = videoEl;
        const overlay = overlayEl;
        if (!detect || !stream || !video || !overlay) {
            detectionStatus = "idle";
            return;
        }

        const controller = new DetectionController(video, overlay, {
            onStatusChange: (status) => {
                detectionStatus = status;
            },
            onError: (error) => {
                console.error("Object detection failed:", error);
                onDetectChange?.(false);
            },
        });
        controller.start();

        return () => {
            controller.stop();
            detectionStatus = "idle";
        };
    });

    function toggleDetection() {
        onDetectChange?.(!detect);
    }

    function bindStream(streamSession: StreamSession) {
        return (video: HTMLVideoElement) => {
            $effect(() => {
                const stream = streamSession.stream;
                if (video.srcObject === stream) return;
                video.srcObject = stream;
                if (stream) {
                    void video.play().catch(() => {});
                }
            });
            return () => {
                video.srcObject = null;
            };
        };
    }

    async function toggleFullscreen() {
        if (!windowEl) return;
        try {
            if (document.fullscreenElement === windowEl) {
                await document.exitFullscreen();
            } else {
                await windowEl.requestFullscreen();
            }
        } catch (err) {
            console.error(err);
        }
    }

    function onkeydown(event: KeyboardEvent) {
        if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            onclick?.();
        }
    }
</script>

<svelte:document
    onfullscreenchange={() => {
        isFullscreen = document.fullscreenElement === windowEl;
    }}
/>

{#snippet media()}
    <video
        muted
        autoplay
        playsinline
        bind:this={videoEl}
        {@attach bindStream(session)}
    ></video>
    {#if onDetectChange}
        <canvas class="detect-overlay" bind:this={overlayEl}></canvas>
    {/if}
    <span class="label">cam {id}</span>
    {#if onDetectChange}
        <button
            type="button"
            class="detect-btn"
            role="switch"
            aria-checked={detect}
            aria-busy={detectionStatus === "loading"}
            aria-label={detect ? "Disable object detection" : "Enable object detection"}
            title={detect ? "Disable object detection" : "Enable object detection"}
            onclick={(e) => {
                e.stopPropagation();
                toggleDetection();
            }}
        >
            <span>YOLO</span>
            <span class="detect-track" aria-hidden="true">
                <span class="detect-thumb"></span>
            </span>
        </button>
    {/if}
    {#if session.status !== "live"}
        <span class="placeholder">
            {session.status === "error" ? "Reconnecting…" : "Connecting"}
        </span>
    {/if}
    {#if allowFullscreen}
        <button
            type="button"
            class="fullscreen-btn"
            aria-label={isFullscreen ? "Exit fullscreen" : "Enter fullscreen"}
            onclick={(e) => {
                e.stopPropagation();
                void toggleFullscreen();
            }}
        >
            <svg
                aria-hidden="true"
                viewBox="0 0 24 24"
                width="20"
                height="20"
                fill="currentColor"
            >
                {#if isFullscreen}
                    <path
                        d="M5 16h3v3h2v-5H5v2zm3-8H5v2h5V5H8v3zm6 11h2v-3h3v-2h-5v5zm2-11V5h-2v5h5V8h-3z"
                    />
                {:else}
                    <path
                        d="M7 14H5v5h5v-2H7v-3zm-2-4h2V7h3V5H5v5zm12 7h-3v2h5v-5h-2v3zM14 5v2h3v3h2V5h-5z"
                    />
                {/if}
            </svg>
        </button>
    {/if}
{/snippet}

{#if onclick}
    <div class="window" bind:this={windowEl} role="button" tabindex="0" {onclick} {onkeydown}>
        {@render media()}
    </div>
{:else}
    <div class="window" bind:this={windowEl}>
        {@render media()}
    </div>
{/if}

<style>
    .window {
        border: 1px solid black;
        border-radius: 4px;
        overflow: hidden;
        width: 100%;
        height: 100%;
        box-sizing: border-box;
        position: relative;
        background: black;
    }

    .window:fullscreen {
        border: none;
        border-radius: 0;
        background: black;
    }

    .window video {
        position: absolute;
        inset: 0;
        width: 100%;
        height: 100%;
        object-fit: contain;
        display: block;
    }

    .placeholder {
        position: absolute;
        top: 50%;
        left: 50%;
        transform: translate(-50%, -50%);
        z-index: 1;
        padding: 4px 10px;
        border-radius: 4px;
        background: rgba(0, 0, 0, 0.6);
        color: #fff;
        font-size: 0.875rem;
        pointer-events: none;
    }

    .detect-overlay {
        position: absolute;
        inset: 0;
        width: 100%;
        height: 100%;
        z-index: 1;
        pointer-events: none;
        display: block;
    }

    .detect-btn {
        position: absolute;
        top: 8px;
        right: 8px;
        z-index: 3;
        display: flex;
        align-items: center;
        gap: 6px;
        padding: 4px 8px;
        border: none;
        border-radius: 4px;
        background: rgba(0, 0, 0, 0.55);
        color: #fff;
        font: 600 0.75rem/1.2 system-ui, sans-serif;
        cursor: pointer;
    }

    .detect-btn:hover {
        background: rgba(0, 0, 0, 0.75);
    }

    .detect-btn[aria-busy="true"] {
        cursor: progress;
    }

    .detect-btn[aria-busy="true"] .detect-track {
        animation: detect-pulse 1s ease-in-out infinite;
    }

    .detect-track {
        position: relative;
        width: 24px;
        height: 14px;
        border-radius: 999px;
        background: rgba(255, 255, 255, 0.3);
        transition: background 0.15s;
    }

    .detect-btn[aria-checked="true"] .detect-track {
        background: #22c55e;
    }

    .detect-thumb {
        position: absolute;
        top: 2px;
        left: 2px;
        width: 10px;
        height: 10px;
        border-radius: 50%;
        background: #fff;
        transition: transform 0.15s;
    }

    .detect-btn[aria-checked="true"] .detect-thumb {
        transform: translateX(10px);
    }

    @keyframes detect-pulse {
        50% {
            opacity: 0.5;
        }
    }

    .label {
        position: absolute;
        inset: 0 auto auto 0;
        z-index: 2;
        margin: 0;
        padding: 2px 6px;
        border-bottom-right-radius: 4px;
        background: rgba(0, 0, 0, 0.6);
        color: #fff;
        font-size: 0.75rem;
        line-height: 1.2;
        pointer-events: none;
    }

    .fullscreen-btn {
        position: absolute;
        right: 8px;
        bottom: 8px;
        z-index: 3;
        display: grid;
        place-items: center;
        padding: 4px;
        border: none;
        border-radius: 4px;
        background: rgba(0, 0, 0, 0.55);
        color: #fff;
        cursor: pointer;
    }

    .fullscreen-btn:hover {
        background: rgba(0, 0, 0, 0.75);
    }

    .window[role="button"] {
        cursor: pointer;
    }

    .window:focus-visible {
        outline: 2px solid dodgerblue;
        outline-offset: 2px;
    }
</style>
