import tailwindcss from '@tailwindcss/vite';
import Icons from 'unplugin-icons/vite';
import adapter from '@sveltejs/adapter-static';
import { sveltekit } from '@sveltejs/kit/vite';
import { defineConfig } from 'vite';

import { thirdPartyNotices } from './third-party-notices.js';

// In dev, API calls go to the Rust server.
const server = process.env.LOSSCAPE_SERVER ?? 'http://localhost:8080';
// The public docs site (GitHub Pages): only /docs, under a base path, no server behind it.
const docsSite = process.env.LOSSCAPE_DOCS_SITE === '1';

export default defineConfig({
	define: { __DOCS_SITE__: JSON.stringify(docsSite) },
	server: {
		proxy: { '/api': server, '/healthz': server },
		// The docs' Markdown is in docs/ at the root of the repository.
		fs: { allow: ['.', '../docs'] }
	},
	plugins: [
		thirdPartyNotices(),
		tailwindcss(),
		// Brand icons (Iconify sets), compiled into components at build time: no runtime fetch.
		Icons({ compiler: 'svelte' }),
		sveltekit({
			compilerOptions: {
				// Force runes mode for the project, except for libraries. Can be removed in svelte 6.
				runes: ({ filename }) =>
					filename.split(/[/\\]/).includes('node_modules') ? undefined : true
			},
			// Single-page app served by the Rust server (unknown paths get index.html). GitHub
			// Pages serves 404.html for paths it doesn't have: the docs site's app, then.
			adapter: docsSite
				? adapter({ pages: 'build-docs', assets: 'build-docs', fallback: '404.html' })
				: adapter({ fallback: 'index.html' }),
			paths: { base: (docsSite ? (process.env.LOSSCAPE_DOCS_BASE ?? '') : '') as '' | `/${string}` }
		})
	]
});
