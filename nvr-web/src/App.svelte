<script lang="ts">
    import { onDestroy } from "svelte";
    import Window from "./lib/Window.svelte";
    import { StreamManager } from "./lib/streams.svelte";
    import { setStreams } from "./lib/streams-context";

    const streams = new StreamManager();
    setStreams(streams);
    onDestroy(() => streams.dispose());

    let expanded = $state<number | null>(null);
    let detectionEnabled = $state<Record<number, boolean>>({});

    function setDetectionEnabled(id: number, enabled: boolean) {
        if (enabled) {
            detectionEnabled[id] = true;
        } else {
            delete detectionEnabled[id];
        }
    }
</script>

{#if expanded === null}
    <div class="container">
        {#each { length: 16 } as _, i (i)}
            <Window
                id={i}
                quality="low"
                onclick={() => (expanded = i)}
            />
        {/each}
    </div>
{:else}
    <div class="split">
        <main class="main">
            <Window
                id={expanded}
                quality="high"
                allowFullscreen
                detect={detectionEnabled[expanded] ?? false}
                onDetectChange={(enabled) => {
                    if (expanded !== null) setDetectionEnabled(expanded, enabled);
                }}
            />
        </main>
        <aside class="sidebar">
            {#each { length: 16 } as _, i (i)}
                {#if i !== expanded}
                    <div class="item">
                        <Window
                            id={i}
                            quality="low"
                            onclick={() => (expanded = i)}
                        />
                    </div>
                {/if}
            {/each}
        </aside>
    </div>
{/if}

<svelte:window
    onkeydown={(e) => {
        if (e.key === "Escape") expanded = null;
    }}
/>

<style>
    .container {
        display: grid;
        grid-template-columns: repeat(4, 1fr);
        grid-template-rows: repeat(4, 1fr);
        gap: 10px;
        height: 100dvh;
        padding: 10px;
        box-sizing: border-box;
    }

    .split {
        display: flex;
        gap: 10px;
        height: 100dvh;
        padding: 10px;
        box-sizing: border-box;
    }

    .main {
        flex: 7;
        min-width: 0;
        display: flex;
    }

    .sidebar {
        flex: 3;
        min-width: 0;
        overflow-y: auto;
        display: flex;
        flex-direction: column;
        gap: 10px;
    }

    .item {
        flex: 0 0 auto;
        width: 100%;
        aspect-ratio: 5 / 3;
        box-sizing: border-box;
    }
</style>
