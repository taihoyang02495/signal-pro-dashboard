`vercel-blob-client.js` is `@vercel/blob/client` (only `uploadPresigned`) bundled for the browser, so `static/files.html`
loads no third-party CDN script. Rebuild after upgrading `@vercel/blob`:

    npx esbuild static/vendor/blob-entry.mjs --bundle --format=esm --platform=browser --minify --target=es2020 \
      "--define:process.env={}" --outfile=static/vendor/vercel-blob-client.js
