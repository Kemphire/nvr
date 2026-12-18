import { createContext } from "svelte";
import type { StreamManager } from "./streams.svelte";

export const [getStreams, setStreams] = createContext<StreamManager>();
