import { defineConfig } from 'vite';
import { svelte } from '@sveltejs/vite-plugin-svelte';

const CHUNK_KB = 500;   // a chunk's budget, minified: Vite's own warning, made a failure

// a build with a chunk over budget fails (tools/verify.py's map build)
const budget = () => ({
  name: 'chunk-budget',
  generateBundle(_, bundle) {
    for (const [name, out] of Object.entries(bundle)) {
      const kb = (out.code ?? out.source ?? '').length / 1000;
      if (out.type === 'chunk' && kb > CHUNK_KB) this.error(`${name} is ${kb.toFixed(0)} kB, over the ${CHUNK_KB} kB budget (vite.config.js)`);
    }
  },
});

// dev server proxies to `python serve.py` (port from config.toml [server])
export default defineConfig({
  plugins: [svelte(), budget()],
  build: { rollupOptions: { output: { manualChunks: { three: ['three'] } } } },   // three.js apart: it changes far less than the map
  server: { proxy: { '/api': 'http://127.0.0.1:8010', '/ws': { target: 'ws://127.0.0.1:8010', ws: true } } },
});
