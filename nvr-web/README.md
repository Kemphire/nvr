# NVR Web

Browser UI for viewing a 16-camera NVR grid over WebRTC (WHEP from MediaMTX), with optional YOLO object detection overlaid on the expanded camera view.

## Run instructions

### Prerequisites

- Node.js and npm.
- A MediaMTX server reachable at `http://localhost:8889` (configured as `MEDIAMTX_BASE_URL` in `src/lib/streams.svelte.ts`).
- Camera streams published in MediaMTX using these paths for camera IDs `0`–`15`:
  - `cam_<id>` — high quality, used for the expanded view.
  - `cam_<id>_sub` — low quality, used for the grid and sidebar thumbnails.
- The YOLO ONNX model is included at `public/models/yolo26n.onnx` and served from `/models/yolo26n.onnx`.

### Commands

```sh
npm install
npm run dev
```

Open the URL Vite prints (usually `http://localhost:5173`).

### Using the app

- The initial view is a 4×4 grid of all 16 cameras at low quality.
- Click a window to expand it. The expanded view uses the high-quality stream, with the other 15 cameras in a sidebar.
- Click a sidebar window to switch which camera is expanded, or press `Escape` to return to the grid.
- The expanded view has a YOLO toggle; detection runs only for that expanded camera and draws boxes on an overlay canvas.

## Architecture

The app is a Svelte 5 + Vite single-page application. The important pieces are:

| File | Responsibility |
| --- | --- |
| `src/App.svelte` | Creates the app-level `StreamManager`, provides it via context, and disposes it on unmount. Owns layout state (`expanded`) and detection toggle state. Renders either the 4×4 grid or the expanded + sidebar split view. |
| `src/lib/streams-context.ts` | Svelte context carrying the `StreamManager` instance to `Window` components. |
| `src/lib/streams.svelte.ts` | `StreamSession` (one WHEP connection) and `StreamManager` (the connection pool). |
| `src/lib/Window.svelte` | Renders one camera tile: `<video>`, optional detection overlay `<canvas>`, lease acquisition, stream binding, detection effect, fullscreen/toggle controls. |
| `src/lib/detection/model.ts` | Loads the shared YOLO model once and converts raw results into normalized detections. |
| `src/lib/detection/controller.ts` | Frame scheduling and inference loop for one video/overlay pair. |
| `src/lib/detection/overlay.ts` | Clears/draws detection boxes and labels on the overlay canvas, accounting for `object-fit: contain` letterboxing. |

Data flow for a tile:

1. `Window.svelte` looks up a stable `StreamSession` by `(id, quality)` and acquires a consumer lease in an effect.
2. The session exposes a reactive `stream` (`MediaStream | null`) and `status`.
3. An attachment binds `session.stream` to the `<video>` element's `srcObject` and calls `play()` when present. On cleanup it sets `srcObject = null`.
4. The optional detection effect starts a `DetectionController` against that video and overlay canvas when detection is enabled and a stream exists.

### WHEP stream sessions

Each camera/quality pair maps to one MediaMTX stream:

- `low` → `cam_<id>_sub`
- `high` → `cam_<id>`

`StreamSession` creates a video-only `RTCPeerConnection` with one `recvonly` video transceiver, creates an offer, waits for ICE gathering (bounded by `ICE_GATHER_TIMEOUT_MS = 2000`), and `POST`s the local SDP to `${baseUrl}/${streamName}/whep`. It saves the WHEP `Location` header as the session URL, applies the SDP answer, and exposes the incoming video track's `MediaStream`. Connection failures/disconnects retry after `RETRY_MS = 3000`. `stop()` closes the peer connection, clears handlers, and sends `DELETE` to the WHEP session URL.

## YOLO overlay on the existing stream

Detection is just a layer drawn on top of the video — the video itself keeps playing unchanged.

```mermaid
flowchart LR
    MT[Camera stream from MediaMTX] --> Video[Video window]
    Video --> Screen[Video you see]
    Video -. occasional frames .-> YOLO[YOLO26 looks for objects]
    YOLO --> Boxes[Boxes and labels]
    Boxes --> Overlay[Transparent layer on top]
    Overlay --> Screen
```

- The video window plays the camera stream normally.
- When YOLO is on for the expanded camera, it occasionally looks at what’s on screen, draws boxes and labels around objects it recognizes, and shows them on a see-through layer over the video.
- Turning YOLO off, or leaving the expanded view, clears the boxes and stops checking frames. If YOLO was already in the middle of recognizing objects, that result is ignored.
- YOLO stays ready in memory so turning it back on is quicker, but nothing is checked while it’s off.
- The on/off setting is remembered per camera. Leaving expanded view stops detection immediately; reopening that camera starts it again if you left it on.

## Connection pooling

We pool WHEP sessions to save unecessary round trips to media server, so re-rendering of video frames will not close old session and re-estabishes new session, instead it will use the existing session, which makes the all thing feel alot more snappier
