import {defineConfig} from 'vite';

// Only the loopback synthetic receiver uses a provisioned device session.
// Deployed clients issue same-origin requests through the authenticated control API.
const target = process.env.HEARTS_API;
const session = process.env.HEARTS_DEVICE_SESSION;
if (target && new URL(target).hostname !== '127.0.0.1') throw new Error('Loopback API required');
export default defineConfig({
  envDir: false,
  mode: target ? 'synthetic' : undefined,
  server: {
    host: '127.0.0.1',
    proxy: target ? {'/v1/': {target, headers: session ? {'X-Device-Session': session} : {}}} : {},
  },
});
