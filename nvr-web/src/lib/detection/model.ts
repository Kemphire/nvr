import { YOLO, type Results } from "@ultralytics/yolo";

const MODEL_URL = "/models/yolo26n.onnx";

/** A detection box in normalized frame coordinates (0..1). */
export interface Detection {
    label: string;
    score: number;
    color: string;
    x1: number;
    y1: number;
    x2: number;
    y2: number;
}

let modelPromise: Promise<YOLO> | null = null;

/**
 * Load the shared YOLO model once. A failed load is not cached so a later
 * attempt can retry.
 */
export function loadModel(): Promise<YOLO> {
    modelPromise ??= YOLO.load(MODEL_URL).catch((error) => {
        modelPromise = null;
        throw error;
    });
    return modelPromise;
}

function clamp01(value: number): number {
    return Math.min(1, Math.max(0, value));
}

export function toDetections(results: Results): Detection[] {
    const width = results.width;
    const height = results.height;
    if (width <= 0 || height <= 0) return [];

    return results.boxes.map((box) => ({
        label: box.name,
        score: box.conf,
        color: box.color,
        x1: clamp01(box.x1 / width),
        y1: clamp01(box.y1 / height),
        x2: clamp01(box.x2 / width),
        y2: clamp01(box.y2 / height),
    }));
}
