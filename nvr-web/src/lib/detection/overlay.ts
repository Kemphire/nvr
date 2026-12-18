import type { Detection } from "./model";

function textColorFor(background: string): string {
    const match = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(background.trim());
    if (!match) return "#ffffff";

    let hex = match[1];
    if (hex.length === 3) {
        hex = hex
            .split("")
            .map((c) => c + c)
            .join("");
    }
    const r = parseInt(hex.slice(0, 2), 16);
    const g = parseInt(hex.slice(2, 4), 16);
    const b = parseInt(hex.slice(4, 6), 16);
    const luminance = 0.299 * r + 0.587 * g + 0.114 * b;
    return luminance > 150 ? "#000000" : "#ffffff";
}

export function clearOverlay(canvas: HTMLCanvasElement): void {
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
}

/**
 * Draw detection boxes over the video's rendered content rect, accounting for
 * `object-fit: contain` letterboxing/pillarboxing.
 */
export function drawDetections(
    canvas: HTMLCanvasElement,
    video: HTMLVideoElement,
    detections: readonly Detection[],
): void {
    const cssWidth = canvas.clientWidth;
    const cssHeight = canvas.clientHeight;
    if (cssWidth <= 0 || cssHeight <= 0) return;

    const dpr = window.devicePixelRatio || 1;
    const pixelWidth = Math.max(1, Math.round(cssWidth * dpr));
    const pixelHeight = Math.max(1, Math.round(cssHeight * dpr));
    if (canvas.width !== pixelWidth) canvas.width = pixelWidth;
    if (canvas.height !== pixelHeight) canvas.height = pixelHeight;

    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, cssWidth, cssHeight);

    if (detections.length === 0) return;

    const videoWidth = video.videoWidth;
    const videoHeight = video.videoHeight;
    if (videoWidth <= 0 || videoHeight <= 0) return;

    const scale = Math.min(cssWidth / videoWidth, cssHeight / videoHeight);
    const contentWidth = videoWidth * scale;
    const contentHeight = videoHeight * scale;
    const contentX = (cssWidth - contentWidth) / 2;
    const contentY = (cssHeight - contentHeight) / 2;

    const fontSize = Math.max(11, Math.min(20, Math.min(contentWidth, contentHeight) / 26));
    const lineWidth = Math.max(1.5, fontSize / 8);
    const labelPadding = 3;

    ctx.font = `600 ${fontSize}px system-ui, sans-serif`;
    ctx.textBaseline = "top";
    ctx.lineWidth = lineWidth;

    for (const detection of detections) {
        const color = detection.color || "#22c55e";
        const x = contentX + detection.x1 * contentWidth;
        const y = contentY + detection.y1 * contentHeight;
        const width = (detection.x2 - detection.x1) * contentWidth;
        const height = (detection.y2 - detection.y1) * contentHeight;
        if (width <= 0 || height <= 0) continue;

        ctx.strokeStyle = color;
        ctx.strokeRect(x, y, width, height);

        const label = `${detection.label} ${Math.round(detection.score * 100)}%`;
        const textWidth = ctx.measureText(label).width;
        const labelHeight = fontSize + labelPadding * 2;
        const labelWidth = textWidth + labelPadding * 2;
        const labelY = y - labelHeight >= contentY ? y - labelHeight : y;

        ctx.fillStyle = color;
        ctx.fillRect(x, labelY, labelWidth, labelHeight);
        ctx.fillStyle = textColorFor(color);
        ctx.fillText(label, x + labelPadding, labelY + labelPadding);
    }
}
