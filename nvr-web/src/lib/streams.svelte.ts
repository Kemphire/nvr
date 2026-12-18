export type StreamQuality = "low" | "high";
export type StreamStatus = "connecting" | "live" | "error";

const RETRY_MS = 3000;
const ICE_GATHER_TIMEOUT_MS = 2000;
const STREAM_PREFIX = "cam_";
const SUB_STREAM_SUFFIX = "_sub";

const MEDIAMTX_BASE_URL = "http://localhost:8889";

function waitForIce(pc: RTCPeerConnection, timeoutMs: number): Promise<void> {
    if (pc.iceGatheringState === "complete") return Promise.resolve();

    return new Promise((resolve) => {
        const done = () => {
            clearTimeout(timer);
            pc.removeEventListener("icegatheringstatechange", onState);
            resolve();
        };
        const onState = () => {
            if (pc.iceGatheringState === "complete") done();
        };
        const timer = setTimeout(done, timeoutMs);
        pc.addEventListener("icegatheringstatechange", onState);
    });
}

/**
 * A single WHEP session for one window at one quality.
 * Video-only: no audio transceivers and no audio handling.
 */
export class StreamSession {
    readonly id: number;
    readonly quality: StreamQuality;

    stream = $state.raw<MediaStream | null>(null);
    status = $state<StreamStatus>("connecting");

    #whepUrl: string;
    #pc: RTCPeerConnection | null = null;
    #timer: ReturnType<typeof setTimeout> | null = null;
    #sessionUrl: string | null = null;
    #generation = 0;
    #active = false;

    constructor(id: number, quality: StreamQuality, baseUrl: string) {
        this.id = id;
        this.quality = quality;
        const streamName =
            quality === "high"
                ? `${STREAM_PREFIX}${id}`
                : `${STREAM_PREFIX}${id}${SUB_STREAM_SUFFIX}`;
        this.#whepUrl = `${baseUrl}/${streamName}/whep`;
    }

    start(): void {
        if (this.#active) return;
        this.#active = true;
        this.status = "connecting";
        void this.#connect();
    }

    stop(): void {
        if (!this.#active && this.#pc === null && this.#timer === null) return;
        this.#active = false;
        this.#generation++;
        if (this.#timer !== null) {
            clearTimeout(this.#timer);
            this.#timer = null;
        }
        this.#closePeer();
        this.stream = null;
        this.status = "connecting";
    }

    #closePeer(): void {
        const pc = this.#pc;
        this.#pc = null;
        if (pc) {
            pc.onconnectionstatechange = null;
            pc.ontrack = null;
            pc.close();
        }
        if (this.#sessionUrl !== null) {
            const sessionUrl = this.#sessionUrl;
            this.#sessionUrl = null;
            void fetch(sessionUrl, { method: "DELETE" }).catch(() => {});
        }
    }

    #scheduleReconnect(): void {
        if (!this.#active || this.#timer !== null) return;
        this.#timer = setTimeout(() => {
            this.#timer = null;
            void this.#connect();
        }, RETRY_MS);
    }

    async #connect(): Promise<void> {
        if (!this.#active) return;
        if (this.#timer !== null) {
            clearTimeout(this.#timer);
            this.#timer = null;
        }

        const attempt = ++this.#generation;
        const current = () => this.#active && attempt === this.#generation;

        this.#closePeer();
        this.status = "connecting";

        const pc = new RTCPeerConnection();
        this.#pc = pc;

        const fail = () => {
            if (!current()) return;
            this.#generation++;
            this.#closePeer();
            this.stream = null;
            this.status = "error";
            this.#scheduleReconnect();
        };

        pc.addTransceiver("video", { direction: "recvonly" });
        pc.ontrack = (event) => {
            if (!current() || event.track.kind !== "video") return;
            this.stream =
                event.streams[0] ?? new MediaStream([event.track]);
        };
        pc.onconnectionstatechange = () => {
            if (!current()) return;
            if (pc.connectionState === "connected") {
                this.status = "live";
            } else if (
                pc.connectionState === "failed" ||
                pc.connectionState === "disconnected" ||
                pc.connectionState === "closed"
            ) {
                fail();
            }
        };

        try {
            await pc.setLocalDescription(await pc.createOffer());
            await waitForIce(pc, ICE_GATHER_TIMEOUT_MS);
            if (!current()) return;

            const res = await fetch(this.#whepUrl, {
                method: "POST",
                headers: { "Content-Type": "application/sdp" },
                body: pc.localDescription?.sdp ?? "",
            });
            if (!res.ok) throw new Error(`WHEP ${this.#whepUrl}: HTTP ${res.status}`);
            const sdp = await res.text();
            if (!current()) return;

            const location = res.headers.get("Location");
            if (location) this.#sessionUrl = new URL(location, res.url).toString();

            await pc.setRemoteDescription({ type: "answer", sdp });
        } catch (err) {
            console.error(err);
            fail();
        }
    }
}

type PoolEntry = {
    session: StreamSession;
    consumers: number;
};

/**
 * Pools one WHEP session per camera + quality for the lifetime of the app.
 * Releasing the last consumer leaves the session connected; sessions are only
 * closed by dispose().
 */
export class StreamManager {
    readonly #baseUrl: string;
    readonly #pool = new Map<string, PoolEntry>();

    constructor(baseUrl: string = MEDIAMTX_BASE_URL) {
        this.#baseUrl = baseUrl;
    }

    #entry(id: number, quality: StreamQuality): PoolEntry {
        const key = `${id}:${quality}`;
        let entry = this.#pool.get(key);
        if (!entry) {
            entry = {
                session: new StreamSession(id, quality, this.#baseUrl),
                consumers: 0,
            };
            this.#pool.set(key, entry);
        }
        return entry;
    }

    session(id: number, quality: StreamQuality): StreamSession {
        return this.#entry(id, quality).session;
    }

    acquire(id: number, quality: StreamQuality): () => void {
        const entry = this.#entry(id, quality);
        entry.consumers++;
        entry.session.start();

        let released = false;
        return () => {
            if (released) return;
            released = true;
            entry.consumers--;
        };
    }

    dispose(): void {
        for (const entry of this.#pool.values()) {
            entry.session.stop();
        }
        this.#pool.clear();
    }
}
