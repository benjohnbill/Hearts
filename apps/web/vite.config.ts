import {existsSync} from 'node:fs';
import {resolve} from 'node:path';
import {defineConfig} from 'vite';

// Only the loopback synthetic receiver uses a provisioned device session.
// Deployed clients issue same-origin requests through the authenticated control API.
const target = process.env.HEARTS_API;
const session = process.env.HEARTS_DEVICE_SESSION;
if (target && new URL(target).hostname !== '127.0.0.1') throw new Error('Loopback API required');
export default defineConfig(({mode, isPreview}) => {
  const synthetic = Boolean(target) || mode === 'synthetic';
  const outDir = synthetic ? 'dist-synthetic' : 'dist';
  return {
    envDir: false,
    define: {'import.meta.env.HEARTS_SYNTHETIC': synthetic},
    build: {outDir},
    plugins: [{
      name: 'isolate-fixture-preview',
      configResolved(config) {
        const directory = resolve(config.root, config.build.outDir);
        if (directory !== resolve(config.root, outDir)) throw new Error('Keep production and synthetic builds separate');
        if (isPreview && synthetic && !existsSync(resolve(directory, 'index.html'))) {
          throw new Error('Build the fixture preview with npm run build -- --mode synthetic');
        }
      },
    }],
    server: {
      host: '127.0.0.1',
      proxy: target ? {'/v1/': {target, headers: session ? {'X-Device-Session': session} : undefined}} : undefined,
    },
  };
});
